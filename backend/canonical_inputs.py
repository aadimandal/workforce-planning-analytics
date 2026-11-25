"""Review and freeze the evidence required by the basic planning engine."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from typing import Annotated
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend.business_intake import Requirement, planning_preview
from backend.persistence import encode, frame_payload, restore_frame
from backend.planning_runs import effective_settings, fingerprint
from demand_builder import combine_date_and_time, parse_datetime
from forecast_baseline import validate_demand
from forecast_candidates import MODELS
from planning_calendar import is_closed_date, staffed_window
from planning_engine.workflow import solver_config


COORDINATES = ["location_id", "bucket_start"]
DEMAND_COLUMNS = [*COORDINATES, "demand_units"]
MAPPING_COLUMNS = ("timestamp_column", "time_column", "location_column", "quantity_column")
MAX_CALENDAR_BUCKETS = 100_000
MAX_WINDOW_DAYS = 366 * 3
SAMPLE_SIZE = 12
InputText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS approved_planning_inputs (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        version INTEGER NOT NULL,
        record TEXT NOT NULL,
        observations TEXT NOT NULL,
        UNIQUE(workspace_id, version)
    )""",
    """CREATE TRIGGER IF NOT EXISTS immutable_planning_input
        BEFORE UPDATE ON approved_planning_inputs
        BEGIN SELECT RAISE(ABORT, 'Approved planning inputs are immutable'); END""",
)


class ObservationWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    location_id: InputText
    start_date: date
    end_date: date
    complete_capture: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def valid_span(self):
        if not date(1900, 1, 1) <= self.start_date <= self.end_date <= date(2100, 12, 31):
            raise ValueError("Use an inclusive observation span from 1900 through 2100.")
        if (self.end_date - self.start_date).days >= MAX_WINDOW_DAYS:
            raise ValueError(f"An observation span can include up to {MAX_WINDOW_DAYS} calendar days.")
        return self


class PlanningInputRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: InputText
    dataset_revision: int = Field(ge=1, strict=True)
    configuration_version: int = Field(ge=1, strict=True)
    timezone: InputText
    demand_definition: Description
    demand_units: InputText
    observation_windows: list[ObservationWindow] = Field(min_length=1, max_length=100)
    source_file_id: InputText | None = None
    mapping_revision: int | None = Field(default=None, ge=1, strict=True)


def location_calendar(windows, config):
    """Enumerate the exact configured open buckets within bounded declared spans."""
    width = pd.Timedelta(minutes=config["bucket_minutes"])
    pieces = []
    total = 0
    for window in windows:
        for day in pd.date_range(window.start_date, window.end_date):
            if is_closed_date(day, config, window.location_id):
                continue
            start, end = staffed_window(day, config, window.location_id)
            total += int((end - start) / width)
            if total > MAX_CALENDAR_BUCKETS:
                raise ValueError("The observation calendar exceeds 100,000 open intervals. Review a shorter span.")
            pieces.append(pd.DataFrame({"location_id": window.location_id,
                                        "bucket_start": pd.date_range(start, end, freq=width, inclusive="left")}))
    return pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame(
        {"location_id": pd.Series(dtype=str), "bucket_start": pd.Series(dtype="datetime64[ns]")})


def sample_coordinates(frame):
    return [{"location_id": str(row.location_id), "bucket_start": row.bucket_start.isoformat()}
            for row in frame.head(SAMPLE_SIZE).itertuples(index=False)]


def _raw_observations(raw, mapping, bucket):
    timestamps = raw[mapping["timestamp_column"]]
    if column := mapping.get("time_column"):
        timestamps = combine_date_and_time(timestamps, raw[column])
    times = parse_datetime(timestamps, mapping["datetime_format"], mapping["day_first"])
    if not pd.api.types.is_datetime64_any_dtype(times) or times.dt.tz is not None:
        raise ValueError("Use reviewed local business timestamps without explicit offset columns.")
    locations = (raw[column].fillna("").astype(str).str.strip() if (column := mapping.get("location_column"))
                 else mapping["default_location"])
    quantities = pd.to_numeric(raw[column], errors="coerce") if (column := mapping.get("quantity_column")) else 1
    observations = pd.DataFrame({"location_id": locations, "bucket_start": times, "demand_units": quantities})
    invalid = observations.bucket_start.isna() | observations.location_id.eq("") | (
        ~np.isfinite(observations.demand_units) | observations.demand_units.lt(0))
    observations = observations.loc[~invalid].copy()
    observations["bucket_start"] = observations.bucket_start.dt.floor(f"{bucket}min")
    observations = observations.groupby(COORDINATES, as_index=False)["demand_units"].sum()
    return observations, {"source_rows": len(raw), "invalid_source_rows": int(invalid.sum()),
                          "duplicate_source_rows": int(raw.duplicated().sum())}


def _requirements(config, confirmed, request, locations):
    """Use the existing projection for recognized rules and block unapplied changes."""
    effective = solver_config(config)
    role_ids = {role["role_id"].casefold() for role in effective["roles"]}
    clean_text = lambda value: " ".join(value.casefold().split())
    support = {
        "business_type": lambda value: True,
        "location_count": lambda value: value == len(locations),
        "location": lambda value: clean_text(value) in {clean_text(name) for name in locations},
        "role": lambda value: clean_text(value) in role_ids,
        "timezone": lambda value: value == request.timezone,
        "demand_definition": lambda value: clean_text(value) == clean_text(request.demand_definition),
        "objective": lambda value: value == "Reduce labor costs",
    }
    for entry in confirmed:
        requirement = Requirement.model_validate(entry)
        if requirement.field in support:
            if not support[requirement.field](requirement.value):
                yield "unapplied_requirement", f"Reconcile confirmed {requirement.label.lower()} with this input."
            continue
        if requirement.field == "location_calendar":
            yield "unsupported_requirement", "Convert the confirmed opening exception to an explicit basic calendar policy before approval."
            continue
        if requirement.field in {"wait_target", "labor_budget", "service_rate", "individual_policy"}:
            yield "unsupported_requirement", f"{requirement.label} cannot be enforced by this basic planning workflow."
            continue
        projected = planning_preview(config, [requirement])
        label = requirement.label + (f" for {requirement.subject}" if requirement.subject else "")
        if projected["excluded"] or projected["config"] != config:
            yield "unapplied_requirement", f"Apply or reconcile the confirmed {label.lower()} in the approved configuration."


def _bad_local_intervals(calendar, zone, minutes):
    if calendar.empty:
        return calendar
    starts = calendar.bucket_start
    ends = starts + pd.Timedelta(minutes=minutes) - pd.Timedelta(microseconds=1)
    bad = starts.dt.tz_localize(zone, ambiguous="NaT", nonexistent="NaT").isna() | (
        ends.dt.tz_localize(zone, ambiguous="NaT", nonexistent="NaT").isna())
    return calendar.loc[bad]


class PlanningInputs:
    def __init__(self, store, preparation_fingerprint=None):
        self.store = store
        self.preparation_fingerprint = preparation_fingerprint
        with store.transaction() as conn:
            for statement in SCHEMA:
                conn.execute(statement)

    def _latest(self, conn, workspace_id):
        row = conn.execute("SELECT record FROM approved_planning_inputs WHERE workspace_id=? ORDER BY version DESC LIMIT 1",
                           (workspace_id,)).fetchone()
        return json.loads(row["record"]) if row else None

    def latest(self, workspace_id):
        with self.store.transaction(write=False) as conn:
            return self._latest(conn, workspace_id)

    def get(self, workspace_id, identifier):
        row = self.store.one("SELECT record FROM approved_planning_inputs WHERE workspace_id=? AND id=?",
                             (workspace_id, identifier))
        if row is None:
            raise HTTPException(404, "Approved planning input was not found in this workspace.")
        return json.loads(row["record"])

    @staticmethod
    def _mapping(conn, workspace_id, file_id, source_hash, sheet):
        if file_id is None:
            return None
        return conn.execute(
            """SELECT m.revision,m.body FROM intake_files f JOIN intake_file_mappings m ON f.id=m.file_id
               WHERE f.workspace_id=? AND f.id=? AND f.fingerprint=? AND m.sheet=?
               ORDER BY m.revision DESC LIMIT 1""", (workspace_id, file_id, source_hash, sheet or "")).fetchone()

    def _assess(self, conn, workspace_id, request):
        blockers, coverage, quality = [], {}, {}

        def block(code, message):
            blockers.append({"code": code, "message": message})

        def result(record=None, observations=None):
            current = self._latest(conn, workspace_id)
            ready = not blockers
            token = fingerprint([fingerprint(record), current["id"] if current else None]) if ready else None
            return {
                "ready": ready, "fingerprint": token, "blockers": blockers,
                "input": record, "coverage": coverage, "quality_findings": quality,
            }, observations

        workspace = self.store.workspace(workspace_id)
        if workspace is None:
            raise HTTPException(404, "Workspace not found.")
        if (workspace["active"] != request.dataset_id or workspace["revision"] != request.dataset_revision
                or workspace["replacement_pending"]):
            block("stale_dataset", "Activate the reviewed dataset and reload its current revision.")
        version, config = self.store.config(workspace_id)
        if not config or version != request.configuration_version:
            block("stale_configuration", "Save and reload the current approved business configuration.")
        if blockers:
            return result()

        metadata = self.store.metadata(request.dataset_id)
        if metadata is None or metadata.get("workspace_id") != workspace_id:
            block("source_missing", "The active dataset could not be restored. Validate and activate its source again.")
            return result()
        source = metadata["source"]
        source_hash, sheet = metadata["input_sha256"], metadata["description"]["sheet"]
        if self.preparation_fingerprint and metadata["fingerprint"] != self.preparation_fingerprint(config, source):
            block("stale_preparation", "The approved settings changed how this source must be prepared. Revalidate it first.")
        if "forecast_days" not in config.get("backtest_settings", {}):
            block("missing_horizon", "Set and save the forecast horizon in the approved configuration.")
        try:
            settings = effective_settings(config)
            zone = ZoneInfo(request.timezone)
        except (ValueError, ZoneInfoNotFoundError, KeyError):
            block("invalid_input_settings", "Supply a valid IANA timezone and supported forecast settings.")
        if blockers:
            return result()

        windows = sorted(request.observation_windows, key=lambda item: item.location_id)
        locations = {item.location_id for item in windows}
        if len(locations) != len(windows) or len({item.end_date for item in windows}) != 1:
            block("incompatible_observation_windows", "Provide one continuous inclusive window per location, ending on the same date.")
        last_date = windows[0].end_date
        business_revision, confirmed = self.store.config(workspace_id, "business-intake")
        for issue in _requirements(config, confirmed or [], request, locations):
            block(*issue)
        configured_locations = set(config.get("location_overrides", {}))
        if not configured_locations.issubset(locations):
            block("undeclared_location", "Include an observation window for every location with approved calendar or staffing overrides.")
        if not 1 <= settings["forecast_days"] <= 366:
            block("unsupported_horizon", "Choose a forecast horizon between one and 366 days.")
        if blockers:
            return result()

        if source == "raw":
            mapping = metadata["mapping"]
            filed = self._mapping(conn, workspace_id, request.source_file_id, source_hash, sheet)
            used = {key: mapping[key] for key in MAPPING_COLUMNS if mapping.get(key)}
            if not filed or filed["revision"] != request.mapping_revision or json.loads(filed["body"]) != used:
                block("unconfirmed_mapping", "Confirm every used column on the matching original attachment and selected worksheet, then review again.")
            if any(not window.complete_capture for window in windows):
                block("unconfirmed_observation_capture", "Confirm complete event capture for every declared location and date. A missing event can then be distinguished from missing data.")
            if blockers:
                return result()
            raw_id = mapping["raw_id"]
            upload = self.store.raw_info(raw_id)
            if (upload is None or upload["workspace_id"] != workspace_id or upload["sha256"] != source_hash
                    or upload["sheet"] != sheet):
                block("source_missing", "The mapped event source no longer matches the approved original worksheet.")
                return result()
            raw = self.store.raw(raw_id)
            if raw is None:
                block("source_missing", "The original event rows could not be restored. Upload the source again.")
                return result()
            try:
                observed, quality = _raw_observations(raw, mapping, config["bucket_minutes"])
                observed = validate_demand(observed, config["bucket_minutes"])
            except (ValueError, TypeError, KeyError) as exc:
                block("invalid_source_rows", str(exc))
                return result()
            if quality["invalid_source_rows"] or quality["duplicate_source_rows"]:
                block("uncertain_source_rows", "Correct invalid or duplicate event rows before approving their observed demand.")
            transformations = {"aggregation": "sum_quantity" if mapping.get("quantity_column") else "count_events",
                               "datetime_format": mapping["datetime_format"], "day_first": mapping["day_first"],
                               "default_location": mapping["default_location"] if not mapping.get("location_column") else None,
                               "bucket_assignment": "local interval start rounded down",
                               "absent_events": "zero only inside complete capture attestations"}
        elif source == "canonical":
            if request.source_file_id or request.mapping_revision is not None:
                block("unexpected_mapping", "Explicit interval data already uses fixed columns and expects no worksheet mapping revision.")
                return result()
            used = dict(zip(MAPPING_COLUMNS, ("bucket_start", None, "location_id", "demand_units")))
            try:
                observed = validate_demand(self.store.dataset(request.dataset_id), config["bucket_minutes"])
            except (ValueError, TypeError, AttributeError) as exc:
                block("invalid_source_rows", str(exc))
                return result()
            quality = {"source_rows": len(observed), "invalid_source_rows": 0, "duplicate_source_rows": 0}
            transformations = {"aggregation": "source_observed_interval_totals", "absent_intervals": "missing"}
        else:
            block("unsupported_source", "Use validated basic interval data or a reviewed raw worksheet.")
            return result()

        try:
            calendar = location_calendar(windows, config)
            future_windows = [window.model_copy(update={"start_date": last_date + timedelta(days=1),
                              "end_date": last_date + timedelta(days=settings["forecast_days"])}) for window in windows]
            future = location_calendar(future_windows, config)
        except (ValueError, TypeError, KeyError) as exc:
            block("unsupported_calendar", str(exc))
            return result()
        historic_bad = _bad_local_intervals(calendar, zone, config["bucket_minutes"])
        future_bad = _bad_local_intervals(future, zone, config["bucket_minutes"])
        if not historic_bad.empty or not future_bad.empty:
            block("unsupported_local_time", "An open interval overlaps a local clock transition. The current planner cannot distinguish that interval safely.")
        if calendar.empty or calendar.bucket_start.max().date() != last_date:
            block("unsupported_cutoff", "End the observation windows on the last fully observed date with at least one open location.")
        if future.empty:
            block("empty_future_calendar", "There are no approved operating intervals in the forecast horizon.")
        missing_locations = locations - set(calendar.location_id)
        if missing_locations:
            block("missing_operating_history", "Each declared location needs operating intervals in the observation window.")

        joined = calendar.merge(observed, on=COORDINATES, how="outer", indicator=True, validate="one_to_one")
        outside = joined.loc[joined._merge.eq("right_only")]
        absent = joined._merge.eq("left_only")
        explicit_zero = joined._merge.eq("both") & joined.demand_units.eq(0)
        inferred = int(absent.sum()) if source == "raw" else 0
        missing = 0 if source == "raw" else int(absent.sum())
        coverage.update(expected_intervals=len(calendar), observed_intervals=int(joined._merge.eq("both").sum()),
                        explicit_zero_intervals=int(explicit_zero.sum()), capture_attested_zero_intervals=inferred,
                        missing_intervals=missing, outside_intervals=len(outside),
                        unsupported_local_intervals=len(historic_bad) + len(future_bad),
                        sample_missing=sample_coordinates(joined.loc[absent]) if missing else [],
                        sample_outside=sample_coordinates(outside),
                        sample_unsupported_local_time=sample_coordinates(pd.concat([historic_bad, future_bad])))
        if missing:
            block("missing_open_intervals", f"{missing} open intervals are absent from the explicit data. Include real observation rows, including explicit zeros where observed.")
        if len(outside):
            block("outside_observation_windows", "Some dated demand rows fall outside the declared observation windows or the approved operating calendar.")
        if blockers:
            return result()

        joined["observation_status"] = np.where(absent, "capture_attested_zero",
                                                np.where(explicit_zero, "explicit_zero", "observed"))
        joined["demand_units"] = joined.demand_units.fillna(0)
        observations = joined[[*DEMAND_COLUMNS, "observation_status"]].sort_values(COORDINATES).reset_index(drop=True)
        demand = observations[DEMAND_COLUMNS]
        observed_days = demand.bucket_start.dt.normalize()
        n_days = settings["training_days"] + settings["evaluation_horizon_days"] * settings["folds"]
        by_location = demand.assign(day=observed_days).groupby("location_id").day.nunique()
        if not by_location.ge(n_days).all():
            block("insufficient_history", f"Each location needs {n_days} distinct operating dates for the approved chronological forecast evaluation.")
        validation_days = sorted(observed_days.unique())[-settings["evaluation_horizon_days"] * settings["folds"]:]
        if settings["metric"] == "wape" and not demand.loc[observed_days.isin(validation_days), "demand_units"].gt(0).any():
            block("undefined_metric", "WAPE is undefined for an all-zero validation period. Choose MAE or review the observations.")
        for model in settings["models"]:
            if reason := MODELS[model].ineligible_reason(demand):
                block("ineligible_forecast_model", f"{MODELS[model].label}: {reason}")
        if blockers:
            return result()

        return result({
            "schema_version": 1, "workspace_id": workspace_id,
            "dataset_id": request.dataset_id, "dataset_revision": request.dataset_revision,
            "dataset_fingerprint": fingerprint(demand), "observation_fingerprint": fingerprint(observations),
            "prepared_dataset_fingerprint": metadata["content_fingerprint"],
            "source_kind": source, "source_fingerprint": source_hash, "sheet": sheet,
            "source_file_id": request.source_file_id, "mapping_revision": request.mapping_revision,
            "confirmed_mapping": used, "demand_definition": request.demand_definition,
            "demand_units": request.demand_units, "timezone": zone.key, "bucket_minutes": config["bucket_minutes"],
            "observation_windows": [window.model_dump(mode="json") for window in windows], "coverage": coverage,
            "configuration_version": version, "business_revision": business_revision,
            "confirmed_operational_requirements": confirmed or [], "config": config, "settings": settings,
            "quality_findings": quality, "transformations": transformations,
            "forecast_horizon_days": settings["forecast_days"],
            "planning_objective": "minimize_weighted_shortages_then_estimated_wages",
        }, observations)

    def assess(self, workspace_id, request):
        with self.store.transaction(write=False) as conn:
            result, _ = self._assess(conn, workspace_id, request)
        return result

    def approve(self, workspace_id, request, reviewed_fingerprint, authorize=None):
        # Reconstruct the reviewed evidence under a read snapshot. Reserve the
        # write lock for rechecking revisions and inserting the immutable row.
        with self.store.transaction(write=False) as conn:
            assessed, observations = self._assess(conn, workspace_id, request)
        if not assessed["ready"]:
            raise HTTPException(422, {"message": "Planning input is blocked. Review the current readiness assessment.",
                                      "blockers": assessed["blockers"]})
        content = assessed["input"]
        digest = fingerprint(content)
        frozen = encode(frame_payload(observations))
        with self.store.transaction() as conn:
            if authorize is not None:
                authorize()
            self._check_sources(conn, workspace_id, content)
            current = self._latest(conn, workspace_id)
            current_token = fingerprint([digest, current["id"] if current else None])
            same = current and current["fingerprint"] == digest
            if same and reviewed_fingerprint in (current_token, current["reviewed_fingerprint"]):
                return current
            if current_token != reviewed_fingerprint:
                raise HTTPException(409, "Planning input evidence changed. Review the latest assessment before approving.")
            record = {**content, "fingerprint": digest, "id": uuid4().hex, "reviewed_fingerprint": reviewed_fingerprint,
                      "version": current["version"] + 1 if current else 1, "created_at": datetime.now(timezone.utc).isoformat()}
            conn.execute("INSERT INTO approved_planning_inputs VALUES(?,?,?,?,?)",
                         (record["id"], workspace_id, record["version"], encode(record), frozen))
            return record

    def _check_sources(self, conn, workspace_id, record):
        state = self.store.workspace(workspace_id)
        metadata = self.store.metadata(record["dataset_id"])
        if (state is None or state["active"] != record["dataset_id"] or state["revision"] != record["dataset_revision"]
                or state["replacement_pending"] or not metadata or metadata["workspace_id"] != workspace_id
                or metadata["content_fingerprint"] != record["prepared_dataset_fingerprint"]
                or metadata["input_sha256"] != record["source_fingerprint"]
                or metadata["description"]["sheet"] != record["sheet"]
                or self.store.config(workspace_id)[0] != record["configuration_version"]
                or self.store.config(workspace_id, "business-intake")[0] != record["business_revision"]):
            raise HTTPException(409, "Dataset or approved configuration changed. Review a new planning input.")
        if record["source_kind"] == "raw":
            mapping = self._mapping(conn, workspace_id, record["source_file_id"], record["source_fingerprint"], record["sheet"])
            if (not mapping or mapping["revision"] != record["mapping_revision"]
                    or json.loads(mapping["body"]) != record["confirmed_mapping"]):
                raise HTTPException(409, "The confirmed worksheet mapping changed. Review a new planning input.")

    def require_current(self, workspace_id, identifier=None):
        with self.store.transaction(write=False) as conn:
            current = self._latest(conn, workspace_id)
            if identifier is not None and (not current or current["id"] != identifier):
                self.get(workspace_id, identifier)
                raise HTTPException(409, "Select the latest approved planning input before calculating.")
            if current is None:
                raise HTTPException(409, "Review and approve a validated planning input first.")
            self._check_sources(conn, workspace_id, current)
            return current

    def resolve(self, workspace_id, identifier=None):
        with self.store.transaction(write=False) as conn:
            current = self.require_current(workspace_id, identifier)
            row = conn.execute("SELECT observations FROM approved_planning_inputs WHERE workspace_id=? AND id=?",
                               (workspace_id, current["id"])).fetchone()
            observations = restore_frame(json.loads(row["observations"]))
        if fingerprint(observations) != current["observation_fingerprint"]:
            raise HTTPException(409, "Approved observations failed their integrity check. Review the dataset again.")
        return current, observations[DEMAND_COLUMNS]

"""Immutable planning runs shared by dashboard, chat and exports."""

from concurrent.futures import Future
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from math import isfinite
from threading import RLock
from uuid import uuid4

import pandas as pd
import scipy

from forecast_candidates import MODELS, build_future_calendar, default_models, rolling_backtest_models, score_forecast, select_best_model, validate_parameters
from forecast_confidence import CONFIDENCE_LEVELS, apply_confidence
from planning_engine.run_export import with_run_metadata
from planning_engine.workflow import make_plan, run_planning_workflow, solver_config, write_plan_workbook
from staffing_optimizer import shortage_ledger
from job_cancellation import ACTIVE_JOB, check_cancelled


APP_VERSION = "1.0.0"
FORECAST_RUNTIME = {library: version(library) for library in ("numpy", "pandas", "scikit-learn", "statsmodels")}
PLAN_TABLES = ("coverage", "fixed_coverage", "shortages", "shifts")
METRIC_UNITS = {
    "demand_units": "demand units", "paid_hours": "worker-hours", "active_hours": "worker-hours",
    "estimated_labor_cost": "USD", "ordinary_shortage_slots": "role worker-intervals",
    "fixed_shortage_slots": "fixed requirement worker-intervals",
    "uncovered_worker_slots": "additional worker-intervals", "weighted_shortage": "objective units",
    "continuity_shortage": "full-period workers",
    "mean_wait_started_seconds": "seconds", "scheduled_servers": "servers",
}


def dumps(value):
    def encode(item):
        if isinstance(item, (datetime, date)):
            return item.isoformat()
        if hasattr(item, "item"):
            return item.item()
        raise TypeError(f"Unsupported planning result value {type(item).__name__}")
    return json.dumps(value, default=encode, allow_nan=False, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def records(frame):
    finite = frame.replace([float("inf"), -float("inf")], None)
    return finite.astype(object).where(finite.notna(), None).to_dict(orient="records")


def frame(rows):
    table = pd.DataFrame(rows)
    for column in ("bucket_start", "shift_start", "shift_end", "coverage_start", "coverage_end", "coverage_until"):
        if column in table:
            table[column] = pd.to_datetime(table[column], format="ISO8601")
    if "eligible_roles" in table:
        table["eligible_roles"] = table["eligible_roles"].map(tuple)
    return table


def fingerprint(data):
    if isinstance(data, pd.DataFrame):
        data = records(data.sort_index(axis=1))
    return sha256(dumps(data).encode()).hexdigest()


def effective_settings(config, settings=None):
    saved = config.get("backtest_settings", {})
    if not isinstance(saved, dict):
        raise ValueError("Forecast settings must be an object.")
    defaults = dict(metric="mae", folds=1, training_days=28, evaluation_horizon_days=7,
                    forecast_days=7, confidence_label="Typical", models=default_models(), model_parameters={})
    supplied = settings or {}
    answer = {key: deepcopy(supplied.get(key, saved.get(key, value))) for key, value in defaults.items()}
    if answer["metric"] not in ("mae", "wape") or answer["confidence_label"] not in CONFIDENCE_LEVELS:
        raise ValueError("Choose a supported forecast metric and planning protection level.")
    if any(type(answer[key]) is not int or answer[key] < 1
           for key in ("folds", "training_days", "evaluation_horizon_days", "forecast_days")):
        raise ValueError("Forecast horizons, folds and training days must be positive whole numbers.")
    models = answer["models"]
    if not isinstance(models, list) or not models or any(not isinstance(model, str) or model not in MODELS for model in models):
        raise ValueError("Choose at least one supported forecasting method.")
    if len(models) != len(set(models)):
        raise ValueError("Choose each forecasting method once.")
    validate_parameters(answer["model_parameters"])
    return answer


@dataclass(frozen=True)
class PlanningRun:
    id: str
    owner: str
    manifest_json: str
    result_json: str
    workbook: bytes
    selection_json: str = ""

    @property
    def manifest(self):
        return json.loads(self.manifest_json)

    def result(self):
        return json.loads(self.result_json)

    @property
    def download_url(self):
        return f"/api/runs/{self.id}/workbook"

    def forecast_selection(self, result):
        selection = json.loads(self.selection_json)
        selection["scorecard"] = frame(selection["scorecard"])
        selection["scorecard"].attrs["diagnostics"] = result["forecast_diagnostics"]
        return selection

    def chat_result(self):
        result = self.result()
        scope = self.manifest["scope"]
        selection = self.forecast_selection(result)
        empty = empty_plan()
        plan = {key: frame(result[key]) if result[key] else empty[key].copy() for key in PLAN_TABLES}
        plan.update(result["summary"], status=result["status"])
        forecast = frame(result["forecast"]) if result["forecast"] else pd.DataFrame(columns=["location_id", "bucket_start", "prediction"])
        return {**result, "forecast": forecast, "plan": plan, "selection": selection,
                "start": pd.Timestamp(scope["start"]), "days": scope["days"], "location": scope["location"],
                "confidence": result["run"]["assumptions"]["confidence"]}


class _RunExecution:
    def __init__(self):
        self.requests: dict[tuple[str, str], Future] = {}
        self.lock = RLock()

    def execute(self, owner, key, compute, commit_guard=None):
        # Only an in-flight computation needs a shared Future. Subsequent
        # requests retrieve its immutable result through the store.
        with self.lock:
            existing = self.completed_request(owner, key)
            if existing:
                return existing
            pending = self.requests.get((owner, key))
            first = pending is None
            if first:
                pending = self.requests[(owner, key)] = Future()
        if not first:
            while not pending.done():
                check_cancelled()
                from concurrent.futures import TimeoutError
                try:
                    return pending.result(timeout=.1)
                except TimeoutError:
                    continue
            return pending.result()
        try:
            run = self.publish(compute(), key, commit_guard=commit_guard)
            pending.set_result(run)
            return run
        except BaseException as error:
            pending.set_exception(error)
            raise
        finally:
            with self.lock:
                self.requests.pop((owner, key), None)



class RunStore(_RunExecution):
    """In-memory store for standalone planner callers without an application database."""
    def __init__(self):
        super().__init__()
        self.runs: dict[str, PlanningRun] = {}
        self.keys: dict[tuple[str, str], str] = {}

    def get(self, run_id):
        with self.lock:
            return self.runs.get(run_id)

    def completed_request(self, owner, key):
        with self.lock:
            return self.runs.get(self.keys.get((owner, key)))

    def publish(self, run, request_key=None, *, commit_guard=None):
        with self.lock:
            if commit_guard:
                commit_guard()
            if run.id in self.runs:
                raise ValueError("A completed run already has this identity.")
            self.runs[run.id] = run
            if request_key:
                self.keys[run.owner, request_key] = run.id
        return run


class DurableRunStore(_RunExecution):
    """Application store backed by the same transaction as the rest of the workspace."""
    def __init__(self, database):
        super().__init__()
        self.db = database

    def get(self, run_id):
        row = self.db.one("SELECT * FROM planning_runs WHERE id=?", (run_id,))
        return (PlanningRun(row["id"], row["workspace_id"] or row["session_id"], row["manifest"],
                            row["result"], row["workbook"], row["selection"]) if row else None)

    def completed_request(self, owner, key):
        with self.db.transaction(write=False):
            row = self.db.one("SELECT id FROM planning_runs WHERE request_key=? AND (workspace_id=? OR session_id=?)",
                              (key, owner, owner))
            return self.get(row["id"]) if row else None

    def publish(self, run, request_key=None, *, commit_guard=None):
        with self.db.transaction() as db:
            if commit_guard:
                commit_guard()
            if db.execute("SELECT 1 FROM planning_runs WHERE id=?", (run.id,)).fetchone():
                raise ValueError("A completed run already has this identity.")
            if request_key:
                existing = self.completed_request(run.owner, request_key)
                if existing:
                    return existing
            workspace = db.execute("SELECT id FROM workspaces WHERE id=?", (run.owner,)).fetchone()
            if not workspace and not db.execute("SELECT 1 FROM sessions WHERE id=?", (run.owner,)).fetchone():
                raise ValueError("The workspace for this run no longer exists.")
            db.execute("INSERT INTO planning_runs VALUES(?,?,?,?,?,?,?,?)",
                       (run.id, run.owner if workspace else None, None if workspace else run.owner, request_key,
                        run.manifest_json, run.result_json, run.workbook, run.selection_json))
            control = ACTIVE_JOB.get()
            if control:
                control.publish(run.id)
        return run

def run_manifest(run_id, kind, dataset_fingerprint, configuration, scope, forecast, assumptions,
                 *, dataset_id=None, revision=None, parent=None, warnings=()):
    return {
        "id": run_id, "kind": kind, "schema_version": 1, "application_version": APP_VERSION,
        "solver": {"name": "SciPy/HiGHS MILP", "scipy_version": scipy.__version__},
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset_id": dataset_id, "dataset_revision": revision, "dataset_fingerprint": dataset_fingerprint,
        "configuration": configuration, "scope": scope, "forecasting": {**forecast, "runtime": FORECAST_RUNTIME},
        "assumptions": assumptions, "parent_run_id": parent, "warnings": list(warnings),
    }


def change_rules(config, role, ratio, cap):
    effective = solver_config(deepcopy(config))
    if ratio is not None:
        if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not isfinite(ratio) or ratio <= 0:
            raise ValueError("Demand units per worker must be a positive finite number.")
        # Location rules replace the default list. A scenario may affect either list.
        lists = [effective["coverage_rules"]]
        lists.extend(value["coverage_rules"] for value in effective.get("location_overrides", {}).values()
                     if "coverage_rules" in value)
        targets = {rule["role_id"] for rules in lists for rule in rules if rule["type"] == "ratio"}
        target = role or (next(iter(targets)) if len(targets) == 1 else None)
        if target not in targets:
            raise ValueError("Choose a role with an applicable demand ratio.")
        for rules in lists:
            for rule in rules:
                if rule["type"] == "ratio" and rule["role_id"] == target:
                    rule["demand_units_per_worker"] = ratio
    if cap is not None:
        if role is None or type(cap) is not int or cap < 0:
            raise ValueError("Choose one role and a nonnegative whole-number staffing cap.")
        entry = next(item for item in effective["roles"] if item["role_id"] == role)
        original_cap = entry.get("maximum_headcount")
        if original_cap is not None and cap > original_cap:
            raise ValueError("The scenario cannot exceed the configured staffing cap.")
        entry["maximum_headcount"] = cap
    # Apply the scenario to the effective rules without reinterpreting legacy role definitions.
    if (ratio is not None or cap is not None) and "role_definitions" in effective:
        del effective["role_definitions"]
    return effective


def empty_plan():
    return {
        "status": "CLOSED_SCOPE", "solver_status": "not_required", "coverage_status": "covered",
        "weighted_shortage": 0, "estimated_labor_cost": 0, "paid_hours": 0, "active_hours": 0,
        "ordinary_shortage_slots": 0, "fixed_shortage_slots": 0, "uncovered_worker_slots": 0,
        "coverage": pd.DataFrame(columns=["location_id", "bucket_start", "role_id", "shortage_headcount", "shortage_weight"]),
        "shifts": pd.DataFrame(columns=["location_id", "role_id", "shift_start", "shift_end", "headcount",
                                          "paid_hours", "active_hours", "estimated_labor_cost"]),
        "fixed_coverage": pd.DataFrame(columns=["location_id", "bucket_start", "eligible_roles",
                                                  "constraint_type", "shortage_headcount"]),
        "shortages": pd.DataFrame(columns=["location_id", "bucket_start", "ordinary_shortage_slots",
                                             "fixed_shortage_slots", "uncovered_worker_slots"]),
    }


def role_view(plan, role):
    whole = {key: plan[key] for key in ("estimated_labor_cost", "paid_hours", "active_hours", "weighted_shortage",
             "ordinary_shortage_slots", "fixed_shortage_slots", "uncovered_worker_slots", "coverage_status")}
    coverage = plan["coverage"]
    shifts = plan["shifts"]
    fixed = plan["fixed_coverage"]
    if coverage.empty:
        return plan, whole
    coverage = coverage.loc[coverage["role_id"].eq(role)]
    shifts = shifts.loc[shifts["role_id"].eq(role)]
    if not fixed.empty:
        fixed = fixed.loc[fixed["eligible_roles"].map(lambda roles: role in roles)]
    ordinary = int(coverage["shortage_headcount"].sum())
    fixed_short = int(fixed["shortage_headcount"].sum()) if not fixed.empty else 0
    ledger = shortage_ledger(coverage, fixed)
    missing = int(ledger["uncovered_worker_slots"].sum())
    return {**plan, "coverage": coverage, "shifts": shifts, "fixed_coverage": fixed, "shortages": ledger,
            "estimated_labor_cost": float(shifts["estimated_labor_cost"].sum()),
            "paid_hours": float((shifts["paid_hours"] * shifts["headcount"]).sum()),
            "active_hours": float((shifts["active_hours"] * shifts["headcount"]).sum()),
            "ordinary_shortage_slots": ordinary, "fixed_shortage_slots": fixed_short,
            "uncovered_worker_slots": missing,
            "weighted_shortage": float((coverage["shortage_headcount"] * coverage["shortage_weight"]).sum()) + fixed_short,
            "coverage_status": "soft_shortage" if ordinary or fixed_short else "covered",
            }, whole


def summarize(plan, forecast):
    return {
        "demand_units": float(forecast["prediction"].sum()),
        **{key: plan[key] for key in ("estimated_labor_cost", "paid_hours", "active_hours", "weighted_shortage",
                                     "ordinary_shortage_slots", "fixed_shortage_slots", "uncovered_worker_slots",
                                     "solver_status", "coverage_status")},
    }


def planning_scope(demand, start, days, location, role, config):
    origin = demand["bucket_start"].max().normalize() + pd.Timedelta(days=1)
    start = pd.Timestamp(start) if start is not None else origin
    if pd.isna(start) or start.tzinfo is not None or start != start.normalize() or start < origin:
        raise ValueError("Choose a whole local planning date after the final historical observation.")
    if type(days) is not int or days < 1:
        raise ValueError("Planning days must be a positive whole number.")
    if location is not None and location not in set(demand["location_id"]):
        raise ValueError("Choose a location in the active dataset.")
    if role is not None and role not in {item["role_id"] for item in config["roles"]}:
        raise ValueError("Choose a role in the business configuration.")
    return origin, start, {"start": start.date().isoformat(), "end": (start.date() + pd.Timedelta(days=days - 1)).isoformat(),
                           "days": days, "location": location, "role": role}


def forecast_scope(demand, config, settings, origin, start, scope, progress):
    """Evaluate frozen observations and forecast exactly the requested calendar."""
    progress(10, "Evaluating forecast models")
    predictions, scorecard = rolling_backtest_models(
        demand, settings["models"], settings["evaluation_horizon_days"], settings["folds"],
        settings["training_days"], model_parameters=settings["model_parameters"])
    model = select_best_model(scorecard, settings["metric"])
    selection = dict(model_name=model, scorecard=scorecard, metric=settings["metric"],
                     model_parameters=settings["model_parameters"])
    end = start + pd.Timedelta(days=scope["days"])
    progress(45, "Forecasting demand on the approved calendar")
    forecast = score_forecast(demand, config, model, (end - origin).days, model_parameters=settings["model_parameters"])
    forecast = forecast.loc[(forecast["bucket_start"] >= start) & (forecast["bucket_start"] < end)]
    if scope["location"] is not None:
        forecast = forecast.loc[forecast["location_id"].eq(scope["location"])]
    return selection, apply_confidence(forecast, predictions, model, settings["confidence_label"])


class BasicPlanning:
    def __init__(self, store):
        self.store = store

    def reusable_forecast(self, owner, parent, request):
        """Recover only forecast evidence, then let the child scope solve its own staffing problem."""
        source = self.store.get(parent)
        if source is None or source.owner != owner:
            return None
        manifest = source.manifest
        scope = request["scope"]
        source_scope = manifest["scope"]
        methods = manifest["forecasting"]
        if (manifest["kind"] != "basic" or manifest["application_version"] != request["application_version"]
                or manifest["dataset_id"] != request["dataset"] or manifest["dataset_revision"] != request["revision"]
                or manifest["dataset_fingerprint"] != request["data"]
                or manifest.get("planning_input") != request.get("planning_input")
                or methods["runtime"] != request["forecast_runtime"] or methods["settings"] != request["settings"]
                or manifest["assumptions"]["demand_change_pct"] is not None
                or source_scope["start"] != scope["start"] or source_scope["days"] != scope["days"]
                or source_scope["location"] not in (None, scope["location"])):
            return None
        # Both paths fit and score the same complete dataset and calendar. The
        # location only selects rows afterwards. Calibration uses global
        # backtest residuals or complete direct quantiles validated at scoring.
        result = source.result()
        if result["config"] != request["config"] or not result["forecast"]:
            return None
        forecast = frame(result["forecast"])
        if scope["location"] is not None:
            forecast = forecast.loc[forecast["location_id"].eq(scope["location"])]
        if forecast.empty:
            return None
        selection = source.forecast_selection(result)
        # JSON keys are sorted on disk. Restore the forecast table order also
        # used in workbooks that were generated before forecast reuse.
        columns = ["location_id", "bucket_start", "prediction", "prediction_q80", "prediction_q90",
                   "model_name", "point_prediction"]
        if MODELS[selection["model_name"]].direct_quantiles:
            columns.extend(("confidence_source", "confidence_adjustment", "confidence_label", "confidence_quantile"))
        else:
            columns.extend(("confidence_label", "confidence_quantile", "confidence_adjustment", "confidence_source"))
        return selection, forecast[[column for column in columns if column in forecast]].copy()

    def execute(self, owner, demand, config, settings, *, dataset_id=None, revision=None, start=None, days=None,
                location=None, role=None, confidence=None, demand_change_pct=None, units_per_worker=None,
                role_cap=None, parent=None, commit_guard=None, progress=None, base_workflow=run_planning_workflow,
                dataset_fingerprint=None, planning_input=None):
        if demand.empty:
            raise ValueError("Choose a dataset with historical demand.")
        settings = effective_settings(config, settings)
        days = settings["forecast_days"] if days is None else days
        confidence = settings["confidence_label"] if confidence is None else confidence
        if confidence not in CONFIDENCE_LEVELS:
            raise ValueError("Choose a supported planning protection level.")
        if demand_change_pct is not None and (isinstance(demand_change_pct, bool)
                or not isinstance(demand_change_pct, (int, float)) or not isfinite(demand_change_pct) or demand_change_pct < -100):
            raise ValueError("The demand change must be finite and at least -100 percent.")
        original_config = solver_config(deepcopy(config))
        origin, start, scope = planning_scope(demand, start, days, location, role, original_config)
        if planning_input:
            if (start - origin).days + days > planning_input["forecast_days"]:
                raise ValueError("The requested dates exceed the approved forecast horizon.")
            if units_per_worker is not None:
                raise ValueError("Approve a revised staffing ratio before calculating with it.")
        effective = change_rules(config, role, units_per_worker, role_cap)
        source_fingerprint = dataset_fingerprint or fingerprint(demand)
        input_locations = sorted(demand.location_id.unique())
        settings.update(forecast_days=days, confidence_label=confidence)
        assumptions = dict(confidence=confidence, demand_change_pct=demand_change_pct, units_per_worker=units_per_worker,
                           role_cap=role_cap, role_scope_note=(
                               "In a role view, wages and ordinary shortages refer to that role. Shared-window deficits refer "
                               "to the full eligible pool. Uncovered worker-intervals cover these represented obligations. "
                               "Whole-plan totals cover all roles and pools."
                               if role is not None else None))
        request = dict(dataset=dataset_id, revision=revision, data=source_fingerprint, config=config,
                       scope=scope, assumptions=assumptions, settings=settings, application_version=APP_VERSION,
                       forecast_runtime=FORECAST_RUNTIME, solver_version=scipy.__version__)
        if planning_input:
            request["planning_input"] = planning_input
        key = fingerprint(request)
        progress = progress or (lambda *_: None)

        def compute():
            from backend.role_verification import role_input_context, verify_role_plan
            from backend.verification_receipts import bind_receipt
            base_book = None
            forecast_source = None
            for model in settings["models"]:
                reason = MODELS[model].ineligible_reason(demand)
                if reason:
                    raise ValueError(f"{MODELS[model].label}: {reason}")
            if role is not None and units_per_worker is None and role_cap is None:
                full = self.execute(owner, demand, config, settings, dataset_id=dataset_id, revision=revision,
                                    start=start, days=days, location=location, confidence=confidence,
                                    demand_change_pct=demand_change_pct, parent=parent, commit_guard=commit_guard,
                                    progress=progress, base_workflow=base_workflow, dataset_fingerprint=source_fingerprint,
                                    planning_input=planning_input)
                existing = full.chat_result()
                forecast, plan, selection = existing["forecast"], existing["plan"], existing["selection"]
            elif (start == origin and location is None and not any(
                item is not None for item in (demand_change_pct, units_per_worker, role_cap)
            ) and not build_future_calendar(demand, effective, days).empty):
                selection, result = base_workflow(demand, effective, settings, progress)
                forecast, plan = result["forecast"], result["plan"]
                base_book = result["workbook"]
            else:
                recovered = self.reusable_forecast(owner, parent, request) if parent else None
                if recovered is not None:
                    forecast_source = parent
                selection, forecast, plan = self.scoped(demand, effective, settings, origin, start, scope,
                                                        demand_change_pct, progress, recovered)
            if "continuity_shortage" not in plan:
                fixed = plan["fixed_coverage"]
                plan["continuity_shortage"] = (int(fixed.loc[fixed.constraint_type.eq("continuity"), "shortage_headcount"].sum())
                                                if not fixed.empty else 0)
            decision_metrics = verify_role_plan(plan, forecast, effective, scope, input_locations,
                                               timezone=planning_input.get("timezone") if planning_input else None)
            full_summary = None
            if role is not None:
                plan, full_summary = role_view(plan, role)
            run_id = uuid4().hex
            warnings = ["No open staffing intervals in this scope."] if forecast.empty else []
            if plan["coverage_status"] == "soft_shortage":
                warnings.append("Staffing constraints leave unmet coverage in the selected scope.")
            manifest = run_manifest(run_id, "basic", source_fingerprint, effective, scope,
                                    {"selected_model": selection["model_name"], "settings": settings,
                                     "parameters": selection["model_parameters"]}, assumptions,
                                    dataset_id=dataset_id, revision=revision, parent=parent, warnings=warnings)
            manifest["input_locations"] = input_locations
            if forecast_source:
                manifest["forecasting"]["reused_from_run_id"] = forecast_source
            if planning_input:
                manifest["planning_input"] = planning_input
            summary = summarize(plan, forecast)
            tables = {key: records(plan[key]) for key in PLAN_TABLES}
            result = dict(run_id=run_id, run=manifest, scope=scope, summary=summary, dataset_id=dataset_id,
                          dataset_revision=revision, config=config, model=selection["model_name"], status=plan["status"],
                          forecast=records(forecast), scorecard=records(selection["scorecard"]),
                          forecast_diagnostics=selection["scorecard"].attrs.get("diagnostics", []),
                          download_url=f"/api/runs/{run_id}/workbook", **summary, **tables)
            if full_summary is not None:
                result["whole_plan_summary"] = full_summary
            eligible = bool(planning_input and dataset_id is not None and role is None and effective == original_config
                            and decision_metrics["eligible_for_approval"])
            if role is not None:
                decision_metrics = {"reason": "A role projection omits other assignments needed to recount shared coverage.",
                                    "eligible_for_approval": False}
            receipt = bind_receipt("role_capacity", result,
                                   role_input_context(manifest, effective, input_locations),
                                   decision_metrics, eligible=eligible,
                                   outcome=("unverified_role_projection" if role is not None else
                                            "unverified_input_context" if dataset_id is None else
                                            "unverified_shortages_require_explicit_policy" if not decision_metrics["eligible_for_approval"]
                                            else None))
            result["decision_verification"] = manifest["decision_verification"] = receipt
            book_summary = {**summary, **{f"whole_plan_{key}": value for key, value in (full_summary or {}).items()}}
            # Rebuild the export from the independently checked assignments.
            # An opaque workbook returned by an upstream workflow is not proof
            # that its pre-existing sheets reconcile to this verified result.
            book = with_run_metadata(write_plan_workbook(forecast, plan), manifest, book_summary, {
                "Forecast data": result["forecast"], "Role shifts": tables["shifts"], "Ordinary coverage": tables["coverage"],
                "Fixed coverage": tables["fixed_coverage"], "Shortages": tables["shortages"],
                "Decision verification": [{"check": key, "value": value} for key, value in receipt.items()],
            })
            selection_record = dict(model_name=selection["model_name"], metric=selection["metric"],
                                    scorecard=result["scorecard"], model_parameters=selection["model_parameters"])
            return PlanningRun(run_id, owner, dumps(manifest), dumps(result), book, dumps(selection_record))

        run = self.store.execute(owner, key, compute, commit_guard=commit_guard)
        if commit_guard:
            commit_guard()
        return run

    @staticmethod
    def scoped(demand, config, settings, origin, start, scope, percent, progress, recovered=None):
        if recovered is None:
            selection, forecast = forecast_scope(demand, config, settings, origin, start, scope, progress)
        else:
            selection, forecast = recovered
            progress(45, "Using the compatible saved demand forecast")
        if percent is not None:
            forecast["prediction"] *= 1 + percent / 100
        if not forecast["prediction"].map(isfinite).all():
            raise ValueError("These demand assumptions exceed the supported numeric range.")
        if forecast.empty:
            return selection, forecast, empty_plan()
        plan, _ = make_plan(forecast, config, progress, include_workbook=False)
        return selection, forecast, plan

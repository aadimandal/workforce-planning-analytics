#!/usr/bin/env python3
"""Build validated canonical demand tables from a joined detail export.

The input is one row per demand record (for example, a registration) and
session. Source-specific joins intentionally happen before this script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd


REQUIRED_OUTPUT_COLUMNS = ["location_id", "bucket_start", "demand_units"]


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_config(config: dict) -> None:
    required = {"timezone", "bucket_minutes", "operating_hours", "source_columns"}
    missing = sorted(required - config.keys())
    if missing:
        raise ValueError(f"Configuration missing: {', '.join(missing)}")
    if int(config["bucket_minutes"]) <= 0 or 60 % int(config["bucket_minutes"]) != 0:
        raise ValueError("bucket_minutes must be a positive divisor of 60.")
    source_required = {"location_id", "session_id", "start", "end", "registration_id", "attendance_status", "event_type"}
    missing_source = sorted(source_required - config["source_columns"].keys())
    if missing_source:
        raise ValueError(f"source_columns missing: {', '.join(missing_source)}")


def parse_operating_hours(config: dict) -> dict[int, tuple[int, int]]:
    parsed: dict[int, tuple[int, int]] = {}
    for weekday, window in config["operating_hours"].items():
        if window is None:
            continue
        start, end = window.split("-")
        to_minutes = lambda value: int(value[:2]) * 60 + int(value[3:])
        start_minutes, end_minutes = to_minutes(start), to_minutes(end)
        if not 0 <= start_minutes < end_minutes <= 24 * 60:
            raise ValueError(f"Invalid operating-hours window for weekday {weekday}: {window}")
        parsed[int(weekday)] = (start_minutes, end_minutes)
    if not parsed:
        raise ValueError("At least one operating-hours window is required.")
    return parsed


def build_open_calendar(locations: list[str], start: pd.Timestamp, end: pd.Timestamp,
                        operating_hours: dict[int, tuple[int, int]], bucket_minutes: int) -> pd.DataFrame:
    rows = []
    for date in pd.date_range(start.normalize(), end.normalize(), freq="D"):
        hours = operating_hours.get(date.dayofweek)
        if hours is None:
            continue
        open_minutes, close_minutes = hours
        for offset in range(open_minutes, close_minutes, bucket_minutes):
            bucket = date + pd.Timedelta(minutes=offset)
            rows.extend({"location_id": location, "bucket_start": bucket, "is_open": 1} for location in locations)
    return pd.DataFrame(rows)


def prepare(input_path: Path, config_path: Path, out_dir: Path) -> dict[str, pd.DataFrame]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    validate_config(config)
    operating_hours = parse_operating_hours(config)
    bucket_minutes = int(config["bucket_minutes"])
    source = pd.read_csv(input_path, dtype=str)
    columns = config["source_columns"]
    required_source_columns = list(columns.values())
    missing = sorted(set(required_source_columns) - set(source.columns))
    if missing:
        raise ValueError(f"Input is missing mapped columns: {', '.join(missing)}")

    data = pd.DataFrame({name: source[column] for name, column in columns.items()})
    for column in ("location_id", "session_id", "registration_id", "attendance_status", "event_type"):
        data[column] = data[column].fillna("").str.strip()
    data["start"] = pd.to_datetime(data["start"], errors="coerce")
    data["end"] = pd.to_datetime(data["end"], errors="coerce")
    invalid_time = data["start"].isna() | data["end"].isna() | (data["end"] <= data["start"])
    if invalid_time.any():
        raise ValueError(f"{int(invalid_time.sum())} rows have invalid or nonpositive session times.")
    if (data[["location_id", "session_id", "registration_id"]] == "").any().any():
        raise ValueError("location_id, session_id, and registration_id must be complete.")

    included_statuses = {str(value).casefold() for value in config.get("include_attendance_statuses", [])}
    excluded_types = {str(value).casefold() for value in config.get("exclude_event_types", [])}
    status = data["attendance_status"].str.casefold()
    event_type = data["event_type"].str.casefold()
    included = status.isin(included_statuses) if included_statuses else pd.Series(True, index=data.index)
    included &= ~event_type.isin(excluded_types)
    filtered = data.loc[included].copy()

    duplicate_records = int(filtered.duplicated(["location_id", "session_id", "registration_id"]).sum())
    filtered = filtered.drop_duplicates(["location_id", "session_id", "registration_id"])
    if filtered.empty:
        raise ValueError("No rows remain after status and event-type filters.")

    setup = pd.Timedelta(minutes=int(config.get("setup_buffer_minutes", 0)))
    cleanup = pd.Timedelta(minutes=int(config.get("cleanup_buffer_minutes", 0)))
    sessions = (filtered.groupby(["location_id", "session_id", "start", "end"], as_index=False)
                .agg(demand_units=("registration_id", "nunique")))
    sessions["coverage_start"] = sessions["start"] - setup
    sessions["coverage_end"] = sessions["end"] + cleanup

    loads = []
    frequency = f"{bucket_minutes}min"
    for row in sessions.itertuples(index=False):
        first = row.coverage_start.floor(frequency)
        final = (row.coverage_end - pd.Timedelta(nanoseconds=1)).floor(frequency)
        for bucket in pd.date_range(first, final, freq=frequency):
            loads.append({"location_id": row.location_id, "bucket_start": bucket, "demand_units": row.demand_units})
    observed = pd.DataFrame(loads).groupby(["location_id", "bucket_start"], as_index=False)["demand_units"].sum()

    calendar = build_open_calendar(sorted(filtered["location_id"].unique()), observed["bucket_start"].min(),
                                   observed["bucket_start"].max(), operating_hours, bucket_minutes)
    outside = observed.merge(calendar[["location_id", "bucket_start"]], on=["location_id", "bucket_start"], how="left", indicator=True)
    outside_count = int((outside["_merge"] == "left_only").sum())
    if outside_count:
        raise ValueError(f"{outside_count} observed demand buckets fall outside the configured operating calendar.")

    demand = calendar.merge(observed, on=["location_id", "bucket_start"], how="left")
    demand["demand_units"] = demand["demand_units"].fillna(0).astype(float)
    demand = demand[REQUIRED_OUTPUT_COLUMNS].sort_values(["location_id", "bucket_start"]).reset_index(drop=True)
    quality = pd.DataFrame([
        {"check": "input rows", "status": "PASS", "detail": str(len(source))},
        {"check": "included rows", "status": "PASS", "detail": str(len(filtered))},
        {"check": "duplicate demand records removed", "status": "WARN" if duplicate_records else "PASS", "detail": str(duplicate_records)},
        {"check": "outside operating calendar", "status": "PASS", "detail": "0"},
        {"check": "canonical demand rows", "status": "PASS", "detail": str(len(demand))},
        {"check": "timezone", "status": "INFO", "detail": str(config["timezone"])}
    ])
    out_dir.mkdir(parents=True, exist_ok=True)
    demand.to_csv(out_dir / "demand.csv", index=False)
    calendar.sort_values(["location_id", "bucket_start"]).to_csv(out_dir / "operating_calendar.csv", index=False)
    quality.to_csv(out_dir / "data_quality_report.csv", index=False)
    (out_dir / "run_manifest.json").write_text(json.dumps({
        "input_file": input_path.name,
        "input_sha256": file_hash(input_path),
        "config_file": config_path.name,
        "config_sha256": file_hash(config_path),
        "bucket_minutes": bucket_minutes,
        "timezone": config["timezone"]
    }, indent=2), encoding="utf-8")
    return {"demand": demand, "operating_calendar": calendar, "quality": quality}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Joined source-detail CSV")
    parser.add_argument("--config", required=True, type=Path, help="Business JSON configuration")
    parser.add_argument("--out", required=True, type=Path, help="Output directory")
    args = parser.parse_args()
    prepare(args.input, args.config, args.out)
    print(f"Wrote standardized planning data to {args.out.resolve()}")


if __name__ == "__main__":
    main()

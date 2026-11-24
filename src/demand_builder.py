"""Turn a simple sales or booking export into canonical planning demand."""
from __future__ import annotations

import numpy as np
import pandas as pd

from planning_calendar import is_closed_date, staffed_window

FORMAT_OPTIONS = {
    "ISO 8601 (recommended)": "ISO8601",
    "Year-month-day (2026-11-13 14:30)": "%Y-%m-%d %H:%M",
    "Year-month-day with seconds": "%Y-%m-%d %H:%M:%S",
    "Month/day/year (11/13/2026 14:30)": "%m/%d/%Y %H:%M",
    "Month/day/year with AM/PM": "%m/%d/%Y %I:%M %p",
    "Day/month/year (13/11/2026 14:30)": "%d/%m/%Y %H:%M",
    "Day/month/year with AM/PM": "%d/%m/%Y %I:%M %p",
    "Auto-detect mixed formats": "mixed",
}


def detect_datetime_format(values: pd.Series) -> tuple[str, bool]:
    """Return a safe default format and whether slash dates need user confirmation."""
    sample = values.dropna().astype(str).str.strip()
    sample = sample[sample.ne("")].head(100)
    if sample.empty:
        return "Auto-detect mixed formats", False
    slash = sample.str.contains(r"\d{1,2}/\d{1,2}/\d{4}", regex=True)
    ambiguous = bool(slash.any() and sample[slash].str.extract(r"(\d{1,2})/(\d{1,2})/")[0].astype(int).le(12).all()
                     and sample[slash].str.extract(r"(\d{1,2})/(\d{1,2})/")[1].astype(int).le(12).all())
    for label, fmt in FORMAT_OPTIONS.items():
        parsed = pd.to_datetime(sample, format=fmt, errors="coerce")
        if parsed.notna().all():
            return label, ambiguous
    return "Auto-detect mixed formats", ambiguous


def parse_datetime(values: pd.Series, format_label: str, day_first: bool = False) -> pd.Series:
    if format_label not in FORMAT_OPTIONS:
        raise ValueError("Choose a supported date/time format.")
    return pd.to_datetime(values.astype(str).str.strip(), format=FORMAT_OPTIONS[format_label], errors="coerce", dayfirst=day_first)


def combine_date_and_time(date_values: pd.Series, time_values: pd.Series) -> pd.Series:
    """Join separate date and time columns, removing Excel's midnight date suffix."""
    dates = date_values.astype(str).str.strip().str.replace(
        r"\s+00:00(?::00(?:\.0+)?)?$", "", regex=True
    )
    return dates + " " + time_values.astype(str).str.strip()


def build_demand(source: pd.DataFrame, timestamp_column: str, bucket_minutes: int, config: dict,
                 location_column: str | None = None, quantity_column: str | None = None,
                 default_location: str = "main_location", datetime_format: str = "Auto-detect mixed formats",
                 day_first: bool = False, time_column: str | None = None) -> dict[str, pd.DataFrame | int]:
    """Count rows or sum a quantity column into dense, local-time demand buckets."""
    if bucket_minutes not in {15, 30, 60}:
        raise ValueError("bucket_minutes must be 15, 30, or 60.")
    if timestamp_column not in source.columns:
        raise ValueError("Choose a timestamp column from the uploaded file.")
    timestamp_values = source[timestamp_column] if not time_column else combine_date_and_time(source[timestamp_column], source[time_column])
    data = pd.DataFrame({"bucket_start": parse_datetime(timestamp_values, datetime_format, day_first)})
    data["location_id"] = source[location_column].fillna("").astype(str).str.strip() if location_column else default_location
    invalid = data["bucket_start"].isna() | data["location_id"].eq("")
    if quantity_column:
        if quantity_column not in source.columns:
            raise ValueError("Choose a quantity column from the uploaded file.")
        data["demand_units"] = pd.to_numeric(source[quantity_column], errors="coerce")
        invalid |= ~np.isfinite(data["demand_units"]) | (data["demand_units"] < 0)
    else:
        data["demand_units"] = 1.0
    data = data.loc[~invalid].copy()
    if data.empty:
        raise ValueError("No usable rows remain after reading the selected timestamp and demand columns.")
    if not pd.api.types.is_datetime64_any_dtype(data["bucket_start"]) or data["bucket_start"].dt.tz is not None:
        raise ValueError("Use local business timestamps without timezone offsets.")
    data["bucket_start"] = data["bucket_start"].dt.floor(f"{bucket_minutes}min")
    observed = data.groupby(["location_id", "bucket_start"], as_index=False)["demand_units"].sum()

    rows = []
    for location_id, location_rows in observed.groupby("location_id"):
        dates = location_rows["bucket_start"].dt.normalize()
        for date in pd.date_range(dates.min(), dates.max(), freq="D"):
            if is_closed_date(date, config, location_id):
                continue
            start, end = staffed_window(date, config, location_id)
            for bucket_start in pd.date_range(start, end - pd.Timedelta(minutes=bucket_minutes), freq=f"{bucket_minutes}min"):
                rows.append({"location_id": location_id, "bucket_start": bucket_start})
    calendar = pd.DataFrame(rows, columns=["location_id", "bucket_start"]).drop_duplicates()
    calendar["bucket_start"] = pd.to_datetime(calendar["bucket_start"])
    outside = observed.merge(calendar, on=["location_id", "bucket_start"], how="left", indicator=True)
    issues = outside.loc[outside["_merge"].eq("left_only"), ["location_id", "bucket_start", "demand_units"]].copy()
    if not issues.empty:
        return {"demand": pd.DataFrame(), "issues": issues, "invalid_rows": int(invalid.sum())}
    demand = calendar.merge(observed, on=["location_id", "bucket_start"], how="left")
    demand["demand_units"] = demand["demand_units"].fillna(0.0)
    return {"demand": demand.sort_values(["location_id", "bucket_start"]).reset_index(drop=True),
            "issues": issues, "invalid_rows": int(invalid.sum())}

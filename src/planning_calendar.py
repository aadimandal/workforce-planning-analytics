"""Operating-hours and closure checks shared by forecasting and the app."""
from __future__ import annotations

import pandas as pd


def _location_config(config: dict, location_id: str | None = None) -> dict:
    override = config.get("location_overrides", {}).get(str(location_id), {}) if location_id is not None else {}
    return {**config, **override}


def is_closed_date(date: pd.Timestamp, config: dict, location_id: str | None = None) -> bool:
    config = _location_config(config, location_id)
    day = pd.Timestamp(date).normalize()
    if day.strftime("%Y-%m-%d") in config.get("special_operating_hours", {}):
        return False
    if day.day_of_week in {int(value) for value in config.get("closed_weekdays", [])}:
        return True
    if day.strftime("%Y-%m-%d") in set(config.get("closed_dates", [])):
        return True
    for date_range in config.get("closed_date_ranges", []):
        start = pd.Timestamp(date_range["start"]).normalize()
        end = pd.Timestamp(date_range["end"]).normalize()
        if start <= day <= end:
            return True
    return False


def staffed_window(date: pd.Timestamp, config: dict, location_id: str | None = None) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return the demand-covering operating window, excluding paid shift buffers."""
    config = _location_config(config, location_id)
    day = pd.Timestamp(date).normalize()
    opening, closing = config.get("special_operating_hours", {}).get(day.strftime("%Y-%m-%d"), config["operating_hours"][str(day.day_of_week)]).split("-")
    start = day + pd.Timedelta(opening + ":00")
    end = day + pd.Timedelta(closing + ":00")
    return start, end


def outside_operating_hours(demand: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Return demand rows outside the configured same-day operating windows."""
    columns = ["location_id", "bucket_start", "demand_units"]
    dated = demand[columns].assign(day=demand["bucket_start"].dt.normalize())
    issues = []
    for (location, day), rows in dated.groupby(["location_id", "day"], sort=False):
        if is_closed_date(day, config, location):
            issues.append(rows[columns].assign(reason="Closed date"))
        else:
            start, end = staffed_window(day, config, location)
            outside = rows.loc[(rows.bucket_start < start) | (rows.bucket_start >= end), columns]
            if not outside.empty:
                issues.append(outside.assign(reason="Outside staffing hours"))
    return pd.concat(issues).sort_index() if issues else pd.DataFrame(columns=[*columns, "reason"])

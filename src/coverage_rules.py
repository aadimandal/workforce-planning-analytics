"""Compile generic role coverage rules into bucket-level headcount requirements."""
from __future__ import annotations

import math
from pathlib import Path
import json

import pandas as pd


REQUIRED_FORECAST_COLUMNS = {"location_id", "bucket_start", "prediction"}



def headcount(value, context):
    amount = float(value)
    if not amount.is_integer() or amount < 0:
        raise ValueError(f"{context} needs a nonnegative integer headcount.")
    return int(amount)


def load_role_config(config_path: Path) -> tuple[dict[str, dict], list[dict]]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    declarations = config.get("roles", [])
    if any(not isinstance(role, dict) or not isinstance(role.get("role_id"), str) for role in declarations):
        raise ValueError("Each role must have a text role_id.")
    roles = {role["role_id"]: role for role in declarations}
    if len(roles) != len(config.get("roles", [])) or any(not role.strip() for role in roles):
        raise ValueError("Role identifiers must be nonempty and unique.")
    if not roles:
        raise ValueError("Configuration requires at least one role.")
    for role_id, role in roles.items():
        cost = float(role.get("hourly_cost", -1))
        if not math.isfinite(cost) or cost < 0:
            raise ValueError(f"Role '{role_id}' has an invalid hourly_cost.")
        maximum = role.get("maximum_headcount")
        if maximum is not None and (not float(maximum).is_integer() or float(maximum) < 0):
            raise ValueError(f"Role '{role_id}' has an invalid maximum_headcount.")
        weight = float(role.get("shortage_weight", 1))
        if not math.isfinite(weight) or weight < 0:
            raise ValueError(f"Role '{role_id}' has an invalid shortage_weight.")
    rules = config.get("coverage_rules", [])
    if not rules and not config.get("fixed_coverage_windows"):
        raise ValueError("Configuration requires at least one coverage rule.")
    unknown = sorted({str(rule.get("role_id")) for rule in rules} - set(roles))
    if unknown:
        raise ValueError(f"Coverage rules reference unknown roles: {', '.join(unknown)}")
    return roles, rules


def compile_requirements(forecast: pd.DataFrame, roles: dict[str, dict], rules: list[dict],
                         location_overrides: dict[str, dict] | None = None, *, fixed_windows=()) -> pd.DataFrame:
    """Apply all rules and keep the highest requirement per role/bucket."""
    missing = sorted(REQUIRED_FORECAST_COLUMNS - set(forecast.columns))
    if missing:
        raise ValueError(f"Forecast input missing: {', '.join(missing)}")
    data = forecast[list(REQUIRED_FORECAST_COLUMNS)].copy()
    data["bucket_start"] = pd.to_datetime(data["bucket_start"], errors="coerce")
    data["prediction"] = pd.to_numeric(data["prediction"], errors="coerce")
    if data.isna().any().any() or not data["prediction"].map(math.isfinite).all() or (data["prediction"] < 0).any():
        raise ValueError("Forecast input contains invalid location, timestamp, or prediction values.")
    if data.duplicated(["location_id", "bucket_start"]).any():
        raise ValueError("Forecast input contains duplicate location/time buckets.")

    compiled = []
    fixed_roles = {str(role).strip() for window in fixed_windows for role in window.get("eligible_roles", [])}
    if fixed_roles - roles.keys():
        raise ValueError("Fixed coverage references an unknown role.")
    for location_id, location_data in data.groupby("location_id", sort=False):
        location_rules = (location_overrides or {}).get(str(location_id), {}).get("coverage_rules", rules)
        unknown = sorted({str(rule.get("role_id")) for rule in location_rules} - set(roles))
        if unknown:
            raise ValueError(f"Location '{location_id}' rules reference unknown roles: {', '.join(unknown)}")
        # A permitted shift may need to start before a window to satisfy minimum
        # duration. Include the entire operating grid for fixed-only roles.
        ordinary_roles = {str(rule["role_id"]) for rule in location_rules}
        for role in sorted(fixed_roles - ordinary_roles):
            compiled.append(location_data[["location_id", "bucket_start"]].assign(role_id=role, required_headcount=0))
        for rule in location_rules:
            rule_type = rule.get("type")
            role_id = str(rule["role_id"])
            if rule_type == "static":
                value = headcount(rule.get("minimum_headcount", -1), f"Static rule for '{role_id}'")
                required = pd.Series(value, index=location_data.index)
            elif rule_type == "ratio":
                divisor = float(rule.get("demand_units_per_worker", 0))
                if not math.isfinite(divisor) or divisor <= 0:
                    raise ValueError(f"Ratio rule for '{role_id}' needs demand_units_per_worker > 0.")
                required = location_data["prediction"].map(lambda value: math.ceil(value / divisor))
            elif rule_type == "threshold":
                threshold = float(rule.get("threshold", -1))
                minimum = headcount(rule.get("minimum_headcount", -1), f"Threshold rule for '{role_id}'")
                if not math.isfinite(threshold) or threshold < 0:
                    raise ValueError(f"Threshold rule for '{role_id}' needs non-negative threshold and minimum_headcount.")
                required = (location_data["prediction"] >= threshold).astype(int) * minimum
            else:
                raise ValueError(f"Unsupported coverage rule type: {rule_type}")
            frame = location_data[["location_id", "bucket_start"]].copy()
            frame["role_id"] = role_id
            frame["required_headcount"] = required.astype(int)
            compiled.append(frame)

    columns = ["location_id", "bucket_start", "role_id", "required_headcount", "hourly_cost", "shortage_weight", "maximum_headcount"]
    if not compiled:
        return pd.DataFrame(columns=columns)
    result = pd.concat(compiled, ignore_index=True)
    result = (result.groupby(["location_id", "bucket_start", "role_id"], as_index=False)
              .agg(required_headcount=("required_headcount", "max")))
    result["hourly_cost"] = result["role_id"].map(lambda role_id: float(roles[role_id]["hourly_cost"]))
    result["shortage_weight"] = result["role_id"].map(lambda role_id: float(roles[role_id].get("shortage_weight", 1)))
    result["maximum_headcount"] = result["role_id"].map(
        lambda role_id: float(roles[role_id]["maximum_headcount"])
        if roles[role_id].get("maximum_headcount") is not None else float("inf")
    )
    return result.sort_values(["location_id", "bucket_start", "role_id"]).reset_index(drop=True)


def compile_fixed_coverage(forecast: pd.DataFrame, windows: list[dict], roles: dict[str, dict], *,
                           bucket_minutes: int | None = None) -> pd.DataFrame:
    """Expand fixed coverage windows into eligible-role constraints per forecast bucket."""
    columns = ["location_id", "bucket_start", "window_id", "minimum_headcount", "eligible_roles"]
    if not windows:
        return pd.DataFrame(columns=columns)
    data = forecast[["location_id", "bucket_start"]].copy()
    data["bucket_start"] = pd.to_datetime(data["bucket_start"], errors="coerce")
    if data.isna().any().any() or data.duplicated(["location_id", "bucket_start"]).any():
        raise ValueError("Forecast input contains invalid or duplicate location/time buckets.")
    compiled = []
    for index, window in enumerate(windows, start=1):
        name = str(window.get("name", "")).strip() or f"fixed_coverage_{index}"
        eligible = tuple(str(role).strip() for role in window.get("eligible_roles", []) if str(role).strip())
        unknown = sorted(set(eligible) - set(roles))
        if not eligible or unknown:
            detail = f"unknown roles: {', '.join(unknown)}" if unknown else "at least one eligible role"
            raise ValueError(f"Fixed coverage window '{name}' needs {detail}.")
        minimum = headcount(window.get("minimum_headcount", -1), f"Fixed coverage window '{name}'")
        try:
            start = pd.Timedelta(str(window["start"]) + ":00")
            end = pd.Timedelta(str(window["end"]) + ":00")
        except (KeyError, ValueError) as error:
            raise ValueError(f"Fixed coverage window '{name}' needs start and end times in HH:MM.") from error
        if not pd.Timedelta(0) <= start < end <= pd.Timedelta(days=1):
            raise ValueError(f"Fixed coverage window '{name}' must start before it ends on the same day.")
        if bucket_minutes is not None:
            bucket = pd.Timedelta(minutes=bucket_minutes)
            if bucket <= pd.Timedelta(0) or start % bucket != pd.Timedelta(0) or end % bucket != pd.Timedelta(0):
                raise ValueError(f"Fixed coverage window '{name}' must align to planning buckets.")
        weekdays = {headcount(day, "Weekday") for day in window.get("weekdays", range(7))}
        if not weekdays <= set(range(7)):
            raise ValueError(f"Fixed coverage window '{name}' needs weekdays from zero through six.")
        current = data["bucket_start"] - data["bucket_start"].dt.normalize()
        mask = data["bucket_start"].dt.day_of_week.isin(weekdays) & (current >= start) & (current < end)
        frame = data.loc[mask].copy()
        frame["window_id"] = name
        frame["minimum_headcount"] = minimum
        frame["eligible_roles"] = [eligible] * len(frame)
        compiled.append(frame)
    if not compiled:
        return pd.DataFrame(columns=columns)
    return pd.concat(compiled, ignore_index=True)[columns].sort_values(["location_id", "bucket_start", "window_id"]).reset_index(drop=True)

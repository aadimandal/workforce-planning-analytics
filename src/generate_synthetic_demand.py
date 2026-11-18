#!/usr/bin/env python3
"""Generate reproducible, non-identifying canonical demand for demonstrations."""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def generate_demand(start_date: str = "2026-01-05", weeks: int = 16, seed: int = 42) -> pd.DataFrame:
    """Return two locations of 30-minute open-hour demand with weekly seasonality."""
    if weeks < 3:
        raise ValueError("weeks must be at least 3.")
    rng = np.random.default_rng(seed)
    rows = []
    for date in pd.date_range(start_date, periods=weeks * 7, freq="D"):
        open_hour, close_hour = (14, 20) if date.dayofweek < 5 else (10, 16)
        for location_id, location_effect in (("site_a", 0.0), ("site_b", 2.0)):
            for bucket_start in pd.date_range(date + pd.Timedelta(hours=open_hour),
                                              date + pd.Timedelta(hours=close_hour - 0.5), freq="30min"):
                hour = bucket_start.hour + bucket_start.minute / 60
                peak = 7.0 * np.exp(-((hour - 17.0) ** 2) / 3.0)
                weekend_effect = 3.0 if date.dayofweek >= 5 else 0.0
                weekly_trend = ((date - pd.Timestamp(start_date)).days // 7) * 0.12
                units = max(0, round(4 + location_effect + peak + weekend_effect + weekly_trend + rng.normal(0, 1.2)))
                rows.append({"location_id": location_id, "bucket_start": bucket_start, "demand_units": units})
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Canonical demand CSV to create")
    parser.add_argument("--start-date", default="2026-01-05")
    parser.add_argument("--weeks", type=int, default=16)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    demand = generate_demand(args.start_date, args.weeks, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    demand.to_csv(args.out, index=False)
    print(f"Wrote {len(demand)} synthetic demand rows to {args.out.resolve()}")


if __name__ == "__main__":
    main()

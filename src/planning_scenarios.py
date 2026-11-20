"""Small, UI-independent summaries for planning-protection scenarios."""
from __future__ import annotations

import pandas as pd


def scenario_summary(label: str, forecast: pd.DataFrame, plan: dict) -> dict:
    """Return comparable cost, coverage, and demand measures for one plan."""
    shifts = plan["shifts"]
    coverage = plan["coverage"]
    paid_hours = 0.0 if shifts.empty else float((shifts["paid_hours"] * shifts["headcount"]).sum())
    shortage = 0.0 if coverage.empty else float(coverage["shortage_headcount"].sum())
    return {
        "Planning protection": label,
        "Forecast demand": round(float(forecast["prediction"].sum()), 1),
        "Paid labor hours": round(paid_hours, 1),
        "Estimated labor cost": round(float(plan["estimated_labor_cost"]), 2),
        "Uncovered worker-slots": round(shortage, 1),
        "Plan status": plan["status"],
        "Forecast source": str(forecast["confidence_source"].iloc[0]),
    }

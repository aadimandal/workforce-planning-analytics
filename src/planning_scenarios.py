"""Small, UI-independent summaries for planning-protection scenarios."""
from __future__ import annotations

import pandas as pd


def scenario_summary(label: str, forecast: pd.DataFrame, plan: dict) -> dict:
    """Return comparable cost, coverage, and demand measures for one plan."""
    shifts = plan["shifts"]
    coverage = plan["coverage"]
    paid_hours = 0.0 if shifts.empty else float((shifts["paid_hours"] * shifts["headcount"]).sum())
    shortage = plan.get("uncovered_worker_slots", float(coverage["shortage_headcount"].sum()))
    return {
        "Planning protection": label,
        "Forecast demand": float(forecast["prediction"].sum()),
        "Paid labor hours": paid_hours,
        "Estimated labor cost": float(plan["estimated_labor_cost"]),
        "Uncovered worker-slots": shortage,
        "Plan status": plan["status"],
        "Forecast source": str(forecast["confidence_source"].iloc[0]),
    }

"""Review-only workforce trade-offs on a single unchanged named-roster problem."""
from time import monotonic

from .named import MAX_BUDGET_CENTS, solve_named


ADDITIONAL_WAGE_PERCENTAGES = (2, 5, 10)
FRONTIER_SECONDS = 20


def summarize_point(result, kind, *, allowance_percent=None, cap=None, edit_limit=None):
    row = {"kind": kind, "solver_status": result["solver_status"], "allowance_percent": allowance_percent,
           "wage_cap_cent_minutes": cap, "maximum_assignment_edits": edit_limit}
    if result["solver_status"] != "optimal":
        row.update(code=result["code"], reason=result["reason"])
        minimum = result.get("budget", {}).get("minimum_wage_cent_minutes")
        if minimum is not None:
            row["minimum_wage_cent_minutes"] = minimum
    else:
        row.update(wage_cent_minutes=result["total_wage_cent_minutes"],
                   assignment_edits=result["repair"]["changed_assignments"],
                   preserved_assignments=result["repair"]["preserved_assignments"],
                   uncovered_worker_intervals=result["uncovered_worker_slots"])
    return row


def calculate_repair_frontier(requirements, roster, constraints, fixed=None, *, prior, budget_cents,
                              outstanding_wage_cent_minutes=0, maximum_assignment_edits=None):
    """Find exact, individually verified points without authorizing policy changes."""
    if roster.coverage_policy != "required":
        raise ValueError("Compare repair trade-offs only when the reviewed schedule requires full coverage.")
    if prior is None:
        raise ValueError("Repair trade-offs require a reviewed prior employee schedule.")
    deadline = monotonic() + FRONTIER_SECONDS
    hard_cap = budget_cents * 60 if budget_cents is not None else None

    def point(kind, *, cost_first=False, allowance=None, exact_cap=None, edit_limit=None):
        if monotonic() >= deadline:
            result = {"solver_status": "solver_limit", "code": "solver_limit",
                      "reason": "The comparison time limit expired before this point could be proved."}
        else:
            result = solve_named(requirements, roster, constraints, fixed, budget_cents=budget_cents,
                                 repair_reference=prior, outstanding_wage_cent_minutes=outstanding_wage_cent_minutes,
                                 cost_first=cost_first, maximum_assignment_edits=edit_limit,
                                 maximum_wage_cent_minutes=exact_cap, solve_deadline=deadline)
        return summarize_point(result, kind, allowance_percent=allowance,
                               cap=exact_cap if exact_cap is not None else hard_cap, edit_limit=edit_limit)

    baseline = point("minimum_wages", cost_first=True)
    rows = [baseline]
    if baseline["solver_status"] == "optimal":
        minimum_pay = baseline["wage_cent_minutes"]
        for allowance in ADDITIONAL_WAGE_PERCENTAGES:
            cap = min(hard_cap if hard_cap is not None else 60 * MAX_BUDGET_CENTS,
                      minimum_pay * (100 + allowance) // 100)
            rows.append(point("wage_allowance", allowance=allowance, exact_cap=cap))
        rows.append(point("minimum_disruption"))
        if maximum_assignment_edits is not None:
            rows.append(point("assignment_edit_limit", cost_first=True, edit_limit=maximum_assignment_edits))
    proved = [row for row in rows if row["solver_status"] == "optimal"]
    for row in proved:
        wages, edits = row["wage_cent_minutes"], row["assignment_edits"]
        row["dominated"] = any(
            other["wage_cent_minutes"] <= wages and other["assignment_edits"] <= edits
            and (other["wage_cent_minutes"], other["assignment_edits"]) != (wages, edits)
            for other in proved
        )
    return {"points": rows, "required_full_coverage": True, "hard_budget_cents": budget_cents,
            "protected_assignments": len(roster.protected_shifts),
            "outstanding_wage_cent_minutes": outstanding_wage_cent_minutes}

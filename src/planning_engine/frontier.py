"""Review-only workforce trade-offs on a single unchanged named-roster problem."""
from time import monotonic

from .named import MAX_BUDGET_CENTS, solve_named


ADDITIONAL_WAGE_PERCENTAGES = (2, 5, 10)
FRONTIER_SECONDS = 20


def summarize_point(result, kind, *, allowance_percent=None, cap=None, edit_limit=None, affected_limit=None,
                    retained_minimum=None, verification=None):
    row = {"kind": kind, "solver_status": result["solver_status"], "allowance_percent": allowance_percent,
           "wage_cap_cent_minutes": cap, "maximum_assignment_edits": edit_limit,
           "maximum_affected_employees": affected_limit, "minimum_retained_assignments": retained_minimum}
    if result["solver_status"] != "optimal":
        row.update(code=result["code"], reason=result["reason"])
        minimum = result.get("budget", {}).get("minimum_wage_cent_minutes")
        if minimum is not None:
            row["minimum_wage_cent_minutes"] = minimum
    else:
        repair = result["repair"]
        row.update(wage_cent_minutes=result["total_wage_cent_minutes"],
                   assignment_edits=repair["changed_assignments"], preserved_assignments=repair["preserved_assignments"],
                   added_assignments=repair["added_assignments"], removed_assignments=repair["removed_assignments"],
                   affected_employees=result["affected_employees"], uncovered_worker_intervals=result["uncovered_worker_slots"],
                   independently_reconciled=verification is not None)
        if verification is not None:
            row["changed_shift_minutes"] = verification["changed_shift_minutes"]
    return row


def calculate_repair_frontier(requirements, roster, constraints, fixed=None, *, prior, budget_cents,
                              outstanding_wage_cent_minutes=0, maximum_assignment_edits=None, include_stability=False,
                              maximum_affected_employees=None, minimum_retained_assignments=None, verify=None):
    """Find exact, individually verified points without authorizing policy changes."""
    if roster.coverage_policy != "required":
        raise ValueError("Compare repair trade-offs only when the reviewed schedule requires full coverage.")
    if prior is None:
        raise ValueError("Repair trade-offs require a reviewed prior employee schedule.")
    deadline = monotonic() + FRONTIER_SECONDS
    hard_cap = budget_cents * 60 if budget_cents is not None else None

    def point(kind, *, cost_first=False, worker_first=False, allowance=None, exact_cap=None, edit_limit=None,
              affected_limit=None, retained_minimum=None):
        limits = dict(maximum_assignment_edits=edit_limit, maximum_affected_employees=affected_limit,
                      minimum_retained_assignments=retained_minimum)
        if monotonic() >= deadline:
            result = {"solver_status": "solver_limit", "code": "solver_limit",
                      "reason": "The comparison time limit expired before this point could be proved."}
        else:
            result = solve_named(requirements, roster, constraints, fixed, budget_cents=budget_cents,
                                 repair_reference=prior, outstanding_wage_cent_minutes=outstanding_wage_cent_minutes,
                                 cost_first=cost_first, worker_first=worker_first, maximum_wage_cent_minutes=exact_cap,
                                 solve_deadline=deadline, **limits)
        proof = None
        if verify is not None and result["solver_status"] == "optimal":
            proof = verify(result, maximum_wage_cent_minutes=exact_cap, **limits)
        row = summarize_point(result, kind, allowance_percent=allowance,
                              cap=exact_cap if exact_cap is not None else hard_cap, edit_limit=edit_limit,
                              affected_limit=affected_limit, retained_minimum=retained_minimum, verification=proof)
        floor = row.get("minimum_wage_cent_minutes")
        if verify is not None and floor is not None:
            row["minimum_wage_witness_reconciled"] = False
            diagnostic_cap = (floor + 59) // 60
            if diagnostic_cap <= MAX_BUDGET_CENTS and monotonic() < deadline:
                witness = solve_named(requirements, roster, constraints, fixed, budget_cents=diagnostic_cap,
                                      repair_reference=prior, outstanding_wage_cent_minutes=outstanding_wage_cent_minutes,
                                      cost_first=True, maximum_wage_cent_minutes=floor, solve_deadline=deadline, **limits)
                if witness["solver_status"] == "optimal":
                    checked = verify(witness, verification_budget_cents=diagnostic_cap,
                                     maximum_wage_cent_minutes=floor, **limits)
                    row["minimum_wage_witness_reconciled"] = checked["total_wage_cent_minutes"] == floor
        return row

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
        if include_stability:
            rows.append(point("minimum_affected_employees", worker_first=True))
        if maximum_affected_employees is not None:
            rows.append(point("affected_employee_limit", cost_first=True, affected_limit=maximum_affected_employees))
        if minimum_retained_assignments is not None:
            rows.append(point("retained_assignment_minimum", cost_first=True, retained_minimum=minimum_retained_assignments))
        for row in rows:
            priced = row.get("wage_cent_minutes", row.get("minimum_wage_cent_minutes"))
            if priced is not None:
                row["additional_wage_cent_minutes"] = priced - minimum_pay
            if row["solver_status"] == "optimal":
                row.update(assignment_edits_avoided=baseline["assignment_edits"] - row["assignment_edits"],
                           affected_employees_avoided=baseline["affected_employees"] - row["affected_employees"],
                           retained_assignments_gained=row["preserved_assignments"] - baseline["preserved_assignments"])
    proved = [row for row in rows if row["solver_status"] == "optimal"]
    for row in proved:
        wages, edits = row["wage_cent_minutes"], row["assignment_edits"]
        row["dominated"] = any(
            other["wage_cent_minutes"] <= wages and other["assignment_edits"] <= edits
            and (other["wage_cent_minutes"], other["assignment_edits"]) != (wages, edits)
            for other in proved
        )
        people = row["affected_employees"]
        row["dominated_on_wages_edits_and_people"] = any(
            other["wage_cent_minutes"] <= wages and other["assignment_edits"] <= edits
            and other["affected_employees"] <= people
            and (other["wage_cent_minutes"], other["assignment_edits"], other["affected_employees"]) != (wages, edits, people)
            for other in proved
        )
    return {"points": rows, "required_full_coverage": True, "hard_budget_cents": budget_cents,
            "protected_assignments": len(roster.protected_shifts),
            "outstanding_wage_cent_minutes": outstanding_wage_cent_minutes}

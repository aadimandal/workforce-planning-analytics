"""Independent witnesses for limited, necessary named staffing capacity bounds."""
from datetime import timedelta

import pandas as pd
import pytest

from test_named_scheduling import OPEN, MONDAY, HALF, fixed, requirement, roster, worker
from planning_engine.named import solve_named
from staffing_optimizer import ShiftConstraints


RULES = ShiftConstraints(30, .5, .5, 30, 0, 0)


def coverage(*rows):
    return pd.DataFrame(rows)


def employee(identifier, sites=("north",), *, skills=(), windows=None, **constraints):
    roles = [(site, "service") for site in sites]
    if windows is None:
        windows = [(site, OPEN, OPEN + HALF) for site in sites]
    return worker(identifier, windows, roles, skills=skills, **constraints)


def finding(result, kind):
    assert result["solver_status"] == "infeasible"
    return next(row for row in result["capacity_evidence"]["findings"] if row["kind"] == kind)


def test_qualification_and_approved_availability_bound_separate_stages():
    grid = coverage(requirement("north", "service", OPEN, need=2))
    qualified = employee("A", skills=("register",))
    other = employee("B")
    proof = finding(solve_named(grid, roster(qualified, other, required_skills_by_role={"service": ["register"]}), RULES), "role")
    assert proof["qualified_workers"] == proof["workers_with_candidate_shift"] == proof["capacity_upper_bound"] == 1
    assert proof["shortfall_lower_bound"] == 1
    assert proof["constraint_groups"] == ["eligibility_or_qualifications"]
    later = employee("B", skills=("register",), windows=[("north", OPEN + HALF, OPEN + 2 * HALF)])
    proof = finding(solve_named(grid, roster(qualified, later, required_skills_by_role={"service": ["register"]}), RULES), "role")
    assert proof["qualified_workers"] == 2 and proof["workers_with_candidate_shift"] == 1
    assert proof["constraint_groups"] == ["availability_shift_limits_or_reviewed_rest"]
    present = employee("B", skills=("register",))
    repaired = solve_named(grid, roster(qualified, present, required_skills_by_role={"service": ["register"]}), RULES)
    assert repaired["solver_status"] == "optimal" and repaired["uncovered_worker_slots"] == 0


@pytest.mark.parametrize("type_of_limit", ["weekly", "daily"])
def test_remaining_paid_time_can_eliminate_an_individual_shift(type_of_limit):
    requirements = coverage(requirement("north", "service", OPEN))
    person = employee("A", weekly=60, usage=((MONDAY, 45),) if type_of_limit == "weekly" else ((MONDAY, 15),))
    if type_of_limit == "daily":
        person["maximum_daily_paid_minutes"] = 30
        person["outside_plan_daily_paid_minutes"] = [{"day": MONDAY, "outside_plan_paid_minutes": 15}]
    proof = finding(solve_named(requirements, roster(person), RULES), "role")
    assert proof["workers_with_candidate_shift"] == 1
    assert proof["individually_admissible_workers"] == 0
    assert proof["constraint_groups"] == ["remaining_paid_time_or_protected_commitments"]


def test_cross_location_overlap_has_a_simultaneous_worker_upper_bound():
    rows = coverage(requirement("north", "service", OPEN), requirement("south", "service", OPEN))
    person = employee("A", sites=("north", "south"))
    proof = finding(solve_named(rows, roster(person), RULES), "simultaneous_roles")
    assert (proof["required"], proof["capacity_upper_bound"], proof["shortfall_lower_bound"]) == (2, 1, 1)
    assert {item["location_id"] for item in proof["site_roles"]} == {"north", "south"}
    solved = solve_named(rows, roster(person, employee("B", sites=("south",))), RULES)
    assert solved["solver_status"] == "optimal" and solved["uncovered_worker_slots"] == 0


def test_matching_detects_a_conflicting_subset_when_total_staff_looks_sufficient():
    rows = coverage(*(requirement(site, "service", OPEN) for site in ("north", "south", "east")))
    policy = roster(employee("A", sites=("north", "south")), employee("B", sites=("east",)), employee("C", sites=("east",)))
    proof = finding(solve_named(rows, policy, RULES), "simultaneous_roles")
    assert (proof["required"], proof["capacity_upper_bound"], proof["shortfall_lower_bound"]) == (3, 2, 1)


def test_declared_paid_time_above_limit_reports_exact_minutes():
    grid = coverage(requirement("north", "service", OPEN))
    result = solve_named(grid, roster(employee("A", weekly=30, usage=((MONDAY, 45),))), RULES)
    assert result["solver_status"] == "infeasible"
    assert result["work_time_conflicts"] == [{"worker_id": "A", "period_type": "workweek", "date": str(MONDAY),
                                             "outside_paid_minutes": 45, "limit_paid_minutes": 30, "excess_minutes": 15}]


def test_fixed_floor_above_simultaneous_role_capacity():
    rows = coverage(requirement("north", "service", OPEN, need=0, cap=1))
    extra = coverage(fixed("north", OPEN, OPEN + timedelta(minutes=30), ("service",), 2))
    proof = finding(solve_named(rows, roster(employee("A"), employee("B")), RULES, extra), "fixed_coverage")
    assert proof["shortfall_lower_bound"] == 1
    assert "active_role_cap" in proof["constraint_groups"]


def test_joint_infeasibility_can_have_no_local_certificate():
    grid = coverage(requirement("north", "service", OPEN), requirement("north", "service", OPEN + HALF))
    person = employee("A", windows=[("north", OPEN, OPEN + 2 * HALF)], weekly=30)
    result = solve_named(grid, roster(person), RULES)
    assert result["solver_status"] == "infeasible"
    assert result["capacity_evidence"]["findings"] == []

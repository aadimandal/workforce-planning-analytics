from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from backend.decision_verification import DecisionMismatch, check_rest, verify_named_result, verify_wage_result
from examples.edelman_breakthrough_external_verification import (
    END, ROLE, SITE, START, named_fixture, requirements_fixture, run,
)
from planning_engine.named import ProtectedShift, RestEvidence, solve_named
from staffing_optimizer import ShiftConstraints, optimize


def test_independent_verifier_rejects_inconsistent_tables_and_keeps_valid_decisions():
    results = run()
    assert all(case["matches"] for case in results["results"]), results


def test_rest_evidence_does_not_reschedule_prior_outside_assignments():
    day = datetime(2026, 2, 5, 8)
    rule = RestEvidence.model_validate({
        "start": day - timedelta(days=1),
        "end": day + timedelta(days=2),
        "minimum_minutes": 120,
        "outside_plan_paid_intervals": [
            {"start": day, "end": day + timedelta(hours=1)},
            {"start": day + timedelta(hours=2), "end": day + timedelta(hours=3)},
        ],
    })
    # Last two approved outside shifts are separated by only one hour. A plan for
    # the following day is far enough away from both and does not change either.
    selected = [(day + timedelta(days=1), day + timedelta(days=1, hours=1))]
    check_rest(selected, rule, ZoneInfo("Etc/UTC"))


def test_rest_is_a_duration_even_across_daylight_saving_change():
    night = datetime(2026, 3, 7, 21)
    morning = datetime(2026, 3, 8, 6)
    rule = RestEvidence.model_validate({
        "start": night - timedelta(hours=8), "end": morning + timedelta(hours=9),
        "minimum_minutes": 480, "outside_plan_paid_intervals": [
            {"start": night - timedelta(hours=1), "end": night + timedelta(hours=1)},
        ],
    })
    # Eight wall-clock hours separate the shifts, with only seven hours elapsed.
    with pytest.raises(DecisionMismatch, match="outside-plan"):
        check_rest([(morning, morning + timedelta(hours=1))], rule, ZoneInfo("America/Indiana/Indianapolis"))


def test_independent_verifier_recounts_repair_assignment_identity():
    _, (requirements, fixed, constraints, roster, limit, obligations) = named_fixture()
    prior = (ProtectedShift.model_validate({
        "worker_id": "mock-worker", "location_id": SITE, "role_id": ROLE,
        "coverage_start": START, "coverage_end": END, "paid_start": START, "paid_end": END,
        "hourly_wage_cents": 2100,
    }),)
    plan = solve_named(requirements, roster, constraints, fixed,
                       budget_cents=limit, outstanding_wage_cent_minutes=6000, repair_reference=prior)
    assert plan["repair"]["changed_assignments"] == 0
    verify_named_result(plan, requirements, fixed, constraints, roster, limit, obligations, repair_reference=prior)
    plan["repair"]["changed_assignments"] = 2
    with pytest.raises(DecisionMismatch, match="reported changes"):
        verify_named_result(plan, requirements, fixed, constraints, roster, limit, obligations, repair_reference=prior)


def test_role_verifier_cannot_stitch_two_short_shifts_into_claimed_continuous_coverage():
    requirements = requirements_fixture(20)
    requirements = pd.concat([requirements, requirements.assign(bucket_start=END)], ignore_index=True)
    finish = END + timedelta(hours=1)
    fixed = pd.DataFrame([{"location_id": SITE, "bucket_start": START, "coverage_until": finish,
                          "window_id": "desk-continuity", "eligible_roles": [ROLE], "minimum_headcount": 1}])
    constraints = ShiftConstraints(60, 1, 2, 60)
    plan = optimize(requirements, constraints, fixed, budget_cents=4000)
    scope = {"start": "2026-02-02", "end": "2026-02-02", "location": SITE}
    policy = {"budget_cents": 4000, "locations": [SITE], "coverage_policy": "require_full_coverage"}
    verify_wage_result(plan, scope, policy, requirements, fixed, constraints)
    original = plan["shifts"].iloc[0]
    replacements = []
    for before, after in [(START, END), (END, finish)]:
        replacements.append({**original, "coverage_start": before, "coverage_end": after,
                             "shift_start": before, "shift_end": after, "paid_hours": 1, "active_hours": 1,
                             "estimated_labor_cost": 20})
    plan["shifts"] = pd.DataFrame(replacements)
    with pytest.raises(DecisionMismatch, match="independent assignment counts"):
        verify_wage_result(plan, scope, policy, requirements, fixed, constraints)

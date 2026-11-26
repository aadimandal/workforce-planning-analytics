"""Challenge decision verification with inconsistent synthetic result tables."""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd

from backend.decision_verification import DecisionMismatch, verify_named_result, verify_wage_result
from planning_engine.named import NamedRoster, solve_named
from staffing_optimizer import ShiftConstraints, optimize

ROOT = Path(__file__).resolve().parents[1]
VERIFIER = ROOT / "backend/decision_verification.py"
START = datetime(2026, 2, 2, 8)
END = START + timedelta(hours=1)
SITE, ROLE = "north", "desk"


def anonymous_fixture():
    requirements = requirements_fixture(20)
    fixed = pd.DataFrame()
    constraints = ShiftConstraints(60, 1, 1, 60)
    return optimize(requirements, constraints, fixed, budget_cents=2000), (requirements, fixed, constraints)


def requirements_fixture(hourly_cost):
    return pd.DataFrame([{
        "location_id": SITE, "role_id": ROLE, "bucket_start": START, "required_headcount": 1,
        "maximum_headcount": 1, "hourly_cost": hourly_cost, "shortage_weight": 1,
    }])


def named_fixture():
    requirements = requirements_fixture(0)
    roster = NamedRoster.model_validate({
        "timezone": "Etc/UTC", "workweek_start_weekday": 0, "coverage_policy": "required",
        "workers": [{
            "worker_id": "mock-worker", "hourly_wage_cents": 2000,
            "eligibility": [{"location_id": SITE, "role_id": ROLE}],
            "availability": [{"location_id": SITE, "start": START, "end": END}],
            "minimum_paid_shift_minutes": 60, "maximum_paid_shift_minutes": 60,
            "maximum_weekly_paid_minutes": 60,
            "outside_plan_paid_minutes": [{"week_start": date(2026, 2, 2), "outside_plan_paid_minutes": 0}],
        }],
    })
    fixed = pd.DataFrame(columns=["location_id", "bucket_start", "eligible_roles", "minimum_headcount"])
    constraints = ShiftConstraints(60, 1, 1, 60)
    proof = solve_named(requirements, roster, constraints, budget_cents=3000, outstanding_wage_cent_minutes=6000)
    assert proof["solver_status"] == "optimal"
    return proof, (requirements, fixed, constraints, roster, 3000, [{"cancellation_pay_cents": 100}])


def replace_paid_scope(plan):
    plan["shifts"].loc[:, "location_id"] = "south"
    plan["shifts"].loc[:, "shift_start"] += pd.Timedelta(days=1)
    plan["shifts"].loc[:, "shift_end"] += pd.Timedelta(days=1)


def fake_negative_commitments(plan):
    plan["budget"].update(total_wage_cent_minutes=60_000, committed_wage_cent_minutes=-60_000)


def assign_coverage(plan, column, value):
    plan["coverage"].loc[:, column] = value


def run_probe(fixture, invoke, identifier, mutate=None):
    output = deepcopy(fixture)
    if mutate:
        mutate(output)
    try:
        proof = invoke(output)
    except DecisionMismatch as error:
        state, detail = "rejected", str(error)
    except (KeyError, TypeError, AttributeError, ValueError, ArithmeticError) as error:
        state, detail = "other_error", f"{type(error).__name__}: {error}"
    else:
        state, detail = "verified", proof
    expected = "verified" if mutate is None else "rejected"
    return {"id": identifier, "expected": expected, "observed": state, "matches": expected == state, "detail": detail}


def run():
    anonymous, anonymous_context = anonymous_fixture()
    scope = {"start": "2026-02-02", "end": "2026-02-02"}
    policy = {"budget_cents": 2000, "locations": [SITE], "coverage_policy": "require_full_coverage"}

    def check_anonymous(result):
        return verify_wage_result(result, scope, policy, *anonymous_context)

    anonymous_probes = (
        ("anonymous_exact_control", None),
        ("anonymous_shift_wrong_site_and_day", replace_paid_scope),
        ("anonymous_empty_coverage", lambda p: p.update(coverage=p["coverage"].iloc[:0])),
        ("anonymous_forged_scheduled_count", lambda p: assign_coverage(p, "scheduled_headcount", 0)),
        ("anonymous_negative_committed_wages", fake_negative_commitments),
        ("anonymous_outside_scope_coverage", lambda p: assign_coverage(p, "location_id", "south")),
        ("anonymous_reported_shortage", lambda p: assign_coverage(p, "shortage_headcount", 1)),
    )
    rows = [run_probe(anonymous, check_anonymous, *probe) for probe in anonymous_probes]
    named, context = named_fixture()

    def check_named(result):
        return verify_named_result(result, *context)

    named_probes = (
        ("named_exact_control", None),
        ("named_forged_scheduled_count", lambda p: assign_coverage(p, "scheduled_headcount", 0)),
        ("named_false_committed_wage_field", lambda p: p["budget"].update(committed_wage_cent_minutes=6000)),
        ("named_false_weekly_paid_table", lambda p: p["weekly_paid_minutes"][0].update(scheduled=1)),
        ("named_wrong_role", lambda p: p["shifts"].__setitem__("role_id", "cook")),
    )
    rows.extend(run_probe(named, check_named, *probe) for probe in named_probes)
    return {"verifier_sha256": sha256(VERIFIER.read_bytes()).hexdigest(), "probe_count": len(rows),
            "unexpected_verified": [row["id"] for row in rows if not row["matches"] and row["observed"] == "verified"],
            "results": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    summary = run()
    with args.out.open("x") as stream:
        stream.write(json.dumps(summary, indent=2) + "\n")
    print({key: value for key, value in summary.items() if key != "results"})


if __name__ == "__main__":
    main()

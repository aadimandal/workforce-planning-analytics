"""Exhaustive wage/availability checks using independent attendance enumeration."""

from fractions import Fraction
from itertools import product
from random import Random

import pandas as pd
import pytest

from test_optimizer_oracle import Floor, OPEN, Role, Rules, input_frames, inspect_workers, role_rosters
from staffing_optimizer import ShiftConstraints, StaffingInfeasible, optimize, paid_wage_cent_minutes


def solve(instances, rules, **options):
    frames = [input_frames(site, roles, floors, rules) for site, roles, floors in instances]
    constraints = ShiftConstraints(rules.bucket, rules.minimum / 60, rules.maximum / 60, rules.increment,
                                   rules.before, rules.after)
    requirements = pd.concat([frame for frame, _ in frames], ignore_index=True)
    fixed = pd.concat([frame for _, frame in frames], ignore_index=True)
    return optimize(requirements, constraints, fixed, full_period_roles=frozenset(rules.full_roles), **options)


def all_outcomes(instances, rules):
    by_site = []
    for _, roles, floors in instances:
        local = set()
        for allocations in product(*(role_rosters(name, role, rules) for name, role in roles.items())):
            workers = [worker for allocation in allocations for worker in allocation]
            (weighted, wages), _, _, _, ordinary, _, fixed = inspect_workers(workers, roles, floors, rules)
            local.add((weighted, wages, not any(ordinary.values()) and not any(fixed)))
        by_site.append(local)
    for candidate in product(*by_site):
        yield (sum(row[0] for row in candidate), sum(row[1] for row in candidate),
               all(row[2] for row in candidate))


def inspect_plan(optimized, instances, rules):
    independent_wages = Fraction(0)
    independent_paid_hours = Fraction(0)
    independent_shortages = Fraction(0)
    for site, roles, floors in instances:
        def slot(stamp):
            index = (stamp - OPEN) / pd.Timedelta(minutes=rules.bucket)
            assert index.is_integer()
            return int(index)

        workers = []
        selectable = {worker for role, policy in roles.items() for total in role_rosters(role, policy, rules) for worker in total}
        for shift in optimized["shifts"].loc[lambda frame: frame.location_id.eq(site)].itertuples(index=False):
            attendance = shift.role_id, slot(shift.coverage_start), slot(shift.coverage_end)
            assert attendance in selectable
            assert shift.shift_start == shift.coverage_start - pd.Timedelta(minutes=rules.before)
            assert shift.shift_end == shift.coverage_end + pd.Timedelta(minutes=rules.after)
            assert shift.hourly_cost == roles[shift.role_id].wage
            workers.extend([attendance] * shift.headcount)
        (weighted, wages), _, paid, heads, ordinary, windows, fixed = inspect_workers(workers, roles, floors, rules)
        for row in optimized["coverage"].loc[lambda frame: frame.location_id.eq(site)].itertuples(index=False):
            index = slot(row.bucket_start)
            key = row.role_id, index
            assert row.scheduled_headcount == heads[key] <= roles[row.role_id].availability[index]
            assert row.shortage_headcount == ordinary[key]
        fixed_table = optimized["fixed_coverage"].loc[lambda frame: frame.location_id.eq(site)].set_index("window_id")
        for index in range(len(floors)):
            row = fixed_table.loc[f"floor-{index}"]
            assert (row.scheduled_headcount, row.shortage_headcount) == (windows[index], fixed[index])
        independent_wages += wages
        independent_paid_hours += paid
        independent_shortages += weighted
    assert optimized["estimated_labor_cost"] == pytest.approx(float(independent_wages))
    assert optimized["weighted_shortage"] == pytest.approx(float(independent_shortages))
    assert optimized["paid_hours"] == pytest.approx(float(independent_paid_hours))
    assert optimized["budget"]["labor_cost_cent_minutes"] == independent_wages * 6000
    return independent_shortages, independent_wages


@pytest.mark.parametrize("seed", range(24))
def test_seeded_oracle_covers_shared_wage_cap_and_explicit_shortage_policy(seed):
    rng = Random(1381 + seed)
    instances = []
    for site in ("west", "east")[:rng.randint(1, 2)]:
        names = ("associate", "lead")[:rng.randint(1, 2)]
        roles = {name: Role(rng.choice((0, 9.99, 17.39, 22)), tuple(rng.randrange(3) for _ in range(2)),
                            tuple(rng.randrange(3) for _ in range(2)), rng.choice((0, .25, 1, 2))) for name in names}
        floors = []
        if rng.getrandbits(1):
            floors.append(Floor(0, 1, names, rng.randrange(3)))
        if rng.getrandbits(1):
            floors.append(Floor(0, 2, names[-1:], rng.randrange(3), continuous=True))
        instances.append((site, roles, floors))
    before, after = rng.choice(((0, 0), (4, 6), (10, 5)))
    rules = Rules(maximum=rng.choice((60, 90)), before=before, after=after)
    cap = rng.choice((0, 852, 2500, 6000, 10000, 20000))
    outcomes = list(all_outcomes(instances, rules))
    soft = min((short, wages) for short, wages, _ in outcomes if wages * 100 <= cap)
    selected = solve(instances, rules, budget_cents=cap, require_full_coverage=False)
    assert inspect_plan(selected, instances, rules) == soft
    assert selected["budget"]["total_wage_cent_minutes"] <= cap * 60

    hard = min((wages for _, wages, covered in outcomes if covered), default=None)
    if hard is not None and hard * 100 <= cap:
        compliant = solve(instances, rules, budget_cents=cap)
        assert inspect_plan(compliant, instances, rules) == (0, hard)
        assert compliant["coverage_status"] == "covered"
        assert compliant["budget"]["require_full_coverage"] is True
    else:
        with pytest.raises(StaffingInfeasible) as failure:
            solve(instances, rules, budget_cents=cap)
        assert failure.value.details["solver_status"] == "infeasible"
        if hard is None:
            assert failure.value.details["code"] == "coverage_infeasible"
            assert failure.value.details["minimum_budget_cents"] is None
        else:
            exact_units = hard * 6000
            assert failure.value.details["code"] == "budget_infeasible"
            assert failure.value.details["minimum_wage_cent_minutes"] == exact_units
            assert failure.value.details["minimum_budget_cents"] == (int(exact_units) + 59) // 60


def test_cross_site_budget_is_shared_and_shortages_require_authorization():
    locations = [("north", {"associate": Role(18, (1, 1), (1, 1), 1)}, []),
                 ("south", {"lead": Role(20, (1, 1), (1, 1), 3)}, [])]
    rules = Rules(minimum=60, maximum=60)
    with pytest.raises(StaffingInfeasible) as failure:
        solve(locations, rules, budget_cents=3000)
    assert failure.value.details["minimum_budget_cents"] == 3800
    assert failure.value.details["additional_budget_cents"] == 800
    chosen = solve(locations, rules, budget_cents=3000, require_full_coverage=False)
    assert inspect_plan(chosen, locations, rules) == (2, 20)
    assert chosen["shifts"].location_id.tolist() == ["south"]


def test_preparation_and_cleanup_count_with_exact_subcent_boundary():
    sites = [("coffee", {"associate": Role(12.50, (1,), (1,))}, [])]
    rules = Rules(before=10, after=5)
    with pytest.raises(StaffingInfeasible) as failure:
        solve(sites, rules, budget_cents=937)
    assert failure.value.details["minimum_budget_cents"] == 938
    selected = solve(sites, rules, budget_cents=938)
    assert inspect_plan(selected, sites, rules) == (0, Fraction(75, 8))
    assert selected["active_hours"] == .5
    assert selected["paid_hours"] == .75
    assert paid_wage_cent_minutes(selected["shifts"]) == 56_250


def test_committed_wages_and_editable_time_use_the_same_exact_budget():
    sites = [("coffee", {"associate": Role(9.99, (1,), (1,))}, [])]
    selected = solve(sites, Rules(), budget_cents=500, committed_wage_cent_minutes=30)
    assert selected["budget"]["total_wage_cent_minutes"] == 30_000
    assert selected["budget"]["labor_cost_cent_minutes"] == 29_970
    with pytest.raises(StaffingInfeasible) as failure:
        solve(sites, Rules(), budget_cents=500, committed_wage_cent_minutes=31)
    assert failure.value.details["minimum_budget_cents"] == 501
    assert failure.value.details["minimum_wage_cent_minutes"] == 30_001


def test_zero_budget_can_schedule_free_shifts_and_zero_cost_roll_without_candidates():
    sites = [("coffee", {"free": Role(0, (1,), (1,)), "paid": Role(10, (1,), (1,))}, [])]
    selected = solve(sites, Rules(), budget_cents=0, require_full_coverage=False)
    assert inspect_plan(selected, sites, Rules()) == (1, 0)
    assert selected["shifts"].role_id.tolist() == ["free"]
    requirements, _ = input_frames(*sites[0], Rules())
    all_locked = optimize(requirements.head(0), budget_cents=100, committed_wage_cent_minutes=6000)
    assert all_locked["budget"]["total_wage_cent_minutes"] == 6000
    assert all_locked["shifts"].empty
    with pytest.raises(StaffingInfeasible) as failure:
        optimize(requirements.head(0), budget_cents=99, committed_wage_cent_minutes=6000,
                 require_full_coverage=False)
    assert failure.value.details["code"] == "budget_infeasible"
    assert failure.value.details["minimum_budget_cents"] == 100


def test_budget_workflow_compiles_the_existing_fixed_coverage_counterexample():
    from planning_engine.workflow import make_plan
    from test_optimizer_trust import counterexample, forecast

    with pytest.raises(StaffingInfeasible) as failure:
        make_plan(forecast(), counterexample(cap=1), include_workbook=False, budget_cents=1999)
    assert failure.value.details["minimum_budget_cents"] == 2000
    plan, workbook = make_plan(forecast(), counterexample(cap=1), include_workbook=True, budget_cents=2000)
    assert plan["estimated_labor_cost"] == 20
    assert plan["fixed_shortage_slots"] == 0
    assert plan["budget"]["total_wage_cent_minutes"] == 120_000
    assert workbook.startswith(b"PK")


@pytest.mark.parametrize("options", [{"budget_cents": False}, {"budget_cents": -1}, {"budget_cents": 10.0},
                                     {"committed_wage_cent_minutes": 100}, {"require_full_coverage": "false"}])
def test_invalid_budget_options_fail_before_calculation(options):
    with pytest.raises(ValueError):
        solve([("coffee", {"associate": Role(10, (1,), (1,))}, [])], Rules(), **options)


def test_non_cent_rates_fail_closed_only_on_exact_wage_path():
    sites = [("coffee", {"associate": Role(12.345, (1,), (1,))}, [])]
    assert solve(sites, Rules())["estimated_labor_cost"] == pytest.approx(6.1725)
    with pytest.raises(ValueError, match="wages stated in whole cents"):
        solve(sites, Rules(), budget_cents=1000)


def test_hard_coverage_cannot_drop_a_zero_weight_requirement():
    sites = [("coffee", {"associate": Role(10, (1,), (0,), 0)}, [])]
    with pytest.raises(StaffingInfeasible) as failure:
        solve(sites, Rules(), budget_cents=10_000)
    assert failure.value.details["code"] == "coverage_infeasible"
    assert failure.value.details["minimum_budget_cents"] is None


def test_an_interrupted_solver_proves_no_budget_feasibility_claim(monkeypatch):
    from scipy.optimize import OptimizeResult

    monkeypatch.setattr("staffing_optimizer.milp", lambda **_: OptimizeResult(
        success=False, status=1, message="Time limit reached",
    ))
    with pytest.raises(RuntimeError, match="Time limit reached"):
        solve([("coffee", {"associate": Role(10, (1,), (1,))}, [])], Rules(), budget_cents=1000)

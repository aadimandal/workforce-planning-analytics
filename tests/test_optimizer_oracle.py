"""Bounded, exhaustive staffing reference. Its only production import is the solver under test.

Each role's possible individual shifts are generated as binary attendance strings.
Enumerate multiset combinations of those workers, discard availability violations,
and evaluate demand and shared floors directly on the resulting list of workers.
All objective comparisons use exact fractions. Tied schedules are all accepted.
"""
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from pathlib import Path
from random import Random
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from staffing_optimizer import ShiftConstraints, optimize


@dataclass(frozen=True)
class Role:
    wage: float
    required: tuple
    availability: tuple  # Active anonymous workers available in each interval.
    weight: float = 1


@dataclass(frozen=True)
class Floor:
    first: int
    stop: int
    roles: tuple
    count: int
    continuous: bool = False


@dataclass(frozen=True)
class Rules:
    bucket: int = 30
    minimum: int = 30  # Paid minutes, including pre- and post-shift buffers.
    maximum: int = 60
    increment: int = 30
    before: int = 0
    after: int = 0
    full_roles: tuple = ()


OPEN = pd.Timestamp("2026-01-05 09:00")


def individual_shifts(role_name, role, rules):
    for pattern in product((0, 1), repeat=len(role.required)):
        indexes = [i for i, present in enumerate(pattern) if present]
        if not indexes or indexes != list(range(indexes[0], indexes[-1] + 1)):
            continue
        minutes = len(indexes) * rules.bucket + rules.before + rules.after
        if not rules.minimum <= minutes <= rules.maximum:
            continue
        if (OPEN.hour * 60 + indexes[0] * rules.bucket) % rules.increment:
            continue
        if role_name in rules.full_roles and len(indexes) != len(pattern):
            continue
        yield (role_name, indexes[0], indexes[-1] + 1)


def role_rosters(name, role, rules):
    possibilities = list(individual_shifts(name, role, rules))

    def visit(i, assigned, remaining):
        if i == len(possibilities):
            yield assigned
            return
        shift = possibilities[i]
        _, start, stop = shift
        for copies in range(1 + min(remaining[start:stop])):
            free = tuple(n - copies if start <= slot < stop else n for slot, n in enumerate(remaining))
            yield from visit(i + 1, assigned + [shift] * copies, free)

    return visit(0, [], role.availability)


def inspect_workers(workers, roles, floors, rules):
    hours = Fraction(0)
    paid = Fraction(0)
    cost = Fraction(0)
    for role, start, stop in workers:
        active = Fraction((stop - start) * rules.bucket, 60)
        length = active + Fraction(rules.before + rules.after, 60)
        hours += active
        paid += length
        cost += length * Fraction(str(roles[role].wage))
    active_heads, ordinary_gaps = {}, {}
    score = Fraction(0)
    for name, role in roles.items():
        for i, need in enumerate(role.required):
            heads = sum(r == name and first <= i < stop for r, first, stop in workers)
            active_heads[name, i] = heads
            ordinary_gaps[name, i] = max(0, need - heads)
            score += Fraction(str(role.weight)) * ordinary_gaps[name, i]
    fixed_heads = [sum(r in f.roles and start <= f.first and stop >= f.stop for r, start, stop in workers)
                   for f in floors]
    fixed_gaps = [max(0, f.count - heads) for f, heads in zip(floors, fixed_heads)]
    score += sum(fixed_gaps)
    return (score, cost), hours, paid, active_heads, ordinary_gaps, fixed_heads, fixed_gaps


def physical_gaps(roles, floors, ordinary_gaps, fixed_gaps):
    """Independent census of additional role mixes, including capacity-exceeding hypothetical hires."""
    totals = []
    names = tuple(roles)
    for i in range(len(next(iter(roles.values())).required)):
        local = [(floor, missing) for floor, missing in zip(floors, fixed_gaps)
                 if not floor.continuous and floor.first == i]
        bound = max([ordinary_gaps[r, i] for r in names] + [gap for _, gap in local])
        best = None
        for mix in product(range(bound + 1), repeat=len(names)):
            extra = dict(zip(names, mix))
            if any(extra[r] < ordinary_gaps[r, i] for r in names):
                continue
            if any(sum(extra[r] for r in floor.roles) < gap for floor, gap in local):
                continue
            if best is None or sum(mix) < best:
                best = sum(mix)
        totals.append(best)
    return totals


def input_frames(site, roles, floors, rules):
    requirements = []
    for role, settings in roles.items():
        for i, (need, capacity) in enumerate(zip(settings.required, settings.availability)):
            requirements.append(dict(location_id=site, role_id=role, bucket_start=OPEN + pd.Timedelta(minutes=rules.bucket * i),
                                     required_headcount=need, maximum_headcount=capacity,
                                     hourly_cost=settings.wage, shortage_weight=settings.weight))
    fixed = [dict(location_id=site, bucket_start=OPEN + pd.Timedelta(minutes=rules.bucket * floor.first),
                  coverage_until=OPEN + pd.Timedelta(minutes=rules.bucket * floor.stop),
                  window_id=f"floor-{index}", minimum_headcount=floor.count, eligible_roles=floor.roles,
                  constraint_type="continuity" if floor.continuous else "fixed_window") for index, floor in enumerate(floors)]
    return pd.DataFrame(requirements), pd.DataFrame(fixed)


def solve_instances(instances, rules):
    frames = [input_frames(site, roles, floors, rules) for site, roles, floors in instances]
    return optimize(pd.concat([req for req, _ in frames], ignore_index=True),
                    ShiftConstraints(rules.bucket, rules.minimum / 60, rules.maximum / 60, rules.increment,
                                     rules.before, rules.after), pd.concat([fixed for _, fixed in frames], ignore_index=True),
                    full_period_roles=frozenset(rules.full_roles))


def compare(plan, site, roles, floors, rules):
    optimal = None
    for choices in product(*(role_rosters(name, role, rules) for name, role in roles.items())):
        workers = [worker for group in choices for worker in group]
        value = inspect_workers(workers, roles, floors, rules)[0]
        if optimal is None or value < optimal:
            optimal = value

    def slot(stamp):
        difference = (stamp - OPEN) / pd.Timedelta(minutes=rules.bucket)
        assert difference.is_integer()
        return int(difference)

    workers = []
    selected = plan["shifts"].query("location_id == @site")
    for shift in selected.itertuples(index=False):
        item = shift.role_id, slot(shift.coverage_start), slot(shift.coverage_end)
        assert item in set(individual_shifts(shift.role_id, roles[shift.role_id], rules))
        assert shift.shift_start == shift.coverage_start - pd.Timedelta(minutes=rules.before)
        assert shift.shift_end == shift.coverage_end + pd.Timedelta(minutes=rules.after)
        active = (item[2] - item[1]) * rules.bucket / 60
        assert shift.active_hours == pytest.approx(active)
        assert shift.paid_hours == pytest.approx(active + (rules.before + rules.after) / 60)
        assert shift.hourly_cost == roles[shift.role_id].wage
        assert shift.estimated_labor_cost == pytest.approx(shift.paid_hours * shift.hourly_cost * shift.headcount)
        assert int(shift.headcount) == shift.headcount > 0
        workers.extend([item] * shift.headcount)
    value, active, paid, heads, ordinary, window_heads, gaps = inspect_workers(workers, roles, floors, rules)
    assert value == optimal
    coverage = plan["coverage"].query("location_id == @site")
    assert len(coverage) == len(heads)
    for row in coverage.itertuples(index=False):
        key = row.role_id, slot(row.bucket_start)
        assert row.scheduled_headcount == heads[key] <= roles[row.role_id].availability[key[1]]
        assert row.shortage_headcount == ordinary[key]
    fixed = plan["fixed_coverage"].query("location_id == @site").set_index("window_id")
    for i in range(len(floors)):
        row = fixed.loc[f"floor-{i}"]
        assert (row.scheduled_headcount, row.shortage_headcount) == (window_heads[i], gaps[i])
    observed = plan["shortages"].query("location_id == @site").sort_values("bucket_start")
    physical = physical_gaps(roles, floors, ordinary, gaps)
    assert list(observed.uncovered_worker_slots) == physical
    if plan["coverage"].location_id.nunique() == 1:
        assert plan["paid_hours"] == pytest.approx(float(paid))
        assert plan["active_hours"] == pytest.approx(float(active))
        assert plan["estimated_labor_cost"] == pytest.approx(float(value[1]))
        assert plan["weighted_shortage"] == pytest.approx(float(value[0]))
        assert plan["ordinary_shortage_slots"] == sum(ordinary.values())
        assert plan["fixed_shortage_slots"] == sum(g for f, g in zip(floors, gaps) if not f.continuous)
        assert plan["continuity_shortage"] == sum(g for f, g in zip(floors, gaps) if f.continuous)
        assert plan["uncovered_worker_slots"] == sum(physical)
        assert (plan["coverage_status"] == "covered") == (sum(ordinary.values()) + sum(gaps) == 0)
    return value


@pytest.mark.parametrize("seed", range(48))
def test_seeded_exact_oracle(seed):
    rng = Random(seed)
    periods = rng.choice((2, 3))
    names = ("prep", "lead")[:rng.choice((1, 2))]
    roles = {n: Role(rng.choice((7.5, 10, 19, 30)), tuple(rng.randrange(3) for _ in range(periods)),
                     tuple(rng.randrange(3) for _ in range(periods)), rng.choice((0.5, 1, 2))) for n in names}
    floors = []
    for i in range(periods):
        for _ in range(rng.randrange(3)):
            floors.append(Floor(i, i + 1, tuple(rng.sample(names, rng.randint(1, len(names)))), rng.randrange(3)))
    if rng.choice([False, True]):
        floors.append(Floor(0, periods, names, 1, True))
    before, after = rng.choice(((0, 0), (10, 5)))
    rules = Rules(minimum=rng.choice((30, 60)), maximum=rng.choice((60, 90)), increment=rng.choice((30, 60)),
                  before=before, after=after, full_roles=(names[0],) if rng.randrange(4) == 0 else ())
    result = solve_instances([("store", roles, floors)], rules)
    compare(result, "store", roles, floors, rules)


def test_oracle_known_wage_counterexample_through_compilation():
    from test_optimizer_trust import counterexample, forecast
    from planning_engine.workflow import make_plan

    cfg = counterexample(cap=1)
    roles = {"Senior": Role(30, (0, 0), (1, 1)), "Associate": Role(10, (0, 0), (1, 1))}
    floors = [Floor(i, i + 1, tuple(roles), 1) for i in (0, 1)]
    plan, _ = make_plan(forecast(), cfg, include_workbook=False)
    plan["fixed_coverage"]["window_id"] = [f"floor-{i}" for i in (0, 1)]
    assert compare(plan, "Site", roles, floors, Rules(60, 60, 60, 60)) == (0, 20)


def test_locations_cannot_borrow_available_workers_or_wage_rates():
    locations = [("north", {"a": Role(13, (1, 2), (0, 2))}, []),
                 ("south", {"a": Role(22, (0, 1), (2, 2)), "b": Role(9, (0, 0), (1, 1))},
                  [Floor(0, 1, ("a", "b"), 1)])]
    rules = Rules()
    result = solve_instances(locations, rules)
    values = [compare(result, site, roles, floors, rules) for site, roles, floors in locations]
    assert result["weighted_shortage"] == sum(value[0] for value in values)
    assert result["estimated_labor_cost"] == sum(value[1] for value in values)


def test_named_availability_limit_of_anonymous_capacity():
    # Two people share the role but are available on opposite sides of a handoff.
    # With a one-hour shift minimum neither can actually staff a legal shift.
    rules = Rules(minimum=60, maximum=60)
    roles = {"support": Role(10, (1, 1), (1, 1))}
    result = solve_instances([("store", roles, [])], rules)
    assert compare(result, "store", roles, [], rules) == (0, 10)
    availability = {"first": {0}, "second": {1}}
    assignments = []
    for available in availability.values():
        shifts = [shift for shift in individual_shifts("support", roles["support"], rules)
                  if set(range(shift[1], shift[2])) <= available]
        assignments.append([None, *shifts])
    named_value = min(inspect_workers([s for s in choices if s], roles, [], rules)[0]
                      for choices in product(*assignments))
    assert named_value == (2, 0)

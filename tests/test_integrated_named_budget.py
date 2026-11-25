"""Independent enumeration of integrated named, cap and exact-commitment cases."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from itertools import product
from pathlib import Path
from random import Random
import sys
import time

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from planning_engine import named
from planning_engine.named import NamedRoster, solve_named
from staffing_optimizer import ShiftConstraints


TICK = timedelta(minutes=1)
HALF = timedelta(minutes=30)
FIRST = datetime(2026, 1, 4, 23, 30)
MIDNIGHT = FIRST + HALF
WEEKS = [FIRST.date() - timedelta(days=6), MIDNIGHT.date()]
SITES = ("east", "west")


@dataclass(frozen=True)
class Attendance:
    employee: str
    site: str
    active_start: datetime
    paid_start: datetime
    paid_end: datetime
    rate: int

    @property
    def paid_timestamps(self):
        return {self.paid_start + i * TICK for i in range((self.paid_end - self.paid_start) // TICK)}

    @property
    def wages(self):
        return len(self.paid_timestamps) * self.rate

    def commitment(self):
        return {"worker_id": self.employee, "location_id": self.site, "role_id": "service",
                "coverage_start": self.active_start, "coverage_end": self.active_start + HALF,
                "paid_start": self.paid_start, "paid_end": self.paid_end, "hourly_wage_cents": self.rate}


def cell(site, start, need=1, cap=2, weight=1):
    return {"location_id": site, "role_id": "service", "bucket_start": start,
            "required_headcount": need, "maximum_headcount": cap, "shortage_weight": weight,
            "hourly_cost": 25}


def employee(identity, sites=SITES, *, spans=None, rate=1901, used=(0, 0), weekly=100, daily=None):
    if spans is None:
        spans = [{"location_id": site, "start": FIRST - 20 * TICK, "end": MIDNIGHT + 60 * TICK}
                 for site in sites]
    person = {"worker_id": identity, "eligibility": [{"location_id": site, "role_id": "service"} for site in sites],
            "skills": ["register"], "availability": spans, "hourly_wage_cents": rate,
            "minimum_paid_shift_minutes": 30, "maximum_paid_shift_minutes": 120,
            "maximum_weekly_paid_minutes": weekly, "outside_plan_paid_minutes": [
                {"week_start": week, "outside_plan_paid_minutes": minutes} for week, minutes in zip(WEEKS, used)]}
    if daily is not None:
        person.update(maximum_daily_paid_minutes=daily, outside_plan_daily_paid_minutes=[
            {"day": stamp.date(), "outside_plan_paid_minutes": minutes}
            for stamp, minutes in zip((FIRST, MIDNIGHT), used)])
    return person


def config(people, *, commitments=(), strict=True):
    return NamedRoster.model_validate({"timezone": "Etc/UTC", "workweek_start_weekday": 0,
                                       "workers": people, "protected_shifts": commitments,
                                       "required_skills_by_role": {"service": ["register"]},
                                       "coverage_policy": "required" if strict else "minimize_shortages"})


def totals(assignments, demand, people, strict):
    for worker in people:
        own = [part for part in assignments if part.employee == worker["worker_id"]]
        minutes = [stamp for part in own for stamp in part.paid_timestamps]
        if len(minutes) != len(set(minutes)):
            return None
        for i, carry in enumerate(worker["outside_plan_paid_minutes"]):
            booked = sum((stamp < MIDNIGHT) == (i == 0) for stamp in minutes)
            if booked + carry["outside_plan_paid_minutes"] > worker["maximum_weekly_paid_minutes"]:
                return None
        for carry in worker.get("outside_plan_daily_paid_minutes", ()):
            actual = sum(stamp.date() == carry["day"] for stamp in minutes)
            if actual + carry["outside_plan_paid_minutes"] > worker["maximum_daily_paid_minutes"]:
                return None
    shortages = []
    for row in demand:
        heads = sum((x.site, x.active_start) == (row["location_id"], row["bucket_start"]) for x in assignments)
        gap = max(row["required_headcount"] - heads, 0)
        if heads > row["maximum_headcount"] or strict and gap:
            return None
        shortages.append(gap)
    weighted = sum(Fraction(str(row["shortage_weight"])) * gap for row, gap in zip(demand, shortages))
    return weighted, sum(item.wages for item in assignments), sum(shortages)


def finite_schedules(demand, people, locked, before, after, strict):
    choices = []
    for person in people:
        for site in {pair["location_id"] for pair in person["eligibility"]}:
            for stamp in (FIRST, MIDNIGHT):
                start, end = stamp - before * TICK, stamp + HALF + after * TICK
                if not any(span["location_id"] == site and span["start"] <= start <= end <= span["end"]
                           for span in person["availability"]):
                    continue
                match = next((x for x in locked if (x.employee, x.site, x.active_start)
                              == (person["worker_id"], site, stamp)), None)
                choices.append(match or Attendance(person["worker_id"], site, stamp, start, end,
                                                    person["hourly_wage_cents"]))
    for mask in product((False, True), repeat=len(choices)):
        trial = {item for keep, item in zip(mask, choices) if keep}
        if not set(locked) <= trial:
            continue
        value = totals(trial, demand, people, strict)
        if value is not None:
            yield value, frozenset(trial)


def case(seed):
    rng = Random(3371 + seed)
    before, after = rng.choice((0, 5)), rng.choice((0, 5, 10))
    rules = ShiftConstraints(30, .5, 1, 30, before, after)
    if seed >= 32:
        # A second family assures availability meets strict coverage before introducing the cap.
        demand = [cell(site, stamp, need=int((site, stamp) in {("east", FIRST), ("west", MIDNIGHT)}),
                       cap=1, weight=rng.choice((.25, 1, 3))) for site in SITES for stamp in (FIRST, MIDNIGHT)]
        people = [employee("A", ("east",), rate=rng.randrange(1100, 1600)),
                  employee("B", ("west",), rate=rng.randrange(1700, 2400))]
        if seed >= 44:
            people = [employee(person["worker_id"], (site,), rate=person["hourly_wage_cents"],
                               used=(rng.choice((0, 9, 19)), rng.choice((0, 17, 21))), daily=rng.choice((28, 37, 54)))
                      for person, site in zip(people, SITES)]
        locked = []
        if seed % 2 == 0:
            locked.append(Attendance("A", "east", FIRST, FIRST - before * TICK, MIDNIGHT + after * TICK,
                                     rng.randrange(1200, 1800)))
        rates = (locked[0].rate if locked else people[0]["hourly_wage_cents"]) + people[1]["hourly_wage_cents"]
        total = (30 + before + after) * rates
        cap = (total + 59) // 60 - (seed % 3 - 1)
        return demand, people, locked, rules, before, after, cap
    demand = [cell(site, stamp, rng.randrange(3), rng.choice((1, 2)), rng.choice((.25, 1, 3)))
              for site in SITES for stamp in (FIRST, MIDNIGHT)]
    people = [employee("A", used=(rng.choice((0, 30)), rng.choice((0, 15))),
                       rate=rng.choice((1055, 1901, 2053)), weekly=rng.choice((40, 65, 100))),
              employee("B", sites=(rng.choice(SITES),), rate=rng.choice((0, 1899, 2053)),
                       used=(rng.choice((0, 30)), rng.choice((0, 15))), weekly=rng.choice((40, 65, 100)))]
    if seed % 3 == 0:
        people[1]["availability"][0]["start"] = MIDNIGHT - before * TICK
    locked = []
    if seed % 2 == 0:
        site, stamp = rng.choice(SITES), rng.choice((FIRST, MIDNIGHT))
        locked.append(Attendance("A", site, stamp, stamp - before * TICK, stamp + HALF + after * TICK,
                                 rng.choice((1875, 2001, 3605))))
    return demand, people, locked, rules, before, after, rng.choice((0, 350, 950, 1200, 1950, 4400))


def compare(seed, strict):
    demand, people, locked, rules, before, after, cap = case(seed)
    reference = list(finite_schedules(demand, people, locked, before, after, strict))
    feasible = [(value, selected) for value, selected in reference if value[1] <= 60 * cap]
    roster = config(people, commitments=[x.commitment() for x in locked], strict=strict)
    started = time.monotonic()
    result = solve_named(pd.DataFrame(demand), roster, rules, budget_cents=cap)
    elapsed = time.monotonic() - started
    if not feasible:
        assert result["solver_status"] == "infeasible"
        assert "shifts" not in result
        if reference:
            minimum = min(value[1] for value, _ in reference)
            assert result["budget"]["minimum_wage_cent_minutes"] == minimum
            assert result["budget"]["minimum_budget_cents"] == (minimum + 59) // 60
            assert result["budget"]["additional_budget_cents"] == (minimum + 59) // 60 - cap
        else:
            assert "minimum_budget_cents" not in result.get("budget", {})
        return {"seed": seed, "strict": strict, "budget_cents": cap, "status": "infeasible",
                "code": result["code"], "uncapped_feasible": bool(reference), "solve_seconds": elapsed}
    objective = min(value[:2] for value, _ in feasible)
    assert result["solver_status"] == "optimal"
    assert (result["weighted_shortage"], result["labor_cost_sixtieth_cents"]) == (float(objective[0]), objective[1])
    assert result["budget"]["total_wage_cent_minutes"] == objective[1]
    assert result["budget"]["committed_wage_cent_minutes"] == sum(x.wages for x in locked)
    selected = frozenset(Attendance(x.worker_id, x.location_id, x.coverage_start, x.shift_start, x.shift_end,
                                    x.hourly_wage_cents) for x in result["shifts"].itertuples(index=False))
    assert selected in {options for value, options in feasible if value[:2] == objective}
    assert locked == [part for part in locked if part in selected]
    assert result["paid_hours"] == pytest.approx(sum(len(x.paid_timestamps) for x in selected) / 60)
    for bucket in result["coverage"].itertuples(index=False):
        heads = sum(x.site == bucket.location_id and x.active_start == bucket.bucket_start for x in selected)
        assert (bucket.scheduled_headcount, bucket.shortage_headcount) == (
            heads, max(0, bucket.required_headcount - heads))
    return {"seed": seed, "strict": strict, "budget_cents": cap, "status": "optimal",
            "weighted_shortage": float(objective[0]), "wage_cent_minutes": objective[1], "solve_seconds": elapsed}


@pytest.mark.parametrize("seed", range(56))
@pytest.mark.parametrize("strict", [True, False])
def test_integrated_budget_matches_independent_attendance_oracle(seed, strict):
    compare(seed, strict)


def test_exact_fractional_cent_at_hard_cap_with_original_rate():
    rules = ShiftConstraints(30, .5, .5, 30)
    demand = pd.DataFrame([cell("east", FIRST)])
    original = Attendance("A", "east", FIRST, FIRST, MIDNIGHT, 1875)
    roster = config([employee("A", rate=1000)], commitments=[original.commitment()])
    blocked = solve_named(demand, roster, rules, budget_cents=937)
    assert blocked["solver_status"] == "infeasible"
    assert blocked["code"] == "protected_wages_exceed_cap"
    assert blocked["budget"] == {"limit_cents": 937, "committed_wage_cent_minutes": 56250,
                                 "minimum_wage_cent_minutes": 56250, "minimum_budget_cents": 938,
                                 "additional_budget_cents": 1}
    allowed = solve_named(demand, roster, rules, budget_cents=938)
    assert allowed["labor_cost_sixtieth_cents"] == 56250
    assert allowed["estimated_labor_cost"] == 9.375
    assert allowed["shifts"].iloc[0]["hourly_wage_cents"] == original.rate


def test_two_locations_exceed_shared_cap_by_one_sixtieth_of_a_cent():
    demand = pd.DataFrame([cell("east", FIRST), cell("west", FIRST)])
    people = [employee("A", ("east",), rate=1900), employee("B", ("west",), rate=1911)]
    rules = ShiftConstraints(30, .5, 1, 30, 1, 0)
    failed = solve_named(demand, config(people), rules, budget_cents=1969)
    assert failed["solver_status"] == "infeasible"
    assert failed["budget"]["minimum_wage_cent_minutes"] == 118141
    assert failed["budget"]["minimum_budget_cents"] == 1970
    strict = solve_named(demand, config(people), rules, budget_cents=1970)
    assert strict["labor_cost_sixtieth_cents"] == 118141
    soft = solve_named(demand, config(people, strict=False), rules, budget_cents=1969)
    assert soft["labor_cost_sixtieth_cents"] == 58900
    assert soft["weighted_shortage"] == 1


def test_active_and_paid_midnight_commitment_crosses_week_and_keeps_larger_original_buffers():
    rules = ShiftConstraints(30, .5, 1.5, 30, 5, 5)
    demand = pd.DataFrame([cell("east", FIRST), cell("east", MIDNIGHT)])
    original = Attendance("A", "east", FIRST, FIRST - 10 * TICK, MIDNIGHT + 40 * TICK, 1905)
    commitment = original.commitment() | {"coverage_end": MIDNIGHT + HALF}
    roster = config([employee("A", rate=2100)], commitments=[commitment])
    result = solve_named(demand, roster, rules, budget_cents=2540)
    assert result["solver_status"] == "optimal"
    assert result["labor_cost_sixtieth_cents"] == 152400
    shift = result["shifts"].iloc[0]
    assert (shift.shift_start, shift.shift_end, shift.coverage_end, shift.protected) == (
        original.paid_start, original.paid_end, MIDNIGHT + HALF, True)
    assert [row["scheduled"] for row in result["weekly_paid_minutes"]] == [40, 40]


def test_daily_paid_limits_include_earlier_paid_time_and_protect_exact_endpoints():
    rules = ShiftConstraints(30, .5, 1, 30, 0, 10)
    demand = pd.DataFrame([cell("east", FIRST), cell("east", MIDNIGHT)])
    original = Attendance("A", "east", FIRST, FIRST, MIDNIGHT + 10 * TICK, 1900)
    person = employee("A", ("east",), rate=1950, used=(0, 20), daily=30)
    strict = solve_named(demand, config([person], commitments=[original.commitment()]), rules, budget_cents=3000)
    assert strict["solver_status"] == "infeasible"
    assert "minimum_budget_cents" not in strict["budget"]
    plan = solve_named(demand, config([person], commitments=[original.commitment()], strict=False), rules,
                       budget_cents=3000)
    assert plan["solver_status"] == "optimal"
    assert plan["daily_paid_minutes"] == [
        {"worker_id": "A", "day": FIRST.date().isoformat(), "outside_plan": 0, "scheduled": 30, "total": 30, "maximum": 30},
        {"worker_id": "A", "day": MIDNIGHT.date().isoformat(), "outside_plan": 20, "scheduled": 10, "total": 30, "maximum": 30},
    ]
    assert plan["weighted_shortage"] == 1
    person["maximum_daily_paid_minutes"] = 29
    rejected = solve_named(demand, config([person], commitments=[original.commitment()], strict=False), rules)
    assert rejected["code"] == "protected_commitment_conflict"
    assert rejected["conflicts"][0]["code"] == "protected_daily_limit_exceeded"


def test_daily_limits_require_explicit_outside_paid_time_and_consistency_with_weekly():
    demand = pd.DataFrame([cell("east", FIRST), cell("east", MIDNIGHT)])
    rules = ShiftConstraints(30, .5, 1, 30, 0, 5)
    person = employee("A", ("east",), daily=40)
    person["outside_plan_daily_paid_minutes"].pop()
    with pytest.raises(ValueError, match="every affected day"):
        solve_named(demand, config([person]), rules)
    person["outside_plan_daily_paid_minutes"].append({"day": MIDNIGHT.date(), "outside_plan_paid_minutes": 1})
    with pytest.raises(ValueError, match="weekly outside-plan total"):
        solve_named(demand, config([person]), rules)


def test_optional_daily_limit_enforced_in_existing_expert_preview_route():
    from fastapi.testclient import TestClient

    from backend.main import app
    from test_approved_planning_execution import approve, checked, prepared, wait_for_job

    with TestClient(app) as client:
        workspace, context, _ = prepared(client)
        approval = approve(client, workspace, context)
        job = checked(client.post("/api/jobs", json={"workspace_id": workspace, "planning_input_id": approval["id"]}))
        assert wait_for_job(client, job["id"])["status"] == "completed"
        source = checked(client.get(f"/api/jobs/{job['id']}/results"))
        person = {
            "worker_id": "example", "eligibility": [{"location_id": "north", "role_id": "trainer"}],
            "availability": [{"location_id": "north", "start": "2026-03-09T08:00", "end": "2026-03-09T10:00"}],
            "hourly_wage_cents": 2000, "minimum_paid_shift_minutes": 120, "maximum_paid_shift_minutes": 120,
            "maximum_weekly_paid_minutes": 360, "maximum_daily_paid_minutes": 179,
            "outside_plan_paid_minutes": [{"week_start": "2026-03-09", "outside_plan_paid_minutes": 60}],
            "outside_plan_daily_paid_minutes": [{"day": "2026-03-09", "outside_plan_paid_minutes": 60}],
        }
        endpoint = f"/api/workspaces/{workspace}/named-schedules/preview"
        payload = {"experimental": True, "run_id": source["run_id"],
                   "roster": {"timezone": context["timezone"], "workweek_start_weekday": 0,
                              "coverage_policy": "minimize_shortages", "workers": [person]}}
        constrained = checked(client.post(endpoint, json=payload))
        assert constrained["paid_hours"] == 0
        person["maximum_daily_paid_minutes"] = 180
        permitted = checked(client.post(endpoint, json=payload))
        assert permitted["paid_hours"] == 2
        assert permitted["daily_paid_minutes"][0]["total"] == 180


@pytest.mark.parametrize("reason", ["worker_missing", "ineligible_worker", "unavailable_worker", "operating_grid_changed",
                                    "paid_time_rule_changed", "overlapping_commitments", "protected_role_cap_exceeded",
                                    "protected_weekly_limit_exceeded"])
def test_material_changes_block_exact_commitments(reason):
    people = [employee("A")]
    held = [Attendance("A", "east", FIRST, FIRST, MIDNIGHT, 2000).commitment()]
    data = [cell("east", FIRST), cell("west", FIRST), cell("east", MIDNIGHT)]
    rules = ShiftConstraints(30, .5, .5, 30)
    if reason == "worker_missing":
        people = [employee("B")]
    elif reason == "ineligible_worker":
        people = [employee("A", ("west",))]
    elif reason == "unavailable_worker":
        people = [employee("A", spans=[])]
    elif reason == "operating_grid_changed":
        data = data[1:]
    elif reason == "paid_time_rule_changed":
        rules = ShiftConstraints(30, .5, 1, 30, 5, 0)
    elif reason == "overlapping_commitments":
        held.append(held[0] | {"location_id": "west"})
    elif reason == "protected_role_cap_exceeded":
        data[0]["maximum_headcount"] = 0
    elif reason == "protected_weekly_limit_exceeded":
        people = [employee("A", used=(80, 0))]
    result = solve_named(pd.DataFrame(data), config(people, commitments=held, strict=False), rules, budget_cents=100_000)
    assert result["solver_status"] == "infeasible"
    assert result["code"] == "protected_commitment_conflict"
    assert {conflict["code"] for conflict in result["conflicts"]} == {reason}
    assert result["conflicts"][0]["worker_id"] == "A"
    assert result["conflicts"][0]["paid_start"] == FIRST.isoformat()
    assert "shifts" not in result


def test_timeout_can_report_infeasible_cap_only_after_proof_and_never_a_minimum(monkeypatch):
    original = named.milp
    model = (pd.DataFrame([cell("east", FIRST)]), config([employee("A")]), ShiftConstraints(30, .5, .5, 30))
    solved = []

    def interrupt_probe(*args, **kwargs):
        if solved:
            return type("TimedOut", (), {"success": False, "status": 1})()
        result = original(*args, **kwargs)
        solved.append(result.status)
        return result

    monkeypatch.setattr(named, "milp", interrupt_probe)
    stopped = solve_named(*model, budget_cents=0)
    assert solved == [2]
    assert stopped["solver_status"] == "infeasible"
    assert stopped["code"] == "budget_infeasible"
    assert "minimum_budget_cents" not in stopped["budget"]
    assert "shifts" not in stopped
    assert solve_named(*model, budget_cents=1200)["solver_status"] == "solver_limit"


@pytest.mark.parametrize("invalid", [-1, True, 5.0, "5", 10**18])
def test_invalid_cap_is_rejected(invalid):
    with pytest.raises(ValueError, match="whole-cent wage budget"):
        solve_named(pd.DataFrame([cell("east", FIRST)]), config([employee("A")]),
                    ShiftConstraints(30, .5, .5, 30), budget_cents=invalid)

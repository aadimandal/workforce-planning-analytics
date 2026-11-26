"""Replay prior-matched payroll, shortage risk and earlier information under fixed commitments."""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict, replace
from fractions import Fraction
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from random import Random
from statistics import mean
import sys
from time import perf_counter

from examples.edelman_breakthrough_repair import PROTOCOL, bootstrap, distribution
from examples.edelman_grand_robust import (
    Design, Event, Worker, active_cost, audited_policy, early_options, enumerate_policy,
    enumerate_recourse, first_variables, greedy_recourse, product_recourse, shortfall,
)

DEVELOPMENT = (892745, 3)
HELD = (774123, 24)
DRAWS = 8
WEIGHTS = (5, 1, 11, 3, 6, 2, 3, 4)
TOTAL_WEIGHT = sum(WEIGHTS)
DEMAND = ((0, 0, 0), (1, 0, 0), (0, 1, 1), (1, 2, 0))
SEVERE = 3
PRIOR_ALLOWANCE_CENTS = 100
REALIZED_TOLERANCE_CENTS = 200
AUDITED_RECOURSE = ("forecast_adaptive", "matched_expected", "matched_severe", "earlier_absence")


def fixture(seed, count):
    for number in range(count):
        rng = Random(seed + 371 * number)
        held = Random(seed + 139_211 + 521 * number)
        n = 2 + int(number % 3 != 0)
        floor = (1, 1) + ((int(number % 4 == 0),) if n == 3 else ())
        cells = tuple(range(n))
        specialists = tuple(Worker(rng.randrange(1450, 2300, 25), (cell,)) for cell in cells)
        early = specialists + (
            Worker(rng.randrange(1800, 2900, 25), cells),
            Worker(rng.randrange(1400, 2250, 25), (0, n - 1)),
            Worker(rng.randrange(1550, 2375, 25), (1, n - 1)),
        )
        late = (
            Worker(rng.randrange(1700, 2600, 25), (0,)),
            Worker(rng.randrange(1850, 3000, 25), (1,)),
            Worker(rng.randrange(2000, 3150, 25), cells),
            Worker(rng.randrange(1825, 2850, 25), (1, n - 1)),
        )
        obligation = (0, 525, 1025)[number % 3]
        cap = (sum(w.cents for w, required in zip(specialists, floor) if required) + obligation
               + (2100, 3300, 5100, 6900, 8200, 3800)[number % 6])
        prior = []
        for state in range(8):
            pattern = DEMAND[state // 2]
            allowed = ([True] * 4 if state % 2 == 0 else
                       [number % 3 == 1, number % 3 == 0, False, number % 4 != 1])
            prior.append(Event(tuple(need + extra for need, extra in zip(floor, pattern)),
                               tuple(allowed), False, state))
        realized = []
        for state in held.choices(range(8), weights=WEIGHTS, k=DRAWS):
            observed = prior[state]
            demand, available = list(observed.demand), list(observed.available)
            if held.randrange(5) == 0:
                demand[0] += 1
                demand[1] += 1
                available[2] = False
            if held.randrange(6) == 0:
                available[held.randrange(4)] = False
            if held.randrange(7) == 0:
                demand[held.randrange(n)] += 1
            realized.append(Event(tuple(demand), tuple(available), False, state))
        yield Design(f"{seed}-{number:02d}", floor, early, late, cap, obligation, tuple(prior), tuple(realized))


def recourse(design, early, event):
    return enumerate_recourse(design, early, event)[0]


def weighted_total(values, indexes, fn):
    return sum(WEIGHTS[i] * fn(values[i]) for i in indexes)


def cvar80(values):
    remaining = TOTAL_WEIGHT // 5
    total = 0
    for loss, weight in sorted(zip((row[0] for row in values), WEIGHTS), reverse=True):
        added = min(remaining, weight)
        total += added * loss
        remaining -= added
        if not remaining:
            break
    threshold_check = min((TOTAL_WEIGHT // 5) * threshold +
                          sum(weight * max(value[0] - threshold, 0) for value, weight in zip(values, WEIGHTS))
                          for threshold in range(max(row[0] for row in values) + 1))
    assert total == threshold_check
    return total


def marginal_quantile(design):
    target = ceil(Fraction(4 * TOTAL_WEIGHT, 5))
    demand = []
    for cell in range(len(design.floor)):
        support = sorted((event.demand[cell], WEIGHTS[i]) for i, event in enumerate(design.prior))
        count = 0
        for need, mass in support:
            count += mass
            if count >= target:
                demand.append(need)
                break
    return Event(tuple(demand), (True,) * len(design.late), False, -2)


def mask_value(design, early):
    return sum(2 ** i for i, (worker, cell) in enumerate(first_variables(design)) if early[worker] == cell)


def take_pareto(records):
    """Keep the best shortage at each wage and remove points dominated by cheaper pay."""
    cheapest = {}
    for pay, shortage, adds, masks, plans in records:
        value = (shortage, adds, masks, plans)
        if pay not in cheapest or value < cheapest[pay]:
            cheapest[pay] = value
    frontier, best_shortage = [], float("inf")
    for pay, value in sorted(cheapest.items()):
        if value[0] < best_shortage:
            frontier.append((pay, *value))
            best_shortage = value[0]
    return frontier


def choose_information(cache, groups, pay_limit):
    """Exact finite DP on total expected paid cents, with shared budget across signal strata."""
    frontier = [(0, 0, 0, (), ())]
    for group in groups:
        choices = take_pareto(
            (weighted_total(values, group, lambda value: value[1]),
             weighted_total(values, group, lambda value: value[0]),
             weighted_total(values, group, lambda value: value[2]), (mask,), (early,))
            for early, values, mask in cache
        )
        frontier = take_pareto(
            (a[0] + b[0], a[1] + b[1], a[2] + b[2], a[3] + b[3], a[4] + b[4])
            for a in frontier for b in choices if a[0] + b[0] <= pay_limit
        )
    pay, gap, adds, _, plans = min(frontier, key=lambda record: (record[1], record[0], record[2], record[3]))
    return {"expected_wage_numerator": pay, "expected_shortage_numerator": gap, "expected_adds_numerator": adds,
            "state_plans": {index: early for indexes, early in zip(groups, plans) for index in indexes}}


def choose(design):
    """Use a copy with no scored inputs; no held event can enter any advance choice."""
    assert not design.scored
    start = perf_counter()
    states = tuple(range(8))
    seasonal = Event(design.floor, (True,) * len(design.late), False, -1)
    forecast = max(range(4), key=lambda mode: sum(WEIGHTS[2 * mode : 2 * mode + 2]))
    conventional = Event(design.prior[2 * forecast].demand, (True,) * len(design.late), False, -3)
    routines = {label: enumerate_policy(design, (event,), (1,), False)[2] for label, event in
                (("seasonal_adaptive", seasonal), ("forecast_adaptive", conventional),
                 ("quantile_adaptive", marginal_quantile(design)))}
    cache = [(early, [recourse(design, early, event) for event in design.prior], mask_value(design, early))
             for early in early_options(design)]
    routines["expected_adaptive"] = audited_policy(design, design.prior, WEIGHTS, robust=False)
    routines["minimax_adaptive"] = audited_policy(design, design.prior, WEIGHTS, robust=True)
    routines["cvar_adaptive"] = min(cache, key=lambda item: (
        cvar80(item[1]), *(weighted_total(item[1], states, lambda value: value[i]) for i in (0, 1, 2)), item[2]
    ))[0]
    baseline = next(values for early, values, _ in cache if early == routines["forecast_adaptive"])
    benchmark = weighted_total(baseline, states, lambda val: val[1])
    max_pay = benchmark + PRIOR_ALLOWANCE_CENTS * TOTAL_WEIGHT
    affordable = [(early, values, mask) for early, values, mask in cache
                  if weighted_total(values, states, lambda value: value[1]) <= max_pay]
    routines["matched_severe"] = min(affordable, key=lambda item: (
        weighted_total(item[1], states, lambda value: int(value[0] >= SEVERE)),
        weighted_total(item[1], states, lambda value: value[0]), cvar80(item[1]),
        weighted_total(item[1], states, lambda value: value[1]), item[2]
    ))[0]
    information = {
        label: choose_information(cache, groups, max_pay)
        for label, groups in (
            ("matched_expected", (states,)), ("earlier_demand", ((0, 1), (2, 3), (4, 5), (6, 7))),
            ("earlier_absence", ((0, 2, 4, 6), (1, 3, 5, 7))), ("earlier_both", tuple((i,) for i in states)),
        )
    }
    no_info, demand, absence, both = (information[key]["expected_shortage_numerator"] for key in information)
    assert no_info >= max(demand, absence) >= min(demand, absence) >= both
    assert all(row["expected_wage_numerator"] <= max_pay for row in information.values())
    return {
        "constant_plans": routines, "information_plans": information,
        "feasible_advance_options": len(cache), "matched_advance_options": len(affordable),
        "prior_wage_ceiling_numerator": max_pay, "prior_forecast_paid_numerator": benchmark,
        "prior_matched_severe_paid_numerator": next(weighted_total(values, states, lambda value: value[1])
                                                    for early, values, _ in cache if early == routines["matched_severe"]),
        "advance_replay_time_ms_including_independent_checks": round(1000 * (perf_counter() - start), 3),
    }


def score(design):
    known = replace(design, scored=())
    selection = choose(known)
    routines = selection["constant_plans"]
    front = early_options(known)
    events = []
    for index, event in enumerate(design.scored):
        start = perf_counter()
        early_by_policy = {
            **routines,
            **{key: value["state_plans"][event.state] for key, value in selection["information_plans"].items()},
        }
        exact = {label: recourse(known, early, event) for label, early in early_by_policy.items()}
        ultimate = min((recourse(known, early, event), early) for early in front)
        assert all(ultimate[0][0] <= value[0] for value in exact.values())
        seasonal = routines["seasonal_adaptive"]
        values = {
            "seasonal_static": (shortfall(event.demand, seasonal),
                                active_cost(known.early, seasonal) + known.cancellation, 0),
            "seasonal_greedy": greedy_recourse(known, seasonal, event),
            **exact, "perfect_hindsight_cap": ultimate[0],
        }
        assert all(value[1] <= known.cap for value in values.values())
        reference = selection["constant_plans"]["forecast_adaptive"]
        edits = {label: sum(int(a >= 0) + int(b >= 0) for a, b in zip(reference, early) if a != b)
                 for label, early in early_by_policy.items()}
        exact_runtime = round(1000 * (perf_counter() - start), 3)
        audited = {}
        if index in (0, 4):
            for label in AUDITED_RECOURSE:
                production = product_recourse(known, early_by_policy[label], event)
                assert production[:2] == values[label][:2]
                audited[label] = {"matches_wage_and_shortage": True,
                                  "late_count_tie": production[2] != values[label][2]}
        events.append({"event": asdict(event), "values": values, "early_assignment_edits_vs_forecast": edits,
                       "production_audit": audited, "all_policy_and_hindsight_replay_ms": exact_runtime})
    return {"roster": design.identity, "cap_cents": known.cap, "floor": known.floor,
            "cancellation_cents": known.cancellation, "plans": selection, "events": events}


def event_summary(values):
    gaps = sorted(row[0] for row in values)
    return {
        "n": len(values), "mean_shortage_hours": mean(gaps), "nearest_rank_p90_hours": gaps[ceil(.9 * len(gaps)) - 1],
        "worst_decile_mean_hours": mean(gaps[-ceil(len(gaps) * .1):]), "max_shortage_hours": gaps[-1],
        "severe_count": sum(gap >= SEVERE for gap in gaps), "full_coverage_count": gaps.count(0),
        "mean_paid_cents": mean(row[1] for row in values), "mean_late_added_assignments": mean(row[2] for row in values),
    }


def pair(rows, first, second):
    gaps = defaultdict(list)
    severe = defaultdict(list)
    wages = defaultdict(list)
    close = []
    for row in rows:
        for event in row["events"]:
            base, policy = event["values"][first], event["values"][second]
            key = row["roster"]
            gaps[key].append(policy[0] - base[0])
            severe[key].append(int(policy[0] >= SEVERE) - int(base[0] >= SEVERE))
            wages[key].append(policy[1] - base[1])
            if abs(policy[1] - base[1]) <= REALIZED_TOLERANCE_CENTS:
                close.append((base, policy))
    flatten = lambda grouped: [value for group in grouped.values() for value in group]
    gap_changes, wage_changes = flatten(gaps), flatten(wages)
    return {
        "paired_gap_hours": distribution(gap_changes), "paired_wage_cents": distribution(wage_changes),
        "gap_reduced_tied_worsened": [sum(x < 0 for x in gap_changes), gap_changes.count(0), sum(x > 0 for x in gap_changes)],
        "bootstrap_95_mean_difference": {"gap_hours": bootstrap(gaps, mean), "wages_cents": bootstrap(wages, mean),
                                         "severe_probability": bootstrap(severe, mean)},
        "realized_within_200_cents": {
            "matched_events": len(close), "baseline": event_summary([row[0] for row in close]) if close else None,
            "policy": event_summary([row[1] for row in close]) if close else None,
        },
    }


def summarize(rows):
    policy_keys = rows[0]["events"][0]["values"]
    stats = {label: event_summary([event["values"][label] for row in rows for event in row["events"]])
             for label in policy_keys}
    prior = {}
    for method in rows[0]["plans"]["information_plans"]:
        estimates = [row["plans"]["information_plans"][method] for row in rows]
        prior[method] = {
            field.removesuffix("_numerator"): mean(result[field] / TOTAL_WEIGHT for result in estimates)
            for field in ("expected_wage_numerator", "expected_shortage_numerator", "expected_adds_numerator")
        }
    checks = [test for row in rows for event in row["events"] for test in event["production_audit"].values()]
    policy_measures = {label: distribution([event["early_assignment_edits_vs_forecast"][label]
                                            for row in rows for event in row["events"]])
                       for label in rows[0]["events"][0]["early_assignment_edits_vs_forecast"]}
    return {
        "policies": stats, "paired_vs_forecast": {label: pair(rows, "forecast_adaptive", label)
                                                  for label in policy_keys if label != "forecast_adaptive"},
        "prior_information": prior,
        "earlier_info_vs_no_info": {label: pair(rows, "matched_expected", label)
                                    for label in ("earlier_demand", "earlier_absence", "earlier_both")},
        "mean_advance_policy_wage_numerators_divided_by_mass": {
            key: mean(row["plans"][key] / TOTAL_WEIGHT for row in rows)
            for key in ("prior_forecast_paid_numerator", "prior_wage_ceiling_numerator",
                        "prior_matched_severe_paid_numerator")
        },
        "early_edit_distributions_vs_forecast": policy_measures,
        "production_recourse_checks": len(checks), "tied_late_count": sum(row["late_count_tie"] for row in checks),
        "independent_advance_milp_checks": 2 * len(rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("manifest", "development", "held"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    tick = perf_counter()
    dev, held = tuple(fixture(*DEVELOPMENT)), tuple(fixture(*HELD))
    manifest = {"weights": WEIGHTS, "development": [asdict(row) for row in dev], "held": [asdict(row) for row in held]}
    result = {"mode": args.mode, "protocol_sha256": sha256(PROTOCOL.read_bytes()).hexdigest(),
              "fixture_sha256": sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()}
    if args.mode == "manifest":
        result["manifest"] = manifest
    else:
        selected = dev if args.mode == "development" else held
        rows = []
        for index, design in enumerate(selected, 1):
            rows.append(score(design))
            if index % 4 == 0:
                print(f"Staged planning {index}/{len(selected)}", file=sys.stderr, flush=True)
        result["rows"] = rows
        result["summary"] = summarize(rows)
    result["elapsed_seconds"] = perf_counter() - tick
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()

"""Frozen, exact synthetic reserve staffing comparison with a production recourse audit."""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json
from math import ceil
from pathlib import Path
import platform
from random import Random
from statistics import mean, median
import sys
from time import perf_counter

import numpy as np
import pandas as pd
from scipy import __version__ as scipy_version
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from planning_engine.named import NamedRoster, ProtectedShift, solve_named
from staffing_optimizer import ShiftConstraints

WEIGHTS = (6, 4, 3, 3, 2, 2)
DIRECTIONS = (5, 8, 2, 5, 8, 2)
LABELS = (('north', 'service'), ('south', 'service'), ('north', 'checkout'))
DEVELOPMENT = (1517, 3)
HELD = (97341, 24)
STAMP = datetime(2026, 4, 6, 10)
ONE_HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class Worker:
    cents: int
    cells: tuple[int, ...]


@dataclass(frozen=True)
class Event:
    demand: tuple[int, ...]
    available: tuple[bool, ...]
    signal: bool
    state: int


@dataclass(frozen=True)
class Design:
    identity: str
    floor: tuple[int, ...]
    early: tuple[Worker, ...]
    late: tuple[Worker, ...]
    cap: int
    cancellation: int
    prior: tuple[Event, ...]
    scored: tuple[Event, ...]


def designs(seed, count):
    for index in range(count):
        rng = Random(seed + 347 * index)
        events_rng = Random(seed + 690_000 + 587 * index)
        n = 2 + int(index % 3 == 2)
        floor = (1, 1) + ((int(index % 6 == 5),) if n == 3 else ())
        guaranteed = tuple(Worker(rng.randrange(1450, 2350, 10), (cell,)) for cell in range(n))
        floating = (
            Worker(rng.randrange(1850, 2700, 10), tuple(range(n))),
            Worker(rng.randrange(1400, 2450, 10), (index % 2, n - 1))
        )
        early = guaranteed + floating + ((Worker(rng.randrange(1500, 2450, 10), (1,)),) if index % 4 == 0 else ())
        late = (
            Worker(rng.randrange(1950, 3200, 10), (0,)),
            Worker(rng.randrange(1950, 3200, 10), (1,)),
            Worker(rng.randrange(2550, 3800, 10), tuple(range(n))),
            Worker(rng.randrange(2300, 3200, 10), (index % 2, n - 1))
        )
        cancellation = (0, 350, 875)[index % 3]
        base = sum(guaranteed[i].cents for i, need in enumerate(floor) if need)
        cap = base + cancellation + (1500, 2900, 4800, 6700)[index % 4]

        def scenario(state, held):
            increase = [[0, 0], [1, 0], [0, 1], [1, 1], [2, 0], [0, 2]][state]
            if n == 3:
                increase.append(int((state + index) % 3 == 2))
            allowed = [True] * len(late)
            if state >= 4:
                allowed[state - 4] = False
            if held:
                # Some shocks look different from the planning prior. The hint is noisy and independent
                # of these extra-demand and late absence draws conditional on the original direction.
                if events_rng.randrange(4) == 0:
                    increase[events_rng.randrange(n)] += 1
                for worker in range(len(late)):
                    if events_rng.randrange(8) == 0:
                        allowed[worker] = False
            signal = held and events_rng.randrange(10) < DIRECTIONS[state]
            return Event(tuple(a + b for a, b in zip(floor, increase)), tuple(allowed), signal, state)

        prior = tuple(scenario(state, False) for state in range(len(WEIGHTS)))
        states = events_rng.choices(range(len(WEIGHTS)), weights=WEIGHTS, k=len(WEIGHTS))
        yield Design(f'{seed}-{index:02d}', floor, early, late, cap, cancellation,
                     prior, tuple(scenario(state, True) for state in states))


def active_cost(workers, choices):
    return sum(worker.cents for worker, cell in zip(workers, choices) if cell >= 0)


def shortfall(demand, choices):
    return sum(max(need - choices.count(cell), 0) for cell, need in enumerate(demand))


def early_options(design):
    return [
        choices for choices in product((0,), *[(-1, *sorted(set(w.cells))) for w in design.early[1:]])
        if not shortfall(design.floor, choices) and active_cost(design.early, choices) + design.cancellation <= design.cap
    ]


@lru_cache(maxsize=100_000)
def enumerate_recourse(design, first, event):
    already_paid = active_cost(design.early, first) + design.cancellation
    best = None
    for late in product(*[(-1, *sorted(set(w.cells))) if available else (-1,)
                          for w, available in zip(design.late, event.available)]):
        pay = already_paid + active_cost(design.late, late)
        if pay > design.cap:
            continue
        value = (shortfall(event.demand, first + late), pay, sum(cell >= 0 for cell in late))
        if best is None or value < best[0]:
            best = (value, late)
    assert best is not None
    return best


def greedy_recourse(design, first, event):
    late = [-1] * len(design.late)
    pay = active_cost(design.early, first) + design.cancellation
    for i in sorted(range(len(design.late)), key=lambda i: (design.late[i].cents, i)):
        worker = design.late[i]
        if not event.available[i] or pay + worker.cents > design.cap:
            continue
        choices = first + tuple(late)
        targets = sorted(set(worker.cells), key=lambda c: (-(event.demand[c] - choices.count(c)), c))
        if event.demand[targets[0]] > choices.count(targets[0]):
            late[i] = targets[0]
            pay += worker.cents
    return shortfall(event.demand, first + tuple(late)), pay, sum(c >= 0 for c in late)


def policy_value(outcomes, weights, robust):
    expectation = tuple(sum(w * v[i] for w, v in zip(weights, outcomes)) for i in range(3))
    return (max(row[0] for row in outcomes), *expectation) if robust else expectation


def first_variables(design):
    return tuple((i, c) for i, worker in enumerate(design.early) for c in sorted(set(worker.cells)))


def enumerate_policy(design, events, weights, robust):
    names = first_variables(design)
    return min(
        (policy_value([enumerate_recourse(design, first, e)[0] for e in events], weights, robust),
         sum(2 ** i for i, (worker, cell) in enumerate(names) if first[worker] == cell), first)
        for first in early_options(design)
    )


def milp_policy(design, events, weights, robust):
    names = first_variables(design)
    lower = [int(w == 0 and cell == 0) for w, cell in names]
    upper = [1] * len(names)
    late = []
    gaps = []
    for event in events:
        local = []
        for worker, allowed in enumerate(event.available):
            if allowed:
                for cell in sorted(set(design.late[worker].cells)):
                    local.append((len(lower), worker, cell))
                    lower.append(0)
                    upper.append(1)
        late.append(local)
        gaps.append(list(range(len(lower), len(lower) + len(design.floor))))
        lower.extend([0] * len(design.floor))
        upper.extend(event.demand)
    worst = len(lower) if robust else None
    if worst is not None:
        lower.append(0)
        upper.append(max(map(sum, (e.demand for e in events))))
    rows, left, right = [], [], []

    def add(entries, low=-np.inf, high=np.inf):
        rows.append(dict(entries))
        left.append(low)
        right.append(high)

    for i in range(len(design.early)):
        add(((index, 1) for index, (worker, _) in enumerate(names) if worker == i), high=1)
    for cell, need in enumerate(design.floor):
        add(((index, 1) for index, (_, c) in enumerate(names) if c == cell), low=need)
    early_costs = [(j, design.early[worker].cents) for j, (worker, _) in enumerate(names)]
    for e, event in enumerate(events):
        recourse = late[e]
        for worker in range(len(design.late)):
            add(((j, 1) for j, who, _ in recourse if who == worker), high=1)
        for cell, need in enumerate(event.demand):
            current = [(j, 1) for j, (_, c) in enumerate(names) if cell == c]
            current.extend((j, 1) for j, _, c in recourse if cell == c)
            current.append((gaps[e][cell], 1))
            add(current, low=need)
        add(early_costs + [(j, design.late[worker].cents) for j, worker, _ in recourse],
            high=design.cap - design.cancellation)
        if worst is not None:
            add([*((j, 1) for j in gaps[e]), (worst, -1)], high=0)

    objectives = []
    if worst is not None:
        objectives.append({worst: 1})
    objectives.extend([
        {j: weight for weight, indices in zip(weights, gaps) for j in indices},
        {**{j: cost * sum(weights) for j, cost in early_costs},
         **{j: weight * design.late[i].cents for weight, indices in zip(weights, late) for j, i, _ in indices}},
        {j: weight for weight, indices in zip(weights, late) for j, _, _ in indices},
        {j: 2 ** j for j in range(len(names))},
    ])
    for entries in objectives:
        row_indices, columns, values = [], [], []
        for row, coefficients in enumerate(rows):
            for column, weight in coefficients.items():
                row_indices.append(row)
                columns.append(column)
                values.append(weight)
        matrix = coo_matrix((values, (row_indices, columns)), shape=(len(rows), len(lower))).tocsc()
        cost = np.zeros(len(lower))
        for j, value in entries.items():
            cost[j] = value
        result = milp(cost, integrality=np.ones(len(lower)), bounds=Bounds(lower, upper),
                      constraints=LinearConstraint(matrix, left, right),
                      options={'time_limit': 12, 'mip_rel_gap': 0})
        if result.status != 0 or not result.success:
            raise AssertionError((design.identity, result.status, result.message))
        optimum = round(result.fun)
        assert abs(optimum - result.fun) < 0.1
        add(entries.items(), optimum, optimum)
    first = [-1] * len(design.early)
    for j, (worker, cell) in enumerate(names):
        if result.x[j] > 0.5:
            first[worker] = cell
    first = tuple(first)
    return first


def audited_policy(design, events, weights, robust=False):
    expectation, _, reference = enumerate_policy(design, events, weights, robust)
    actual = milp_policy(design, events, weights, robust)
    observed = policy_value([enumerate_recourse(design, actual, e)[0] for e in events], weights, robust)
    if actual != reference or observed != expectation:
        raise AssertionError((design.identity, reference, actual, expectation, observed))
    return actual


@lru_cache(maxsize=100_000)
def product_recourse(design, first, event):
    profiles = []
    for group, workers, allowed in (('early', design.early, tuple(c >= 0 for c in first)),
                                    ('reserve', design.late, event.available)):
        for index, (worker, permitted) in enumerate(zip(workers, allowed)):
            labels = [LABELS[cell] for cell in sorted(set(worker.cells))]
            profiles.append({
                'worker_id': f'{group}-{index}', 'hourly_wage_cents': worker.cents,
                'eligibility': [{'location_id': site, 'role_id': role} for site, role in labels],
                'availability': [{'location_id': site, 'start': STAMP, 'end': STAMP + ONE_HOUR}
                                 for site in sorted({site for site, _ in labels}) if permitted],
                'minimum_paid_shift_minutes': 60, 'maximum_paid_shift_minutes': 60,
                'maximum_weekly_paid_minutes': 60,
                'outside_plan_paid_minutes': [{'week_start': STAMP.date(), 'outside_plan_paid_minutes': 0}],
            })
    locked = []
    for worker, cell in enumerate(first):
        if cell >= 0:
            site, role = LABELS[cell]
            locked.append(ProtectedShift(worker_id=f'early-{worker}', location_id=site, role_id=role,
                                         coverage_start=STAMP, coverage_end=STAMP + ONE_HOUR,
                                         paid_start=STAMP, paid_end=STAMP + ONE_HOUR,
                                         hourly_wage_cents=design.early[worker].cents))
    roster = NamedRoster(timezone='Etc/UTC', workweek_start_weekday=0, coverage_policy='minimize_shortages',
                         workers=profiles, protected_shifts=locked)
    requirements = pd.DataFrame([{
        'location_id': site, 'role_id': role, 'bucket_start': STAMP,
        'required_headcount': need, 'maximum_headcount': max(need, first.count(cell)),
        'hourly_cost': 0, 'shortage_weight': 1
    } for cell, (need, (site, role)) in enumerate(zip(event.demand, LABELS))])
    result = solve_named(requirements, roster, ShiftConstraints(60, 1, 1, 60),
                         budget_cents=design.cap, outstanding_wage_cent_minutes=design.cancellation * 60)
    assert result['solver_status'] == 'optimal', result
    protected = result['shifts'].loc[lambda shifts: shifts['protected']]
    identity = ['worker_id', 'location_id', 'role_id']
    assert set(protected[identity].itertuples(index=False, name=None)) == {
        (shift.worker_id, shift.location_id, shift.role_id) for shift in locked
    }
    paid, remainder = divmod(result['budget']['total_wage_cent_minutes'], 60)
    assert remainder == 0
    value = (result['uncovered_worker_slots'], paid,
             sum(str(worker).startswith('reserve') for worker in result['shifts']['worker_id']))
    expected = enumerate_recourse(design, first, event)[0]
    # Production solves weighted shortage then wages. A tied-pay difference in reserve count
    # is retained explicitly because the experimental third tie-break is not a production promise.
    assert value[:2] == expected[:2], (design.identity, value, expected)
    return value


def information(design, expected, signal, perfect):
    def no_hint(v, i, j):
        return WEIGHTS[i] * (DIRECTIONS[i] if j else 10 - DIRECTIONS[i]) * v[i][j]
    result = []
    for policy in (lambda i, j: expected, lambda i, j: signal[j], lambda i, j: perfect[i]):
        values = [[enumerate_recourse(design, policy(i, j), e)[0] for j in (0, 1)]
                  for i, e in enumerate(design.prior)]
        result.append(tuple(sum(no_hint([[value[k] for value in row] for row in values], i, j)
                                for i in range(len(values)) for j in (0, 1)) for k in range(3)))
    assert result[0][0] >= result[1][0] >= result[2][0], result
    return dict(zip(('no_hint', 'noisy_hint', 'perfect_information'), result))


def scored_design(design):
    point = audited_policy(design, design.prior[:1], (1,))
    expected = audited_policy(design, design.prior, WEIGHTS)
    worst = audited_policy(design, design.prior, WEIGHTS, True)
    hinted = [
        audited_policy(design, design.prior, tuple(w * (p if hint else 10 - p)
                                                  for w, p in zip(WEIGHTS, DIRECTIONS)))
        for hint in (False, True)
    ]
    prior_perfect = [audited_policy(design, [event], [1]) for event in design.prior]
    exact_information = information(design, expected, hinted, prior_perfect)
    receipts = []
    for event in design.scored:
        hindsight = audited_policy(design, [event], [1])
        rows = {'static': (shortfall(event.demand, point), active_cost(design.early, point) + design.cancellation, 0),
                'greedy': greedy_recourse(design, point, event)}
        plans = {'point': point, 'expected': expected, 'robust': worst, 'signal': hinted[event.signal], 'perfect': hindsight}
        recourse_ties = {}
        for label, first in plans.items():
            rows[label] = enumerate_recourse(design, first, event)[0]
            production = product_recourse(design, first, event)
            if rows[label][2] != production[2]:
                recourse_ties[label] = [rows[label][2], production[2]]
        for row in rows.values():
            assert row[1] <= design.cap
        receipts.append({'event': asdict(event), 'values': rows, 'production_tied_edits': recourse_ties})
    return {'id': design.identity, 'mandatory_floor': design.floor, 'cap_cents': design.cap,
            'cancellation_cents': design.cancellation, 'policy_solve_checks': 17,
            'approved_assignments': {'point': point, 'expected': expected, 'robust': worst, 'signal': hinted},
            'prior_maximum_shortage': {name: max(enumerate_recourse(design, first, e)[0][0] for e in design.prior)
                                       for name, first in {'point': point, 'expected': expected, 'robust': worst}.items()},
            'analytic_information_loss_numerators': exact_information, 'events': receipts}


def summarize(rows):
    outcomes = defaultdict(list)
    for row in rows:
        for event in row['events']:
            for name, value in event['values'].items():
                outcomes[name].append(value)
    statistics = {}
    for name, values in outcomes.items():
        shortage = sorted(v[0] for v in values)
        n = len(shortage)
        statistics[name] = {'events': n, 'mean_shortage': mean(shortage), 'p90': shortage[ceil(n * .9) - 1],
                            'mean_worst_decile': mean(shortage[-ceil(n * .1):]), 'maximum': shortage[-1],
                            'full_coverage': shortage.count(0), 'mean_paid_cents': mean(v[1] for v in values),
                            'mean_late_additions': mean(v[2] for v in values)}
    comparisons = {}
    for candidate, benchmark in (('expected', 'point'), ('robust', 'point'), ('signal', 'point'),
                                 ('robust', 'expected'), ('signal', 'expected'), ('point', 'greedy')):
        paired = [(event['values'][candidate], event['values'][benchmark]) for row in rows for event in row['events']]
        differences = [trial[0] - baseline[0] for trial, baseline in paired]
        comparisons[f'{candidate}_vs_{benchmark}'] = {
            'shortage_reduced': sum(d < 0 for d in differences),
            'shortage_increased': sum(d > 0 for d in differences),
            'shortage_tied': differences.count(0),
            'median_paired_paid_cents': median(v[1] - b[1] for v, b in paired),
        }
    information_summary = {policy: [mean(row['analytic_information_loss_numerators'][policy][i] / 200 for row in rows)
                                    for i in range(3)]
                           for policy in ('no_hint', 'noisy_hint', 'perfect_information')}
    return statistics, comparisons, information_summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('manifest', 'development', 'held'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    started = perf_counter()
    manifest = {'development': [asdict(row) for row in designs(*DEVELOPMENT)],
                'held': [asdict(row) for row in designs(*HELD)], 'weighted_prior': WEIGHTS,
                'signal_likelihood_numerators': DIRECTIONS, 'signal_denominator': 10}
    payload = json.dumps(manifest, sort_keys=True).encode()
    if args.mode == 'manifest':
        evidence = {'sha256': sha256(payload).hexdigest(), **manifest}
    else:
        rows = [scored_design(row) for row in designs(*(DEVELOPMENT if args.mode == 'development' else HELD))]
        outcomes, contrasts, information_summary = summarize(rows)
        evidence = {'sha256': sha256(payload).hexdigest(), 'mode': args.mode,
                    'python': sys.version.split()[0], 'scipy': scipy_version, 'platform': platform.platform(),
                    'policy_solve_checks': sum(row['policy_solve_checks'] for row in rows),
                    'production_recourse_calls': product_recourse.cache_info().misses,
                    'seconds': perf_counter() - started, 'statistics': outcomes, 'paired': contrasts,
                    'analytic_information': information_summary, 'design_receipts': rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, indent=2) + '\n')


if __name__ == '__main__':
    main()

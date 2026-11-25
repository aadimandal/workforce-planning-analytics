"""Research-only named-roster size and approved-schedule repair experiment."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

import numpy as np
import pandas as pd
from pydantic import Field, ValidationError
from scipy import __version__ as scipy_version
from scipy.optimize import linear_sum_assignment

from examples.benchmark_named_repair import peak_rss_bytes
from backend.workforce_inputs import ROSTER_COLUMNS, parse_roster
from planning_engine.named import NamedRoster, ProtectedShift, Worker, solve_named
from staffing_optimizer import ShiftConstraints


SIZES = (20, 60, 80, 100, 160, 240, 320)
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
START = datetime(2026, 4, 6, 8)
DAYS = 14
CELLS = tuple((f'site-{site}', role) for site in range(4) for role in ('service', 'support'))
SHOCKS = {(0, 1): (0, 1), (2, 0): (4,), (6, 1): (2, 3), (10, 0): (7,), (13, 1): (0, 5)}
OBLIGATION_CENTS = 850


class ResearchRoster(NamedRoster):
    """Opt-in research fixture raising only the worker tuple validation limit."""

    workers: tuple[Worker, ...] = Field(min_length=1, max_length=max(SIZES))


@dataclass(frozen=True)
class Staff:
    identifier: str
    cents: int
    roles: tuple[tuple[str, str], ...]
    windows: frozenset[tuple[datetime, str]]


def start_at(day, period):
    return START + day * DAY + period * 5 * HOUR


def fixture(size):
    staff = []
    periods = [(day, period, start_at(day, period)) for day in range(DAYS) for period in (0, 1)]
    for index in range(size):
        home, primary = CELLS[index % len(CELLS)]
        extra_site = CELLS[(index + 2) % len(CELLS)][0] if index >= 16 and index % 3 == 1 else home
        roles = tuple((site, role) for site in sorted({home, extra_site})
                      for role in ('service', 'support') if role == primary or index >= 8 and index % 5 != 4)
        windows = frozenset(
            (stamp, extra_site if period else home)
            for day, period, stamp in periods
            if index not in SHOCKS.get((day, period), ())
        )
        staff.append(Staff(f'worker-{index:03}', 1500 + 37 * index % 1300, roles, windows))
    prior, grid = [], []
    for _, _, stamp in periods:
        for index, (site, role) in enumerate(CELLS):
            prior.append((stamp, site, role, staff[index].identifier))
            grid.append({'bucket_start': stamp, 'location_id': site, 'role_id': role,
                         'required_headcount': 1, 'maximum_headcount': 1, 'shortage_weight': 1, 'hourly_cost': 0})
    return pd.DataFrame.from_records(grid), staff, tuple(prior)


def shift(row, cents):
    stamp, site, role, worker = row
    return ProtectedShift(worker_id=worker, location_id=site, role_id=role,
                          coverage_start=stamp, coverage_end=stamp + HOUR, paid_start=stamp,
                          paid_end=stamp + HOUR, hourly_wage_cents=cents)


def matching_oracle(staff, prior, absent):
    """Exact wage optimum at the proven edit lower bound on this separable fixture."""
    by_worker = {worker.identifier: worker for worker in staff}
    frozen = set(prior) - absent
    occupied = {(stamp, worker) for stamp, _, _, worker in frozen}
    missing = defaultdict(list)
    for stamp, site, role, _ in sorted(absent):
        missing[stamp].append((site, role))
    pay = sum(by_worker[worker].cents for _, _, _, worker in frozen) + OBLIGATION_CENTS
    invalid = max(worker.cents for worker in staff) * len(CELLS) + 1
    for stamp, cells in missing.items():
        matrix = np.array([
            [worker.cents if ((stamp, worker.identifier) not in occupied and (stamp, site) in worker.windows
                              and (site, role) in worker.roles) else invalid for worker in staff]
            for site, role in cells
        ], dtype=int)
        rows, columns = linear_sum_assignment(matrix)
        assert len(rows) == len(cells) and (matrix[rows, columns] < invalid).all()
        pay += int(matrix[rows, columns].sum())
    return 2 * len(absent), pay


def prepare_roster(staff, locks, absent, strategy, model):
    owned = defaultdict(set)
    for stamp, site, _, worker in locks:
        owned[worker].add((stamp, site))
    mutable_windows = {(stamp, site) for stamp, site, _, _ in absent}
    profiles = []
    for worker in staff:
        windows = worker.windows
        if strategy == 'neighborhood':
            windows = (windows & mutable_windows) | owned[worker.identifier]
            if not windows:
                continue
        profiles.append({
            'worker_id': worker.identifier, 'hourly_wage_cents': worker.cents,
            'eligibility': [{'location_id': site, 'role_id': role} for site, role in worker.roles],
            'availability': [{'location_id': site, 'start': stamp, 'end': stamp + HOUR}
                             for stamp, site in sorted(windows)],
            'minimum_paid_shift_minutes': 60, 'maximum_paid_shift_minutes': 60,
            'maximum_weekly_paid_minutes': 14 * 60,
            'outside_plan_paid_minutes': [
                {'week_start': (START + week * DAY).date(), 'outside_plan_paid_minutes': 0}
                for week in range(0, DAYS, 7)
            ],
        })
    wage = {worker.identifier: worker.cents for worker in staff}
    return model(timezone='Etc/UTC', workweek_start_weekday=0, coverage_policy='required',
                 workers=profiles, protected_shifts=[shift(row, wage[row[3]]) for row in locks])


def verified_result(result, staff, prior, locks, expected, cap):
    workers = {worker.identifier: worker for worker in staff}
    actual = set()
    coverage = Counter()
    availability_used = set()
    weekly = Counter()
    cents = OBLIGATION_CENTS
    for row in result['shifts'].itertuples(index=False):
        person = workers[row.worker_id]
        stamp, site, role = row.shift_start, row.location_id, row.role_id
        assert row.paid_minutes == 60 and row.shift_end == stamp + HOUR
        assert (stamp, site) in person.windows and (site, role) in person.roles
        assert (stamp, row.worker_id) not in availability_used
        availability_used.add((stamp, row.worker_id))
        epoch = (stamp.date() - START.date()).days // 7
        weekly[(row.worker_id, epoch)] += 1
        coverage[(stamp, site, role)] += 1
        actual.add((stamp, site, role, row.worker_id))
        cents += person.cents
    edits = len(set(prior) ^ actual)
    assert coverage == Counter((stamp, site, role) for stamp, site, role, _ in prior)
    assert all(total <= 14 for total in weekly.values()) and set(locks) <= actual
    assert (edits, cents) == expected and cents <= cap
    assert (result['repair']['changed_assignments'], result['budget']['total_wage_cent_minutes']) == (edits, cents * 60)
    return {'assignment_edits': edits, 'wages_cents': cents, 'uncovered_worker_slots': 0,
            'candidate_count': result['candidate_count'], 'verified_lock_count': len(locks)}


def case(size, strategy):
    begin = perf_counter()
    grid, staff, prior = fixture(size)
    wage = {worker.identifier: worker.cents for worker in staff}
    windows = {worker.identifier: worker.windows for worker in staff}
    absent = {row for row in prior if (row[0], row[1]) not in windows[row[3]]}
    assert len(absent) == sum(map(len, SHOCKS.values()))
    initial_locks = [row for row in prior if row[0] == START]
    locks = initial_locks if strategy == 'full' else sorted(set(prior) - absent)
    expected = matching_oracle(staff, prior, absent)
    cap = sum(wage[row[3]] for row in prior) + OBLIGATION_CENTS + 2_000 * len(absent)
    assert expected[1] <= cap
    model = NamedRoster if size <= 80 else ResearchRoster
    roster = prepare_roster(staff, locks, absent, strategy, model)
    reference = tuple(shift(row, wage[row[3]]) for row in prior)
    setup_seconds = perf_counter() - begin
    started = perf_counter()
    receipt = {'workers': size, 'engine_workers': len(roster.workers), 'approach': strategy, 'grid_rows': len(grid),
               'over_limit_roster_research_only': size > 80, 'candidate_locks': len(locks),
               'setup_seconds': setup_seconds, 'cap_cents': cap, 'exact_lower_bound_edits': expected[0],
               'matching_optimum_wages_cents': expected[1]}
    try:
        result = solve_named(grid, roster, ShiftConstraints(60, 1, 1, 60), budget_cents=cap,
                             repair_reference=reference, outstanding_wage_cent_minutes=OBLIGATION_CENTS * 60)
    except ValueError as error:
        if 'exceeds the experimental limit' not in str(error) and 'matrix is too large' not in str(error):
            raise
        receipt.update(status='rejected_model_size', reason=str(error))
    else:
        receipt['status'] = result['solver_status']
        if result['solver_status'] == 'optimal':
            receipt.update(verified_result(result, staff, prior, locks, expected, cap))
        else:
            receipt['reason'] = result['reason']
    receipt['solve_seconds'] = perf_counter() - started
    receipt['peak_rss_bytes'] = peak_rss_bytes()
    return receipt


def admission():
    audit = {}
    for size in (79, 80, 81):
        sample = ['{},Demo employee {},site-0:service,,17.00,60,60,840,'.format(i, i) for i in range(size)]
        csv = ('\n'.join([','.join(ROSTER_COLUMNS), *sample]) + '\n').encode()
        try:
            result, _ = parse_roster('rost.csv', csv, None, 'Etc/UTC', 0)
            import_result = len(result['employees'])
        except ValueError as error:
            import_result = str(error)
        worker = {'worker_id': 'unused', 'hourly_wage_cents': 1700,
                  'eligibility': [{'location_id': 'site-0', 'role_id': 'service'}],
                  'minimum_paid_shift_minutes': 60, 'maximum_paid_shift_minutes': 60,
                  'maximum_weekly_paid_minutes': 840, 'availability': [], 'outside_plan_paid_minutes': []}
        try:
            model = NamedRoster(timezone='Etc/UTC', workweek_start_weekday=0, coverage_policy='required',
                                workers=[{**worker, 'worker_id': f'worker-{i}'} for i in range(size)])
            model_result = len(model.workers)
        except ValidationError as error:
            check = error.errors(include_input=False)[0]
            model_result = {'field': list(check['loc']), 'capacity': check['ctx']['max_length']}
        audit[str(size)] = {'import': import_result, 'typed_model': model_result}
    assert audit['80'] == {'import': 80, 'typed_model': 80}
    assert audit['81']['typed_model'] == {'field': ['workers'], 'capacity': 80}
    assert 'between 1 and 80' in audit['81']['import']
    return audit


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--single', type=int, choices=SIZES)
    parser.add_argument('--approach', choices=('full', 'neighborhood'))
    args = parser.parse_args()
    if args.single is not None:
        if not args.approach:
            parser.error('--single requires --approach')
        print(json.dumps(case(args.single, args.approach)))
        return
    if args.out is None:
        parser.error('--out is required')
    cases = []
    for size in SIZES:
        for policy in ('full', 'neighborhood'):
            result = subprocess.run(
                [sys.executable, '-m', 'examples.edelman_validation_scale', '--single', str(size), '--approach', policy],
                check=True, capture_output=True, text=True
            )
            cases.append(json.loads(result.stdout))
    receipt = {'platform': platform.platform(), 'python': platform.python_version(), 'scipy': scipy_version,
               'production_admission': admission(), 'cases': cases}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(receipt, indent=2) + '\n')


if __name__ == '__main__':
    main()

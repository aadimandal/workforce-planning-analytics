"""Frozen multiday synthetic shocks and cost-disruption-service model comparisons."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import astuple, replace
import hashlib
import json
from pathlib import Path
import platform
from random import Random
from statistics import mean, median
from time import perf_counter

from examples import edelman_research_adaptive as adaptive

VARIANTS = (
    (8, 1, 3, 1, 1, 1_600, False), (10, 1, 4, 2, 2, 3_150, True),
    (12, 2, 4, 1, 1, 4_100, False), (12, 2, 5, 2, 1, 5_300, True),
    (15, 2, 6, 1, 1, 2_800, False), (16, 2, 6, 2, 2, 7_200, True),
    (18, 3, 5, 1, 1, 6_500, False), (20, 2, 7, 2, 2, 8_750, True),
    (23, 3, 5, 2, 2, 9_850, False), (26, 3, 6, 1, 1, 7_800, True),
    (30, 3, 7, 2, 2, 13_300, False), (34, 3, 7, 2, 1, 10_900, True),
)
SHOCKS = ('absence', 'multiple_absence', 'increase', 'closure', 'cap', 'eligibility',
          'protected_incompatible', 'increase_absence_cap', 'closure_eligibility')
ALLOWANCES = (0, 2, 5, 10)


def shock(base, index, number, kind):
    rng = Random(895_927 + 19_379 * index + 47 * number)
    candidates = sorted(base.prior - base.locked)
    anchor = rng.choice(candidates)
    cell = anchor.cell
    similar = [row for row in candidates if row.cell.start.date() == cell.start.date() and row != anchor]
    cells = dict(base.cells)
    available = set(base.available)
    workers = dict(base.workers)
    cap, obligation = base.budget, 0

    def absence(rows):
        for row in rows:
            available.difference_update({key for key in available if key[0] == row.worker and key[2] == row.cell.start})

    if kind in ('absence', 'multiple_absence', 'increase_absence_cap'):
        affected = [anchor]
        if kind != 'absence':
            affected.extend(rng.sample(similar, min(len(similar), 2)))
        absence(affected)
        obligation = 350 + 110 * len(affected) + 85 * (index % 4)
    if kind in ('increase', 'increase_absence_cap'):
        cells[cell] += 1 + int(index % 3 == 0)
    if kind in ('closure', 'closure_eligibility'):
        for key in cells:
            if key.site == cell.site and key.start.date() == cell.start.date() and not any(x.cell == key for x in base.locked):
                cells[key] = 0
    if kind in ('cap', 'increase_absence_cap'):
        original_wage = sum(workers[row.worker].wage_cents for row in base.prior)
        cap = min(cap, original_wage * (84 + index % 11) // 100)
    if kind in ('eligibility', 'closure_eligibility'):
        # Only staff without a locked shift in this site-role can lose the skill.
        skill = (cell.site, cell.role)
        booked = {row.worker for row in base.locked if (row.cell.site, row.cell.role) == skill}
        losing = [name for name, worker in sorted(workers.items()) if name not in booked and
                  skill in worker.roles and len(worker.roles) > 1]
        for name in rng.sample(losing, min(len(losing), max(1, len(losing) // 2))):
            workers[name] = replace(workers[name], roles=workers[name].roles - {skill})
    if kind == 'protected_incompatible':
        absence([min(base.locked)])
    return replace(base, name=f'{index}-{kind}', cells=cells, available=frozenset(available),
                   workers=workers, budget=cap, obligation=obligation)


def cases(indices):
    for index, variant in indices:
        base = adaptive.describe(index, *variant)
        for number, kind in enumerate(SHOCKS):
            yield shock(base, index, number, kind)


def describe(case):
    return {'id': case.name, 'cap_cents': case.budget, 'cancellation_cents': case.obligation,
            'allow_shortage': case.allow_shortage,
            'cells': [[*astuple(cell), demand] for cell, demand in sorted(case.cells.items())],
            'available': sorted(case.available), 'prior': [astuple(row) for row in sorted(case.prior)],
            'locked': [astuple(row) for row in sorted(case.locked)],
            'workers': {name: [worker.wage_cents, sorted(worker.roles), worker.daily, worker.weekly]
                        for name, worker in sorted(case.workers.items())}}


def static(case):
    started = perf_counter()
    try:
        return adaptive.finish(case, 'verified_feasible', started, list(case.prior))
    except AssertionError as invalid:
        return adaptive.finish(case, 'unchanged_plan_invalid', started, reason=str(invalid))


def product(case, inputs, *, wages_first, cap=None, edit_limit=None):
    grid, roster, reference = inputs
    started = perf_counter()
    result = adaptive.solve_named(grid, roster, adaptive.ShiftConstraints(60, 1, 1, 60), budget_cents=case.budget,
                                  repair_reference=reference, outstanding_wage_cent_minutes=case.obligation * 60,
                                  cost_first=wages_first, maximum_assignment_edits=edit_limit,
                                  maximum_wage_cent_minutes=None if cap is None else cap * 60)
    status = result['solver_status']
    if status != 'optimal':
        return adaptive.finish(case, status, started, reason=result.get('code', result['status']))
    shifts = result['shifts']
    rows = [adaptive.Assignment(adaptive.Cell(row.coverage_start, row.location_id, row.role_id), row.worker_id)
            for row in shifts.itertuples(index=False)]
    assert all(row.paid_minutes == 60 and row.coverage_start == row.shift_start and
               row.coverage_end == row.shift_end == row.shift_start + adaptive.HOUR
               for row in shifts.itertuples(index=False))
    receipt = adaptive.finish(case, status, started, rows, candidates=int(result['candidate_count']))
    assert receipt['uncovered_worker_hours'] == result['uncovered_worker_slots']
    assert receipt['paid_cents'] * 60 == result['budget']['total_wage_cent_minutes']
    assert receipt['changes'] == result['repair']['changed_assignments']
    assert cap is None or receipt['paid_cents'] <= cap
    assert edit_limit is None or receipt['changes'] <= edit_limit
    return receipt


def agree(actual, reference, *, edits):
    if actual['status'] == reference['status'] == 'optimal':
        fields = ('uncovered_worker_hours', 'paid_cents') + (('changes',) if edits else ())
        assert all(actual[k] == reference[k] for k in fields), (actual, reference)
        return 'matched_optimal'
    if actual['status'] in ('infeasible', 'budget_infeasible') and reference['status'] == 'infeasible':
        return 'matched_infeasible'
    if actual['status'] in ('solver_limit', 'solver_error') or reference['status'] == 'unverified':
        return 'unverified'
    raise AssertionError((actual, reference))


def score(case):
    inputs = adaptive.production_inputs(case)
    actual = {'static': static(case), 'greedy': adaptive.greedy(case),
              'wage': product(case, inputs, wages_first=True),
              'disruption': product(case, inputs, wages_first=False)}
    check = {name: adaptive.independent(case, name) for name in ('wage', 'disruption')}
    comparisons = {name: agree(actual[name], check[name], edits=name == 'disruption') for name in check}
    baseline = actual['wage']
    if baseline['status'] == 'optimal':
        wage, edits = baseline['paid_cents'], baseline['changes']
        for percent in ALLOWANCES:
            cap = min(case.budget, wage * (100 + percent) // 100)
            actual[f'allowance_{percent}'] = product(case, inputs, wages_first=False, cap=cap)
        if not case.allow_shortage:
            actual['limit_5'] = product(case, inputs, wages_first=True, edit_limit=5)
            if edits >= 10:
                actual['limit_minus_10'] = product(case, inputs, wages_first=True, edit_limit=edits - 10)
        for row in (actual[k] for k in actual if k.startswith('allowance_')):
            if row['status'] == 'optimal':
                assert row['uncovered_worker_hours'] == baseline['uncovered_worker_hours']
                assert row['changes'] <= edits
        if actual['allowance_0']['status'] == 'optimal':
            assert all(actual['allowance_0'][k] == baseline[k]
                       for k in ('paid_cents', 'uncovered_worker_hours', 'changes'))
    points = {name: tuple(row[key] for key in ('uncovered_worker_hours', 'paid_cents', 'changes'))
              for name, row in actual.items() if 'paid_cents' in row}
    dominated = [name for name, row in points.items() if any(other != row and all(a <= b for a, b in zip(other, row))
                                                            for other in points.values())]
    return {'id': case.name, 'cap_cents': case.budget, 'cancellation_cents': case.obligation,
            'shortage_authorized': case.allow_shortage, 'requested_hours': sum(case.cells.values()),
            'workers': len(case.workers), 'locked': len(case.locked), 'prior': len(case.prior),
            'policies': actual, 'independent': check, 'cross_check': comparisons, 'dominated': dominated}


def compare(rows, first, second):
    valid = [(r['policies'].get(first, {}), r['policies'].get(second, {})) for r in rows]
    paired = [(left, right) for left, right in valid if 'paid_cents' in left and 'paid_cents' in right]
    same_service = [(left, right) for left, right in paired
                    if left['uncovered_worker_hours'] == right['uncovered_worker_hours']]
    delta = [left['changes'] - right['changes'] for left, right in same_service]
    wage = [left['paid_cents'] - right['paid_cents'] for left, right in same_service]
    return {'available_pairs': len(paired), 'same_service_pairs': len(same_service),
            'shortage_better_worse': [sum(left['uncovered_worker_hours'] < right['uncovered_worker_hours'] for left, right in paired),
                                      sum(left['uncovered_worker_hours'] > right['uncovered_worker_hours'] for left, right in paired)],
            'median_edits_and_cents': [median(delta), median(wage)] if same_service else None,
            'edits_lower_same_wage': sum(a < 0 and b == 0 for a, b in zip(delta, wage)),
            'edits_lower_higher_wage': sum(a < 0 and b > 0 for a, b in zip(delta, wage)),
            'edits_tied': delta.count(0), 'edits_higher': sum(d > 0 for d in delta),
            'max_wage_increase': max(wage, default=None)}


def summarize(rows):
    names = sorted({name for row in rows for name in row['policies']})
    policies = {}
    for name in names:
        runs = [row['policies'][name] for row in rows if name in row['policies']]
        valid = [run for run in runs if 'paid_cents' in run]
        policies[name] = {'statuses': Counter(run['status'] for run in runs),
                          'median_wall_ms': median(run['elapsed_ms'] for run in runs),
                          'maximum_wall_ms': max(run['elapsed_ms'] for run in runs),
                          'maximum_candidates': max((run.get('candidates', 0) for run in runs), default=0),
                          'mean_valid_metrics': {key: mean(run[key] for run in valid)
                                                 for key in ('uncovered_worker_hours', 'changes', 'paid_cents')} if valid else None,
                          'dominated_cases': sum(name in row['dominated'] for row in rows)}
    return {'cases': len(rows), 'policies': policies,
            'cross_check': {name: Counter(row['cross_check'][name] for row in rows) for name in ('wage', 'disruption')},
            'comparison_to_wage': {name: compare(rows, name, 'wage') for name in names if name != 'wage'},
            'disruption_to_greedy': compare(rows, 'disruption', 'greedy')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('manifest', 'development', 'held'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    started = perf_counter()
    development = tuple(cases(zip(range(83, 86), VARIANTS[:3])))
    held = tuple(cases(zip(range(40, 52), VARIANTS)))
    data = {'development': [describe(case) for case in development], 'held': [describe(case) for case in held]}
    encoded = json.dumps(data, default=str, sort_keys=True).encode()
    evidence = {'manifest_sha256': hashlib.sha256(encoded).hexdigest()}
    if args.mode == 'manifest':
        evidence.update(data)
    else:
        selected = development if args.mode == 'development' else held
        rows = [score(case) for case in selected]
        evidence.update(mode=args.mode, environment=adaptive.fingerprint(), platform=platform.platform(),
                        summary=summarize(rows), receipts=rows, seconds=perf_counter() - started)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, default=str, indent=2) + '\n')


if __name__ == '__main__':
    main()

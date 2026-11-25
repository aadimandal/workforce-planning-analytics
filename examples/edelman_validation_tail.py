"""Frozen synthetic holdout for matched-cap tail-sensitive reserve planning."""
from __future__ import annotations

from argparse import ArgumentParser
from dataclasses import asdict, replace
from fractions import Fraction
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import platform
from random import Random
from statistics import mean
from time import perf_counter

from examples.edelman_grand_robust import (
    Design, Event, Worker, active_cost, audited_policy, early_options, enumerate_recourse,
    first_variables, greedy_recourse, product_recourse, shortfall,
)


DEVELOPMENT = (714229, 3)
HELD = (808161, 24)
DRAWS = 8
MASS = (7, 4, 4, 2, 2, 2, 2, 2)
PATTERNS = ((0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0),
            (2, 0, 1), (0, 2, 1), (1, 2, 0), (2, 1, 0))
TAIL_MASS = sum(MASS) // 5
SEVERE = 3


def fixture(seed, count):
    for number in range(count):
        roster = Random(seed + number * 337)
        held = Random(seed + 12_000_019 + number * 523)
        n = 2 + int(number % 2 == 0)
        floor = (1, 1) + ((int(number % 4 == 0),) if n == 3 else ())
        all_cells = tuple(range(n))
        base_workers = tuple(Worker(roster.randrange(1450, 2150, 25), (i,)) for i in all_cells)
        early = base_workers + (
            Worker(roster.randrange(1750, 2550, 25), all_cells),
            Worker(roster.randrange(1500, 2300, 25), (0, n - 1)),
            Worker(roster.randrange(1500, 2600, 25), (1, n - 1)),
        )
        late = (
            Worker(roster.randrange(2050, 3000, 25), (0,)),
            Worker(roster.randrange(2050, 3000, 25), (1,)),
            Worker(roster.randrange(2450, 3850, 25), all_cells),
            Worker(roster.randrange(2100, 3200, 25), (1, n - 1)),
        )
        cancellation = (0, 425, 975)[number % 3]
        cap = (sum(worker.cents for worker, required in zip(base_workers, floor) if required)
               + cancellation + (2600, 4200, 6100, 8400)[number % 4])
        prior = []
        for state, pattern in enumerate(PATTERNS):
            present = (state not in (4, 7), state not in (5, 6), True, state != 6)
            demand = tuple(required + more for required, more in zip(floor, pattern))
            prior.append(Event(demand, present, False, state))
        sample = []
        for state in held.choices(range(len(MASS)), weights=MASS, k=DRAWS):
            event = prior[state]
            demand, present = list(event.demand), list(event.available)
            if held.randrange(4) == 0:
                # A held-only common shock raises both locations and removes cross-trained reserve capacity.
                for cell in (0, 1):
                    demand[cell] += 1
                present[2] = False
            if held.randrange(5) == 0:
                present[held.randrange(len(present))] = False
            sample.append(Event(tuple(demand), tuple(present), False, state))
        yield Design(f'{seed}-{number:02d}', floor, early, late, cap, cancellation, tuple(prior), tuple(sample))


def tail_shortage(losses):
    """Integer numerator for the probability-weighted worst 20%, splitting boundary mass."""
    left, numerator = TAIL_MASS, 0
    for loss, weight in sorted(zip(losses, MASS), reverse=True):
        taken = min(left, weight)
        numerator += taken * loss
        left -= taken
        if left == 0:
            break
    return numerator


def tail_policy(design):
    """Enumerate every eligible early plan and independently reconcile the tail score."""
    named = first_variables(design)
    best = None
    for early in early_options(design):
        rows = [enumerate_recourse(design, early, event)[0] for event in design.prior]
        losses = [row[0] for row in rows]
        score = tail_shortage(losses)
        linearization = min(
            TAIL_MASS * threshold + sum(weight * max(loss - threshold, 0)
                                        for loss, weight in zip(losses, MASS))
            for threshold in range(max(losses) + 1)
        )
        assert score == linearization
        expected = tuple(sum(weight * row[i] for weight, row in zip(MASS, rows)) for i in range(3))
        mask = sum(2 ** i for i, (worker, cell) in enumerate(named) if early[worker] == cell)
        candidate = ((score, *expected, mask), early)
        if best is None or candidate < best:
            best = candidate
    assert best is not None
    return best[1]


def score(design):
    # No policy calculation is passed held demand, presence or event identifiers.
    planned = replace(design, scored=())
    point = audited_policy(planned, planned.prior[:1], (1,))
    expected = audited_policy(planned, planned.prior, MASS)
    worst = audited_policy(planned, planned.prior, MASS, robust=True)
    tail = tail_policy(planned)
    plans = {'point_adaptive': point, 'expected_adaptive': expected,
             'worst_adaptive': worst, 'tail_adaptive': tail}
    receipts = []
    for event in design.scored:
        values = {
            'point_static': (shortfall(event.demand, point),
                             active_cost(planned.early, point) + planned.cancellation, 0),
            'point_greedy': greedy_recourse(planned, point, event),
            'tail_static': (shortfall(event.demand, tail),
                            active_cost(planned.early, tail) + planned.cancellation, 0),
        }
        count_ties = []
        for label, early in plans.items():
            value, _ = enumerate_recourse(planned, early, event)
            production = product_recourse(planned, early, event)
            assert production[:2] == value[:2]
            if production[2] != value[2]:
                count_ties.append(label)
            values[label] = value
        assert all(value[1] <= planned.cap for value in values.values())
        receipts.append({'event': asdict(event), 'values': values, 'recourse_count_ties': count_ties})
    prior_tail = {}
    for label, early in plans.items():
        losses = [enumerate_recourse(planned, early, event)[0][0] for event in planned.prior]
        prior_tail[label] = str(Fraction(tail_shortage(losses), TAIL_MASS))
    return {'id': design.identity, 'cap_cents': design.cap, 'floor': design.floor, 'plans': plans,
            'prior_tail': prior_tail, 'events': receipts, 'tail_early_options_checked': len(early_options(planned))}


def summarize(rows):
    events = [event['values'] for row in rows for event in row['events']]
    result = {}
    baseline = [event['point_adaptive'] for event in events]
    for method in events[0]:
        values = [event[method] for event in events]
        losses = sorted(value[0] for value in values)
        n = len(losses)
        paired = [ours[0] - base[0] for ours, base in zip(values, baseline)]
        result[method] = {
            'mean_shortage_h': mean(losses), 'p90_h': losses[ceil(n * .9) - 1],
            'worst_decile_mean_h': mean(losses[-ceil(n * .1):]), 'max_shortage_h': losses[-1],
            'severe_events': sum(loss >= SEVERE for loss in losses), 'zero_shortage_events': losses.count(0),
            'mean_cents': mean(value[1] for value in values), 'mean_late_additions': mean(value[2] for value in values),
            'paired_vs_point_adaptive': {'better': sum(delta < 0 for delta in paired),
                                         'same': paired.count(0), 'worse': sum(delta > 0 for delta in paired)},
        }
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('manifest', 'development', 'held'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    start = perf_counter()
    development, held = tuple(fixture(*DEVELOPMENT)), tuple(fixture(*HELD))
    manifest = {'mass': MASS, 'tail_mass': TAIL_MASS, 'severe_worker_hours': SEVERE,
                'development': [asdict(row) for row in development], 'held': [asdict(row) for row in held]}
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    if args.mode == 'manifest':
        output = {'fixture_sha256': digest, **manifest}
    else:
        rows = [score(design) for design in (development if args.mode == 'development' else held)]
        tallies = summarize(rows)
        output = {
            'fixture_sha256': digest, 'mode': args.mode, 'platform': platform.platform(),
            'design_count': len(rows), 'event_count': sum(len(row['events']) for row in rows),
            'early_milp_oracle_checks': len(rows) * 3,
            'tail_early_options_checked': sum(row['tail_early_options_checked'] for row in rows),
            'production_recourse_calls': product_recourse.cache_info().misses,
            'production_recourse_policy_events': 4 * sum(len(row['events']) for row in rows),
            'seconds': perf_counter() - start, 'statistics': tallies, 'designs': rows,
        }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, indent=2) + '\n')


if __name__ == '__main__':
    main()

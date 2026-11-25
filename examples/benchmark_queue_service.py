"""Replay matched restaurant and hypothetical coffee queue cost-service scenarios locally."""
from __future__ import annotations

from argparse import ArgumentParser
import json
from math import isclose
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy
import pandas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from examples.inference_workflows import LUNCH, configuration, run  # noqa: E402
from planning_engine.inference_contract import Queue  # noqa: E402
from planning_engine.service_queue import simulate  # noqa: E402


def service_metrics(result, replications):
    arrivals = result['arrivals']
    completed = result['served']
    waiting = result['remaining_waiting']
    in_service = result['in_service_at_close']
    abandoned = result['abandoned']
    if not isclose(arrivals, completed + waiting + in_service + abandoned, abs_tol=1e-8):
        raise ValueError('Queue arrivals did not reconcile to completions and closing states.')
    return {
        'mean_arrivals': arrivals,
        'mean_completed': completed,
        'mean_waiting_or_paused_at_close': waiting,
        'mean_in_service_at_close': in_service,
        'mean_uncompleted_at_close': waiting + in_service,
        'mean_unstarted_at_close': result['censored_unstarted'] / replications,
        'conditional_mean_wait_started_seconds': result['mean_wait_started_seconds'],
        'wait_exceedance_lower': result['wait_exceedance_lower'],
        'wait_exceedance_upper': result['wait_exceedance_upper'],
        'mean_congestion_minutes': result['congestion_minutes'],
        'modeled_abandoned': abandoned,
        'simulated_target_met': result['target_met'],
    }


def nondominated(rows):
    keys = ('modeled_wages_usd', 'wait_exceedance_upper', 'mean_uncompleted_at_close')
    # Conditional mean wait is unsuitable for dominance when service-start censoring differs.
    for row in rows:
        row['efficient_for_tested_metrics'] = not any(
            all(other[key] <= row[key] for key in keys) and any(other[key] < row[key] for key in keys)
            for other in rows
        )
    return rows


def restaurant_grid():
    rows = []
    station = LUNCH + '/checkout'
    common_volume = None
    conf = configuration()
    assumptions = conf['period_types']['lunch']['policy']['stations']['checkout']['assumptions']
    for cap in (0, 1, 2, 3):
        conf['roles']['cashier']['maximum_headcount'] = cap
        start = perf_counter()
        result, _ = run(config=conf)
        elapsed = perf_counter() - start
        plan = result['plan']
        queue = plan['queue_validation'][station]
        volume = result['queue_recommendations'][station]['volume']
        if common_volume is None:
            common_volume = volume
        if volume != common_volume or any(servers > cap for servers in queue['servers']):
            raise ValueError('Operational previews must have matching demand and obey their role cap.')
        shifts = plan['shifts']
        wages = hours = 0.0
        for shift in shifts:
            paid = (pandas.Timestamp(shift['shift_end']) - pandas.Timestamp(shift['shift_start'])).total_seconds() / 3600
            hours += paid * shift['headcount']
            wages += paid * shift['headcount'] * conf['roles'][shift['role_id']]['hourly_cost']
        if not (isclose(wages, plan['labor_cost'], abs_tol=1e-8) and isclose(hours, plan['paid_hours'], abs_tol=1e-8)):
            raise ValueError('Restaurant wage and paid-hour calculations did not independently reconcile.')
        summary = service_metrics(queue, assumptions['replications'])
        if cap and all(servers == cap for servers in queue['servers']) and sum(volume[1:]) == 0:
            # Independent check for the configured constant-duration opening batch.
            waits = [assumptions['service_seconds'] * (index // cap) for index in range(int(volume[0]))]
            if waits and waits[-1] + assumptions['service_seconds'] <= conf['bucket_minutes'] * 60:
                assert isclose(summary['conditional_mean_wait_started_seconds'], sum(waits) / len(waits))
        rows.append({'cashier_cap': cap, 'actual_cashier_profile': queue['servers'], 'paid_worker_hours': hours,
                     'modeled_wages_usd': wages, 'weighted_staffing_shortage': plan['weighted_shortage'],
                     'api_elapsed_seconds': elapsed, **summary})
    return {'forecast_orders_per_bucket': common_volume, 'assumptions': assumptions, 'scenarios': nondominated(rows)}


def coffee_grid():
    ref = json.loads((ROOT / 'configs' / 'coffee_shop_demo.json').read_text())
    roles = {row['role_id']: row['hourly_cost'] for row in ref['roles']}
    widths = ref['bucket_minutes'] * 60
    limits = ref['shift_constraints']
    volumes = [14, 24, 31, 28, 35, 22, 20, 38]
    active_hours = len(volumes) * widths / 3600
    paid = active_hours + (limits['pre_shift_buffer_minutes'] + limits['post_shift_buffer_minutes']) / 60
    assert limits['minimum_hours'] <= paid <= limits['maximum_hours']
    assumptions = Queue(arrivals='poisson', service='constant', service_seconds=120, replications=24, seed=755,
                        wait_target_seconds=240, max_wait_exceedance=0.1)
    rows = []
    for staff in range(5):
        start = perf_counter()
        result = simulate(volumes, [staff] * len(volumes), widths, assumptions)
        elapsed = perf_counter() - start
        rows.append({'baristas': staff, 'fixed_shift_leads': 1, 'paid_worker_hours': (staff + 1) * paid,
                     'modeled_wages_usd': paid * (roles['shift lead'] + staff * roles['barista']),
                     'queue_elapsed_seconds': elapsed, **service_metrics(result, assumptions.replications)})
    scaling = []
    for repeats in (1, 10):
        series = volumes * repeats
        times = []
        for _ in range(3):
            start = perf_counter()
            scaled = simulate(series, [3] * len(series), widths, assumptions)
            times.append(perf_counter() - start)
        scaling.append({'half_hour_intervals': len(series), 'replications': assumptions.replications,
                        'total_sampled_arrivals': round(scaled['arrivals'] * assumptions.replications),
                        'queue_wall_seconds_median_of_three': median(times), 'all_seconds': times})
    return {'hypothetical_customer_intensity_per_bucket': volumes, 'hourly_wages_usd': roles,
            'active_hours_per_worker': active_hours, 'paid_hours_per_worker': paid,
            'assumptions': assumptions.model_dump(), 'scenarios': nondominated(rows), 'scaling': scaling}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='Write JSON evidence to this local file')
    args = parser.parse_args()
    with TemporaryDirectory(prefix='workforce-queue-service-') as scratch:
        os.environ['WORKFORCE_AI_DB'] = str(Path(scratch) / 'workforce.sqlite')
        os.environ['WPA_CHAT_PROVIDER'] = 'disabled'
        result = {'python': sys.version.split()[0], 'numpy': numpy.__version__, 'pandas': pandas.__version__,
                  'restaurant': restaurant_grid(), 'coffee': coffee_grid()}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()

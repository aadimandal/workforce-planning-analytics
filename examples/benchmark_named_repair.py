"""Reconcile matched-budget emergency repairs on three synthetic roster sizes."""
from argparse import ArgumentParser
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter
import json
import platform
import sys

import pandas as pd
import scipy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from planning_engine.named import NamedRoster, ProtectedShift, solve_named
from staffing_optimizer import ShiftConstraints


START = datetime(2026, 4, 6, 8)
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
SIZES = ((8, 1, 7), (24, 2, 14), (60, 3, 28))


def fixture(people, locations, days):
    sites = [f'site-{number:02d}' for number in range(locations)]
    worker_locations = {site: [] for site in sites}
    for number in range(people):
        worker_locations[sites[number % locations]].append(number)
    locked_ids = {(site, worker_locations[site][-1], 0) for site in sites}
    unavailable = sites[0], worker_locations[sites[0]][-2], 0
    records, assignments, employees = [], [], []
    for site, workers in worker_locations.items():
        for number in workers:
            current_site = [site] if len(sites) == 1 or number % 5 else [site, sites[(number % locations + 1) % locations]]
            employee = f'worker-{number:02d}'
            wage = 1601 + 23 * number
            availability = []
            for day in range(days):
                begin = START + day * DAY
                for eligible in current_site:
                    if (eligible, number, day) != unavailable:
                        availability.append({'location_id':eligible,'start':begin,'end':begin+HOUR})
                if number in workers[-2:]:
                    assignments.append(ProtectedShift(worker_id=employee, location_id=site, role_id='service',
                                                       coverage_start=begin,coverage_end=begin+HOUR,paid_start=begin,
                                                       paid_end=begin+HOUR,hourly_wage_cents=wage))
            employees.append({'worker_id':employee,'hourly_wage_cents':wage,
                              'eligibility':[{'location_id':name,'role_id':'service'} for name in current_site],
                              'availability':availability,'minimum_paid_shift_minutes':60,
                              'maximum_paid_shift_minutes':60,'maximum_weekly_paid_minutes':420,
                              'outside_plan_paid_minutes':[{'week_start':(START+week*DAY).date(),'outside_plan_paid_minutes':0}
                                                           for week in range(0,days,7)]})
        for day in range(days):
            for quarter in range(4):
                records.append({'location_id':site,'role_id':'service','required_headcount':2,'maximum_headcount':2,
                                'bucket_start':START+day*DAY+timedelta(minutes=quarter*15),
                                'shortage_weight':1,'hourly_cost':24})
    locks = [item for item in assignments if (item.location_id,int(item.worker_id.split('-')[-1]),
                                               (item.coverage_start-START).days) in locked_ids]
    fixed_spend = sum(row.hourly_wage_cents for row in assignments)
    roster = NamedRoster(timezone='Etc/UTC',workweek_start_weekday=0,coverage_policy='required',workers=employees,protected_shifts=locks)
    return pd.DataFrame(records), roster, tuple(assignments), fixed_spend


def measure(people, locations, days):
    t0 = perf_counter()
    requirements, roster, prior, initial_cents = fixture(people,locations,days)
    prep = round((perf_counter()-t0)*1000,3)
    cap, obligation = initial_cents+2500, 51000 # $8.50 remains payable after release.
    outcomes = {}
    old = {(row.worker_id,row.location_id,row.coverage_start,row.coverage_end) for row in prior}
    for policy in ('lowest_wage','minimum_disruption'):
        start = perf_counter()
        result = solve_named(requirements,roster,ShiftConstraints(15,1,1,15),budget_cents=cap,
                             repair_reference=prior if policy=='minimum_disruption' else None,
                             outstanding_wage_cent_minutes=obligation)
        elapsed = round((perf_counter()-start)*1000,3)
        receipt = {'solver_status':result['solver_status'],'elapsed_ms':elapsed}
        if result['solver_status']=='optimal':
            final = {(row.worker_id,row.location_id,row.coverage_start,row.coverage_end)
                     for row in result['shifts'].itertuples(index=False)}
            spend = result['budget']['total_wage_cent_minutes']
            assert spend <= cap*60 and result['uncovered_worker_slots']==0
            assert result['paid_hours']==len(prior)
            receipt.update(changed_assignments=len(old ^ final), paid_hours=result['paid_hours'],
                           retained_assignments=len(old & final), candidates=result['candidate_count'],
                           covered_worker_intervals=locations*days*8,
                           committed_wage_cent_minutes=result['budget']['committed_wage_cent_minutes'],
                           scheduled_wage_cent_minutes=result['labor_cost_sixtieth_cents'],total_wage_cent_minutes=spend)
        outcomes[policy] = receipt
    if outcomes['minimum_disruption']['solver_status']=='optimal':
        assert outcomes['minimum_disruption']['changed_assignments']==2
    return {'employees':people,'sites':locations,'days':days,'requirements':len(requirements),'preparation_ms':prep,
            'hard_cap_cents':cap,'outstanding_wage_cent_minutes':obligation,
            'approved_assignments':len(prior),'protected_assignments':len(roster.protected_shifts),
            'untreated_absence_shortage_worker_intervals':4,'options':outcomes}


def peak_rss_bytes():
    try:
        from resource import RUSAGE_SELF, getrusage
    except ImportError:
        return None
    peak = getrusage(RUSAGE_SELF).ru_maxrss
    return peak if sys.platform=='darwin' else peak*1024


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    cases = [measure(*size) for size in SIZES]
    report = {'fixture':'synthetic 15-minute service grids with one known unavailable worker-shift',
              'runtime':{'os':platform.platform(),'python':platform.python_version(),'scipy':scipy.__version__,
                         'peak_process_rss_bytes':peak_rss_bytes()},'cases':cases}
    text = json.dumps(report,indent=2)
    if args.out:
        args.out.write_text(text+'\n',encoding='utf-8')
    print(text)


if __name__=='__main__':
    main()

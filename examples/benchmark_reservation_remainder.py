"""Evaluate disjoint known and remaining appointment demand on a frozen synthetic holdout."""
from argparse import ArgumentParser
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json
import platform

import numpy as np
import pandas as pd

from examples import benchmark_booking_peaks as prior
from examples.benchmark_forecast_calibration import checksum, residual_bounds


START = pd.Timestamp('2027-01-11')
BORDERS = (0, 56, 70, 98, 126)
PARTITIONS = ('fit', 'select', 'calibrate', 'holdout')
POLICIES = ('calendar', 'additive', 'decomposition', 'protected_remainder')
KEYS = ['location_id', 'bucket_start']
FEATURES = [*KEYS, 'issue_time', 'weekday', 'slot', 'known_bookings']
CAPS = prior.BUDGETS_CENTS


@dataclass(frozen=True)
class Setting:
    name: str
    seed: int
    shift: str


SETTINGS = (
    Setting('stable-a', 152819, 'stable'), Setting('stable-b', 158023, 'stable'),
    Setting('late-a', 162149, 'late_booking'), Setting('late-b', 165903, 'late_booking'),
    Setting('cancel-a', 170399, 'cancellation'), Setting('cancel-b', 178121, 'cancellation'),
)


def generate(setting):
    rng = np.random.Generator(np.random.PCG64(setting.seed))
    rows, bookings = [], []
    for day in range(BORDERS[-1]):
        date = START + pd.Timedelta(days=day)
        weekday = date.day_of_week
        if weekday >= 5:
            continue
        issue = date - pd.Timedelta(days=weekday + 1) + pd.Timedelta(hours=17)
        late = setting.shift == 'late_booking' and day >= BORDERS[-2]
        cancellation = setting.shift == 'cancellation' and day >= BORDERS[-2]
        for slot in range(6):
            starts = date + pd.Timedelta(hours=8, minutes=30 * slot)
            ordinary = rng.poisson((1.0, 2.0, 2.8, 3.1, 2.3, 1.6)[slot] + .15 * weekday)
            group = 5 + rng.poisson(7) if rng.random() < .15 + (.24 if late and slot >= 3 else 0) else 0
            walk_ins = rng.poisson(.7 + (.5 if late and slot >= 3 else 0))
            for kind, count in (('individual', ordinary), ('group', group)):
                is_group = kind == 'group'
                visible = ((.12 if late else .88) if is_group else .74) - .04 * weekday
                for _ in range(count):
                    if rng.random() <= max(.02, visible):
                        created = issue - pd.Timedelta(minutes=int(rng.integers(1, 7 * 24 * 60)))
                    else:
                        available_minutes = int((starts - issue) / pd.Timedelta(minutes=1)) - 5
                        created = issue + pd.Timedelta(minutes=int(rng.integers(1, available_minutes)))
                    chance = (.06 if is_group else .11) + (.27 if cancellation else 0)
                    cancelled = pd.NaT
                    if rng.random() < chance:
                        earliest = max(issue + pd.Timedelta(minutes=1), created) if cancellation else created
                        until = int((starts - earliest) / pd.Timedelta(minutes=1))
                        cancelled = earliest + pd.Timedelta(minutes=int(rng.integers(1, until)))
                    attended = int(pd.isna(cancelled) and rng.random() < (.94 if is_group else .88))
                    bookings.append((setting.name,starts,issue,created,cancelled,attended,kind))
            rows.append((setting.name,starts,issue,weekday,slot,walk_ins))
    grid = pd.DataFrame(rows, columns=[*FEATURES[:-1], 'walk_ins'])
    ledger = pd.DataFrame(bookings, columns=[*KEYS, 'issue_time', 'created_at', 'cancelled_at', 'attended', 'type'])
    ledger['known'] = ledger['created_at'].le(ledger['issue_time']) & (
        ledger['cancelled_at'].isna() | ledger['cancelled_at'].gt(ledger['issue_time']))
    known = ledger.loc[ledger['known']].groupby(KEYS).agg(known_bookings=('attended','size'), known_attended=('attended','sum'))
    remaining = ledger.loc[~ledger['known']].groupby(KEYS)['attended'].sum().rename('later_reservations_attended')
    grid = grid.join(known, on=KEYS).join(remaining,on=KEYS)
    for column in ('known_bookings','known_attended','later_reservations_attended'):
        grid[column] = grid[column].fillna(0).astype(int)
    grid['remaining_arrived'] = grid['later_reservations_attended'] + grid['walk_ins']
    grid['actual_arrivals'] = grid['known_attended'] + grid['remaining_arrived']
    return grid, ledger


def partitions(frame):
    offset = (pd.to_datetime(frame['bucket_start']).dt.normalize() - START).dt.days
    return {label:frame[offset.ge(begin)&offset.lt(end)].reset_index(drop=True)
            for label,begin,end in zip(PARTITIONS,BORDERS,BORDERS[1:])}


def manifest(fixtures):
    paths = (Path(__file__), Path(prior.__file__))
    return {'source_sha256':{path.name:sha256(path.read_bytes()).hexdigest() for path in paths},
            'start':START.date().isoformat(),'partitions_day_offsets':BORDERS,'weekly_caps':CAPS,
            'policies':POLICIES,'wage_cents_per_hour':prior.WAGE_CENTS,'units_per_worker':prior.UNITS_PER_WORKER,
            'cases':{setting.name:{'seed':setting.seed,'held_regime':setting.shift,
                'event_ledger':{label:checksum(frame) for label,frame in partitions(ledger).items()},
                'inputs_and_outcomes':{label:checksum(frame) for label,frame in partitions(grid).items()}}
                for setting,(grid,ledger) in fixtures.items()}}


def lead(table):
    return (table['weekday'] >= 2).astype(int)


def training_parameters(training):
    calendar = prior.season_table(training)
    scoped = training.assign(long_lead=lead(training))
    overall_survival = training['known_attended'].sum() / max(1, training['known_bookings'].sum())
    group = scoped.groupby('long_lead')[['known_bookings','known_attended']].sum()
    survival = (group['known_attended']+12*overall_survival)/(group['known_bookings']+12)
    by_slot = scoped.groupby(['weekday','slot'])['remaining_arrived'].agg(['size','sum'])
    slot_mean = scoped.groupby('slot')['remaining_arrived'].mean()
    typical_visible = training.groupby(['weekday','slot'])['known_bookings'].median()
    return calendar, survival, by_slot, slot_mean, typical_visible


def predict(features, parameters, pseudo, multiplier):
    if list(features.columns) != FEATURES:
        raise ValueError('Pass only booking fields visible at issue time.')
    calendar, survival, by_slot, slot_mean, typical_visible = parameters
    inputs = features.join(by_slot,on=['weekday','slot'],validate='many_to_one')
    survival_rate = lead(inputs).map(survival).to_numpy()
    known = inputs['known_bookings'].to_numpy() * survival_rate
    remainder = ((inputs['sum'] + pseudo * inputs['slot'].map(slot_mean)) / (inputs['size']+pseudo)).to_numpy()
    seasonal = prior.point_forecasts(features,calendar,multiplier)
    return pd.DataFrame({'calendar':seasonal['calendar'], 'additive':seasonal['calendar_plus_bookings'],
                         'decomposition':known+remainder,'expected_known_arrivals':known,'expected_remaining_arrivals':remainder,
                         'low_visibility':features['known_bookings'].to_numpy() <= features.join(typical_visible.rename('baseline'),
                                                                                                  on=['weekday','slot'])['baseline'].to_numpy()})


def train(slices):
    fit, select, calibrate = [slices[stage] for stage in PARTITIONS[:-1]]
    cutoff = START + pd.Timedelta(days=BORDERS[-2])
    if any(frame['bucket_start'].ge(cutoff).any() for frame in (fit,select,calibrate)):
        raise ValueError('Forecast fitting must exclude final outcomes.')
    params = training_parameters(fit)
    calendar = fit.join(params[0],on=['weekday','slot'],validate='many_to_one')
    variation = calendar['known_bookings']-calendar['calendar_bookings']
    slope = float((variation*(calendar['actual_arrivals']-calendar['calendar_arrivals'])).sum()/max(1,variation.pow(2).sum()))
    slope = min(2.,max(0.,slope))
    def mae(column, pseudo, multiplier):
        predictions = predict(select[FEATURES],params,pseudo,multiplier)
        return np.abs(select['actual_arrivals']-predictions[column]).mean()
    pseudo = min((2,8,16),key=lambda value:(mae('decomposition',value,slope),value))
    weight = min((.65,1.),key=lambda value:(mae('additive',pseudo,value*slope),value))*slope
    calibration = predict(calibrate[FEATURES],params,pseudo,weight)
    bounds = {policy:residual_bounds(pd.DataFrame({'residual':calibrate['actual_arrivals']-calibration[policy]}),'pooled')
              for policy in POLICIES[:-1]}
    # At low visible booking counts, retain a separate upper reserve for positive remaining-booking surprises.
    remainder_errors = calibrate['remaining_arrived']-calibration['expected_remaining_arrivals']
    reserve = {group:float(np.quantile(remainder_errors[lead(calibrate).eq(group)],.95,method='higher')) for group in (0,1)}
    seen = pd.concat((fit,select,calibrate))['actual_arrivals']
    peak = int(np.ceil(np.quantile(seen[seen.gt(0)],.85)))
    return params,pseudo,weight,bounds,reserve,peak


def score(setting, grid):
    slices = partitions(grid)
    params,pseudo,weight,bounds,reserve,peak = train(slices)
    held = slices['holdout']
    context = held[FEATURES]
    total = held['actual_arrivals']
    peaks = total.ge(peak)
    forecasts = predict(context,params,pseudo,weight)
    policies, detail = {}, []
    for method in POLICIES:
        component = 'decomposition' if method=='protected_remainder' else method
        lower_shift, upper_shift = bounds[component]
        point = forecasts[component]
        q10, q90 = (point + lower_shift).clip(lower=0),(point+upper_shift).clip(lower=0)
        if method=='protected_remainder':
            guarded = forecasts['expected_known_arrivals']+forecasts['expected_remaining_arrivals']+lead(context).map(reserve)
            q90 = np.where(forecasts['low_visibility'],np.maximum(q90,guarded),q90)
        low, upper = total-point,total-q90
        covered = upper.le(0)
        measures = {'mae':float(low.abs().mean()),'rmse':float(np.sqrt(low.pow(2).mean())),
                    'wape':float(low.abs().sum()/total.sum()),'covered':int(covered.sum()),'peaks_covered':int((covered&peaks).sum()),
                    'pinball_90':float(np.maximum(.9*upper,-.1*upper).mean()),'mean_width':float((q90-q10).mean()), 'budget_outcomes':{}}
        for cap in CAPS:
            values = context.assign(point=point,q10=q10,q90=q90)
            staffed, wages = prior.schedules(values,cap)
            observed = held.merge(values[[*KEYS,'point','q10','q90']],on=KEYS,validate='one_to_one').merge(staffed,on=KEYS,validate='one_to_one')
            gap = (np.ceil(observed['actual_arrivals']/prior.UNITS_PER_WORKER)-observed['scheduled_headcount']).clip(lower=0).astype(int)
            peak_quality = (observed['actual_arrivals']>=peak)
            detail.append(observed.assign(shortage=gap,peak=peak_quality,cap_cents=cap,policy=method))
            measures['budget_outcomes'][str(cap)] = {'modeled_wages':sum(wages)/6000,'weekly_wage_cent_minutes':wages,
                'shortage_worker_intervals':int(gap.sum()),'peak_shortage_worker_intervals':int(gap[peak_quality].sum()),
                'largest_interval_shortage':int(gap.max())}
        policies[method] = measures
    before = pd.concat([slices[name] for name in PARTITIONS[:-1]])
    split_diagnostics = {name:{
        'share_seen_arrivals':float(rows['known_attended'].sum()/rows['actual_arrivals'].sum()),
        'realized_known_survival':float(rows['known_attended'].sum()/rows['known_bookings'].sum()),
        'peak_remaining_mean':float(rows.loc[rows['actual_arrivals'].ge(peak),'remaining_arrived'].mean()),
    } for name,rows in (('training_selection_calibration',before),('holdout',held))}
    fitted = {'remainder_shrinkage':pseudo,'additive_weight':weight,'residual_shifts_by_policy':bounds,
              'reserve_by_lead_group':reserve,'known_survival_by_lead_group':params[1].to_dict()}
    return {'case':setting.name,'regime':setting.shift,'rows':len(held),'peak_threshold':peak,'peaks':int(peaks.sum()),
            'fitted':fitted,'ex_post_diagnostics':split_diagnostics,'policies':policies},pd.concat(detail,ignore_index=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--freeze',action='store_true')
    mode.add_argument('--out',type=Path)
    args = parser.parse_args()
    fixtures = {setting:generate(setting) for setting in SETTINGS}
    frozen = manifest(fixtures)
    if args.freeze:
        args.manifest.write_text(json.dumps(frozen,indent=2)+'\n',encoding='utf-8')
        return
    if json.loads(args.manifest.read_text(encoding='utf-8')) != json.loads(json.dumps(frozen)):
        raise SystemExit('The frozen source or fixture manifest does not match.')
    args.out.mkdir(parents=True,exist_ok=True)
    reports = []
    for setting,(grid,_) in fixtures.items():
        result,detail = score(setting,grid)
        reports.append(result)
        detail.to_csv(args.out/f'{setting.name}-intervals.csv',index=False)
    report = {'runtime':{'python':platform.python_version(),'os':platform.platform(),'numpy':np.__version__,
                        'pandas':pd.__version__},'cases':reports}
    (args.out/'reservation-remainder.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()

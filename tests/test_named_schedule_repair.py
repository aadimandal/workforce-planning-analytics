"""Enumerate small schedules independently of the MILP and its candidate generator."""
from datetime import datetime, timedelta
from itertools import product
from random import Random
from time import perf_counter

import pandas as pd
import pytest

from test_integrated_named_budget import Attendance, FIRST, HALF, MIDNIGHT, SITES, TICK, cell, config, employee
from planning_engine import named
from planning_engine.named import ProtectedShift, solve_named
from staffing_optimizer import ShiftConstraints


CONSTRAINTS = ShiftConstraints(30, .5, .5, 30)
SEEDS = range(9601, 9625)


def identity(item):
    return item.employee, item.site, item.active_start, item.active_start + HALF, item.paid_start, item.paid_end


def solved_identity(row):
    return row.worker_id, row.location_id, row.coverage_start, row.coverage_end, row.shift_start, row.shift_end


def scenario(seed):
    rng = Random(seed)
    slots = [(site, when) for when in (FIRST, MIDNIGHT, MIDNIGHT + HALF) for site in SITES]
    demand = [cell(site, when, need=1 if rng.randrange(4) else 0, cap=1, weight=rng.choice((1, 2, 4)))
              for site, when in slots]
    people = []
    old_shifts, locked = [], []
    choices = []
    for index, worker in enumerate("ABC"):
        allowed = [position for position in range(len(slots)) if rng.randrange(5)]
        spans = [{"location_id": slots[position][0], "start": slots[position][1], "end": slots[position][1] + HALF}
                 for position in allowed]
        wage = rng.randint(1301, 2201)
        used = (5 * rng.randrange(4), 5 * rng.randrange(4))
        people.append(employee(worker, spans=spans, rate=wage, used=used, weekly=rng.choice((55, 70, 100))))
        choices.append({position: Attendance(worker, *slots[position], slots[position][1], slots[position][1] + HALF, wage)
                        for position in allowed})
        # Previous partners worked independently. Refreshed availability can exclude an old assignment.
        first_slot = 2 * index + rng.randrange(2)
        old_wage = wage + rng.randint(50, 101)
        site, stamp = slots[first_slot]
        old = Attendance(worker, site, stamp, stamp, stamp + HALF, old_wage)
        if first_slot in allowed and rng.randrange(4) == 0:
            locked.append(old)
        old_shifts.append(old)
    reserved = sum(item.wages for item in locked)
    costs = [600 * rng.randrange(3), 29_311, 39_599, 59_431, 123_938]
    obligation = rng.choice((0, 1800, 19_441))
    limit = (reserved + rng.choice(costs) + (obligation if rng.randrange(4) else 0)) // 60
    return demand, people, choices, old_shifts, locked, obligation, limit


def oracle(demand, workers, choices, incumbent, locks, strict, repair, obligation, rests=None):
    """Build cell choices independently and track each occupied worker-minute."""
    old = {identity(row) for row in incumbent}
    fixed = {(row.site, row.active_start): row for row in locks}
    elections = []
    for position, row in enumerate(demand):
        slot = row['location_id'], row['bucket_start']
        if slot in fixed:
            elections.append((fixed[slot],))
        else:
            elections.append((None, *(values[position] for values in choices if position in values)))
    for chosen in product(*elections):
        gaps = [row['required_headcount'] if assignment is None else 0 for row, assignment in zip(demand, chosen)]
        if strict and any(gaps):
            continue
        assignments = [assignment for assignment in chosen if assignment is not None]
        used = {worker['worker_id']: set() for worker in workers}
        for item in assignments:
            minutes = item.paid_timestamps
            if used[item.employee] & minutes:
                break
            used[item.employee].update(minutes)
        else:
            if rests is not None:
                invalid = False
                for worker, (rest, external) in rests.items():
                    span = [(item.paid_start,item.paid_end,True) for item in assignments if item.employee == worker]
                    ordered = sorted([*span,*[(start,stop,False) for start,stop in external]])
                    if any(after-before < rest*TICK for (_,before,planned_a),(after,_,planned_b)
                           in zip(ordered,ordered[1:]) if planned_a or planned_b):
                        invalid = True
                if invalid:
                    continue
            valid = True
            for worker in workers:
                for first_week, ledger in enumerate(worker['outside_plan_paid_minutes']):
                    observed = sum((stamp >= MIDNIGHT) == bool(first_week) for stamp in used[worker['worker_id']])
                    if observed + ledger['outside_plan_paid_minutes'] > worker['maximum_weekly_paid_minutes']:
                        valid = False
            if not valid:
                continue
            exact_pay = sum(item.wages for item in assignments)
            movements = {identity(item) for item in assignments}
            short = sum(row['shortage_weight'] * gap for row, gap in zip(demand, gaps))
            changes = len(old ^ movements)
            objective = (short, changes, exact_pay) if repair else (short, exact_pay)
            yield objective, exact_pay + obligation, movements, sum(gaps)


def compare(seed, strict, repair):
    demand, employees, choices, baseline, locked, outstanding, budget = scenario(seed)
    feasible = list(oracle(demand, employees, choices, baseline, locked, strict, repair, outstanding))
    within_budget = [row for row in feasible if row[1] <= budget * 60]
    prior = tuple(ProtectedShift.model_validate(item.commitment()) for item in baseline) if repair else None
    started = perf_counter()
    actual = solve_named(pd.DataFrame(demand), config(employees, commitments=[x.commitment() for x in locked], strict=strict),
                         CONSTRAINTS, budget_cents=budget, repair_reference=prior,
                         outstanding_wage_cent_minutes=outstanding)
    seconds = perf_counter() - started
    if not within_budget:
        assert actual['solver_status'] == 'infeasible', (seed, strict, repair, actual)
        minimum = min((row[1] for row in feasible), default=None)
        assert actual['budget'].get('minimum_wage_cent_minutes') == minimum
        assert 'shifts' not in actual
    else:
        best = min(row[0] for row in within_budget)
        applicable = [(cash, movements, gaps) for objective, cash, movements, gaps in within_budget if objective == best]
        assert actual['solver_status'] == 'optimal', (seed, strict, repair, actual)
        selected = {solved_identity(row) for row in actual['shifts'].itertuples(index=False)}
        assert ({identity(item) for item in locked} <= selected)
        spend = actual['labor_cost_sixtieth_cents'] + outstanding
        assert actual['budget']['total_wage_cent_minutes'] == spend
        assert any((spend, selected, actual['uncovered_worker_slots']) == target for target in applicable)
        if repair:
            previous = {identity(item) for item in baseline}
            assert actual['repair'] == {'reference_assignments':len(previous), 'preserved_assignments':len(previous & selected),
                                        'removed_assignments':len(previous - selected), 'added_assignments':len(selected - previous),
                                        'changed_assignments':len(previous ^ selected)}
            assert actual['total_modeled_wage_cost'] == spend / 6000
    return {'seed':seed, 'policy':'required' if strict else 'minimize_shortages','objective':'repair' if repair else 'lowest_wage',
            'status':actual['solver_status'],'milliseconds':seconds * 1000, 'budget_cents':budget,
            'outstanding_wage_cent_minutes':outstanding, 'budget':actual['budget'], 'repair':actual.get('repair')}


@pytest.mark.parametrize('seed', SEEDS)
@pytest.mark.parametrize('strict', (True, False))
@pytest.mark.parametrize('repair', (True, False))
def test_repair_and_baseline_match_independent_oracle(seed, strict, repair):
    compare(seed, strict, repair)


def test_repair_preserves_exact_assignment_at_higher_wage_and_obligation_consumes_cap():
    requested = [cell('east', FIRST, cap=1),cell('east', MIDNIGHT, cap=1)]
    previous = ProtectedShift.model_validate(Attendance('A','east',FIRST,FIRST,MIDNIGHT,1845).commitment())
    missing = ProtectedShift.model_validate(Attendance('C','east',MIDNIGHT,MIDNIGHT,MIDNIGHT + HALF,1611).commitment())
    people = [employee('A', rate=1801),employee('B', rate=1401)]
    # An independent 60-cent-minute ledger corresponds to one cent; 96,060 + 61 = 96,121 cent-minutes.
    args = (pd.DataFrame(requested),config(people),CONSTRAINTS)
    old = (previous, missing)
    baseline = solve_named(*args,budget_cents=2000,outstanding_wage_cent_minutes=61)
    assert set(baseline['shifts'].worker_id) == {'B'}
    assert baseline['labor_cost_sixtieth_cents'] == 84_060
    repaired = solve_named(*args,budget_cents=2000,repair_reference=old,outstanding_wage_cent_minutes=61)
    assert list(repaired['shifts'].worker_id) == ['A','B']
    assert repaired['labor_cost_sixtieth_cents'] == 96_060
    assert repaired['budget']['total_wage_cent_minutes'] == 96_121
    assert repaired['repair']['preserved_assignments'] == 1 and repaired['repair']['changed_assignments'] == 2
    exact_cap = solve_named(*args,budget_cents=1602,repair_reference=old,outstanding_wage_cent_minutes=61)
    assert exact_cap['repair']['preserved_assignments'] == 0
    assert exact_cap['budget']['total_wage_cent_minutes'] == 84_121


def test_outstanding_wage_only_can_prove_exact_infeasible_cap():
    requirements = pd.DataFrame([cell('east',FIRST,need=0,cap=0)])
    person = employee('A', spans=[])
    blocked = solve_named(requirements,config([person]),CONSTRAINTS,budget_cents=100,
                          repair_reference=(),outstanding_wage_cent_minutes=6001)
    assert blocked['code'] == 'committed_obligations_exceed_cap'
    assert blocked['budget']['minimum_wage_cent_minutes'] == 6001
    assert blocked['budget']['minimum_budget_cents'] == 101
    allowed = solve_named(requirements,config([person]),CONSTRAINTS,budget_cents=101,
                          repair_reference=(),outstanding_wage_cent_minutes=6001)
    assert allowed['repair']['changed_assignments'] == 0
    assert allowed['labor_cost_sixtieth_cents'] == allowed['paid_hours'] == 0
    assert allowed['budget']['total_wage_cent_minutes'] == 6001


def test_shortages_have_priority_over_repair_and_workforce_cannot_be_silently_released():
    expected = pd.DataFrame([cell('east',FIRST,cap=1,weight=1),cell('east',MIDNIGHT,cap=1,weight=3)])
    old = ProtectedShift.model_validate(Attendance('A','east',FIRST,FIRST,MIDNIGHT,1800).commitment())
    person = employee('A',rate=1800,weekly=100)
    changed = solve_named(expected,config([person],strict=False),CONSTRAINTS,budget_cents=900,repair_reference=(old,))
    assert changed['weighted_shortage'] == 1
    assert changed['shifts'].coverage_start.tolist() == [MIDNIGHT]
    locked = solve_named(expected,config([person],commitments=[old],strict=False),CONSTRAINTS,budget_cents=900,repair_reference=(old,))
    assert locked['weighted_shortage'] == 3
    assert locked['shifts'].coverage_start.tolist() == [FIRST]


def test_disruption_timeout_does_not_return_a_feasible_looking_schedule(monkeypatch):
    requirements = pd.DataFrame([cell('east',FIRST,cap=1)])
    baseline = ProtectedShift.model_validate(Attendance('A','east',FIRST,FIRST,MIDNIGHT,1800).commitment())
    original = named.milp
    calls = []

    def interrupt_after_shortage(*args, **kwargs):
        calls.append(True)
        if len(calls) > 1:
            return type('TimedOut',(),{'success':False,'status':1})()
        return original(*args, **kwargs)

    monkeypatch.setattr(named,'milp',interrupt_after_shortage)
    result = solve_named(requirements,config([employee('A')],strict=False),CONSTRAINTS,repair_reference=(baseline,))
    assert len(calls) == 2 and result['solver_status'] == 'solver_limit'
    assert 'shifts' not in result and 'repair' not in result


REST_SEEDS = range(9601, 9613)


def compare_rest(seed, strict):
    demand, workers, choices, baseline, _, obligation, budget = scenario(seed)
    rng = Random(seed + 33_000)
    rests = {}
    for worker in workers:
        identifier = worker['worker_id']
        first_used, second_used = (row['outside_plan_paid_minutes'] for row in worker['outside_plan_paid_minutes'])
        previous, following = FIRST - 45 * TICK, MIDNIGHT + 70 * TICK
        outside = [(previous,previous + first_used * TICK)] if first_used else []
        if second_used:
            outside.append((following,following + second_used * TICK))
        rests[identifier] = rng.choice((0,15,25,45)), outside
    source = config(workers,strict=strict).model_dump()
    source['minimum_rest_by_worker'] = {
        identifier: {'start':FIRST-60*TICK, 'end':MIDNIGHT+2*HALF+60*TICK,'minimum_minutes':rest,
                     'outside_plan_paid_intervals':[{'start':begin,'end':end} for begin,end in periods]}
        for identifier,(rest,periods) in rests.items()
    }
    from planning_engine.named import NamedRoster
    elapsed = perf_counter()
    actual = solve_named(pd.DataFrame(demand),NamedRoster.model_validate(source),CONSTRAINTS,
                         budget_cents=budget,repair_reference=tuple(ProtectedShift.model_validate(item.commitment()) for item in baseline),
                         outstanding_wage_cent_minutes=obligation)
    milliseconds = 1000 * (perf_counter() - elapsed)
    valid = list(oracle(demand,workers,choices,baseline,(),strict,True,obligation,rests))
    feasible = [row for row in valid if row[1] <= 60 * budget]
    if not feasible:
        assert actual['solver_status'] == 'infeasible'
        assert actual['budget'].get('minimum_wage_cent_minutes') == min((row[1] for row in valid),default=None)
    else:
        objective = min(row[0] for row in feasible)
        realized = {solved_identity(row) for row in actual['shifts'].itertuples(index=False)}
        assert actual['solver_status'] == 'optimal'
        assert any((spend, shifts, missing) == (actual['total_wage_cent_minutes'],realized,actual['uncovered_worker_slots'])
                   for triple,spend,shifts,missing in feasible if triple==objective)
    return {'seed':seed,'policy':'required' if strict else 'minimize_shortages','status':actual['solver_status'],
            'milliseconds':milliseconds,'budget':actual['budget'],'repair':actual.get('repair')}


@pytest.mark.parametrize('seed',REST_SEEDS)
@pytest.mark.parametrize('strict',(True, False))
def test_rest_and_repair_match_independent_oracle(seed, strict):
    compare_rest(seed,strict)


def with_rest(people, value, *, commitments=(), depart=FIRST-2*HALF, through=MIDNIGHT+4*HALF, external=(), strict=True):
    from planning_engine.named import NamedRoster
    roster = config(people,commitments=commitments,strict=strict).model_dump()
    roster['minimum_rest_by_worker'] = {'A':{'start':depart,'end':through,'minimum_minutes':value,
                                            'outside_plan_paid_intervals':[{'start':s,'end':e} for s,e in external]}}
    return NamedRoster.model_validate(roster)


def test_rest_uses_paid_endpoints_and_can_preserve_cross_site_exact_boundary():
    req = pd.DataFrame([cell('east',FIRST),cell('west',MIDNIGHT+HALF)])
    person = employee('A',rate=1800)
    fits = solve_named(req,with_rest([person],30),CONSTRAINTS)
    assert set(fits['shifts'].location_id) == set(SITES)
    assert sum(fits['shifts'].paid_minutes) == 60
    broken = solve_named(req,with_rest([person],31),CONSTRAINTS)
    assert broken['code'] == 'workforce_infeasible'
    exact = (Attendance('A','east',FIRST,FIRST,MIDNIGHT,1800).commitment(),
             Attendance('A','west',MIDNIGHT+HALF,MIDNIGHT+HALF,MIDNIGHT+2*HALF,1800).commitment())
    locked = solve_named(req,with_rest([person],31,commitments=exact),CONSTRAINTS)
    assert locked['code'] == 'protected_commitment_conflict'
    assert {row['code'] for row in locked['conflicts']} == {'protected_minimum_rest_conflict'}
    assert {row['location_id'] for row in locked['conflicts']} == set(SITES)


def test_existing_paid_time_not_available_for_assignment_and_rest_conflict_is_typed():
    req = pd.DataFrame([cell('east',FIRST,cap=1)])
    prior = FIRST-45*TICK, FIRST-15*TICK
    worker = employee('A',rate=1800,used=(30,0))
    okay = solve_named(req,with_rest([worker],15,external=(prior,)),CONSTRAINTS)
    assert okay['shifts'].worker_id.tolist() == ['A']
    protected = Attendance('A','east',FIRST,FIRST,MIDNIGHT,1800).commitment()
    blocked = solve_named(req,with_rest([worker],16,commitments=(protected,),external=(prior,)),CONSTRAINTS)
    assert blocked['code'] == 'protected_commitment_conflict'
    assert [row['code'] for row in blocked['conflicts']] == ['protected_rest_conflict_with_outside_plan']
    with pytest.raises(ValueError,match='reviewed window|on both sides'):
        solve_named(req,with_rest([worker],15,depart=FIRST,external=(prior,)),CONSTRAINTS)
    with pytest.raises(ValueError,match='reconcile'):
        solve_named(req,with_rest([worker],15),CONSTRAINTS)


def test_rest_uses_elapsed_time_across_spring_clock_change():
    from planning_engine.named import NamedRoster
    first, second = datetime(2026,3,7,22),datetime(2026,3,8,8)
    req = pd.DataFrame([cell('east',first,cap=1),cell('east',second,cap=1)])
    worker = employee('A',spans=[{'location_id':'east','start':start,'end':start+HALF} for start in (first,second)])
    worker['outside_plan_paid_minutes'] = [{'week_start':'2026-03-02','outside_plan_paid_minutes':0}]
    args = config([worker]).model_dump()
    args['timezone'] = 'America/Indiana/Indianapolis'
    span = {'start':'2026-03-07T12:00','end':'2026-03-08T20:00'}
    args['minimum_rest_by_worker'] = {'A':{**span,'minimum_minutes':510}}
    exactly = solve_named(req,NamedRoster.model_validate(args),CONSTRAINTS)
    assert exactly['solver_status'] == 'optimal' and len(exactly['shifts']) == 2
    args['minimum_rest_by_worker']['A']['minimum_minutes'] = 511
    failure = solve_named(req,NamedRoster.model_validate(args),CONSTRAINTS)
    assert failure['solver_status'] == 'infeasible'


def test_optional_rest_changes_outcome_through_existing_expert_api():
    from fastapi.testclient import TestClient
    from backend.main import app
    from test_approved_planning_execution import approve, checked, prepared, wait_for_job

    with TestClient(app) as client:
        workspace, context, _ = prepared(client)
        approval = approve(client,workspace,context)
        job = checked(client.post('/api/jobs',json={'workspace_id':workspace,'planning_input_id':approval['id']}))
        assert wait_for_job(client,job['id'])['status'] == 'completed'
        source = checked(client.get(f"/api/jobs/{job['id']}/results"))
        rest = {'start':'2026-03-09T07:00','end':'2026-03-09T12:00','minimum_minutes':15,
                'outside_plan_paid_intervals':[{'start':'2026-03-09T07:15','end':'2026-03-09T07:45'}]}
        employee_payload = {'worker_id':'synthetic','eligibility':[{'location_id':'north','role_id':'trainer'}],
                            'availability':[{'location_id':'north','start':'2026-03-09T08:00','end':'2026-03-09T10:00'}],
                            'hourly_wage_cents':2000,'minimum_paid_shift_minutes':120,'maximum_paid_shift_minutes':120,
                            'maximum_weekly_paid_minutes':360,'outside_plan_paid_minutes':[
                            {'week_start':'2026-03-09','outside_plan_paid_minutes':30}]}
        payload = {'experimental':True,'run_id':source['run_id'],'roster':{'timezone':context['timezone'],
                   'workweek_start_weekday':0,'coverage_policy':'minimize_shortages','workers':[employee_payload],
                   'minimum_rest_by_worker':{'synthetic':rest}}}
        endpoint = f'/api/workspaces/{workspace}/named-schedules/preview'
        permitted = checked(client.post(endpoint,json=payload))
        assert permitted['paid_hours'] == 2
        rest['minimum_minutes'] = 16
        blocked = checked(client.post(endpoint,json=payload))
        assert blocked['paid_hours'] == 0

import React, {useEffect, useRef, useState} from 'react';
import {api, base, json} from './studio-api';
import {GuidedStudio} from './guided-studio';
import {VerificationStatus} from './verification-status';

type Employee = {worker_id:string; display_name:string; hourly_wage_cents:number};
type Availability = {kind:string; worker_id:string; location_id?:string; start?:string; end?:string; week_start?:string; outside_plan_paid_minutes?:number};
type Roster = {id:string; version:number; employees:Employee[]};
type Snapshot = {id:string; version:number; roster_id:string; start_date:string; end_date:string; entries:Availability[]};
type Assignment = {id:string; worker_id:string; display_name:string; location_id:string; role_id:string;
  coverage_start:string; coverage_end:string; shift_start:string; shift_end:string; paid_minutes:number; hourly_wage_cents:number; protected:boolean};
type Schedule = {id:string; status:'proposed'|'approved'|'superseded'; source_run_id:string; parent_schedule_id:string|null;
  created_at:string; download_url:string; scope:{start:string;end:string}; budget_cents:number|null; approval?:{protected_assignment_ids:string[]}|null;
  verification_status?:string;verification_binding_valid?:boolean;verification_eligible?:boolean};
type Totals = {wage_cent_minutes:number; paid_minutes:number; uncovered_worker_slots:number; assignments:number};
type Comparison = {matched_dates:string[]; appended_dates:string[]; previous_matched:Totals; current_matched:Totals; appended:Totals;
  previous_only_intervals:number; current_only_intervals:number; removed_assignment_ids:string[]; added_assignment_ids:string[]};
type Plan = {schedule:Schedule; result:{assignments:Assignment[]; estimated_labor_cost:number; total_modeled_wage_cost?:number; outstanding_wage_cent_minutes?:number; paid_hours:number; active_hours:number;
  uncovered_worker_slots:number; comparison?:Comparison}};
type Infeasible = {solver_status:string; reason?:string; budget?:{minimum_budget_cents?:number; additional_budget_cents?:number};
  work_time_conflicts?:{worker_id:string; date:string; period_type:string; outside_paid_minutes:number; limit_paid_minutes:number}[];
  capacity_evidence?:{finding_count:number; findings:{kind:string; location_id?:string; role_ids?:string[]; bucket_start:string;
    required:number; capacity_upper_bound:number; shortfall_lower_bound:number; constraint_groups:string[]}[]};
  diagnosis?:{conclusion:string; conflicting_group?:string; unchanged_constraints?:string; proof?:string}};
type BudgetPoint = {schedule_id:string; limit_cents:number; wage_cent_minutes:number; weighted_shortage:number; uncovered_worker_intervals:number; efficient:boolean};
type Workforce = {roster:Roster|null; availability:Snapshot|null; schedules:Schedule[]};
type SourceRun = {id:string; kind:string; planning_input_id:string|null; scope:{start?:string;end?:string;location?:string;role?:string|null}};
const money = (cents:number) => new Intl.NumberFormat(undefined,{style:'currency',currency:'USD',maximumFractionDigits:4}).format(cents/100);
const dateTime = (timestamp:string) => timestamp.replace('T',' ').slice(0,16);

export function WorkforcePanel({workspace,planningInput,selected,onAsk,onOpenRun}:{workspace:string;planningInput:string|null;selected:string|null;
  onAsk:(id:string)=>void;onOpenRun:(id:string)=>void}) {
  const path = '/api/workspaces/'+encodeURIComponent(workspace)+'/workforce';
  const [data,setData] = useState<Workforce|null>(null);
  const [runs,setRuns] = useState<SourceRun[]>([]);
  const [runId,setRunId] = useState('');
  const [parent,setParent] = useState('');
  const [plan,setPlan] = useState<Plan|null>(null);
  const [protection,setProtection] = useState<string[]>([]);
  const [failure,setFailure] = useState<Infeasible|null>(null);
  const [alternatives,setAlternatives] = useState<BudgetPoint[]|null>(null);
  const [disruption,setDisruption] = useState(false);
  const disruptionPanel = useRef<HTMLDivElement>(null);
  const [busy,setBusy] = useState('');
  const [error,setError] = useState('');

  function refresh(signal?:AbortSignal) {
    return Promise.all([api<Workforce>(path,{signal}),api<{runs:SourceRun[]}>('/api/workspaces/'+workspace+'/runs',{signal})])
      .then(([snapshot,response])=>{setData(snapshot);setRuns(response.runs.filter(run=>(run.kind==='basic'||run.kind==='adaptive')
        && run.planning_input_id===planningInput && !run.scope.role))});
  }
  useEffect(()=>{
    const abort = new AbortController();
    refresh(abort.signal).catch(reason=>{if(!abort.signal.aborted) setError(reason.message)});
    return ()=>abort.abort();
  },[path,planningInput]);
  useEffect(()=>{
    if(!selected) return;
    const abort = new AbortController();
    api<Plan>(path+'/schedules/'+selected,{signal:abort.signal}).then(open)
      .catch(reason=>{if(!abort.signal.aborted) setError(reason.message)});
    return ()=>abort.abort();
  },[path,selected]);
  useEffect(()=>{if(disruption)disruptionPanel.current?.focus()},[disruption]);

  async function handle(label:string, action:()=>Promise<void>) {
    setBusy(label);setError('');setFailure(null);
    try {await action()} catch(reason) {setError(reason instanceof Error?reason.message:'The workforce request failed.')}
    finally {setBusy('')}
  }
  async function upload(event:React.FormEvent<HTMLFormElement>, kind:'rosters'|'availability') {
    event.preventDefault();
    const form = event.currentTarget;
    const body = new FormData(form);
    if(!body.get('sheet')) body.delete('sheet');
    if(kind==='availability'&&data?.roster) body.set('roster_id',data.roster.id);
    await handle('Validating and importing',async()=>{await api(path+'/'+kind+'/import',{method:'POST',body});await refresh();form.reset()});
  }
  function open(result:Plan) {
    setPlan(result);
    setDisruption(false);
    setAlternatives(null);
    setProtection(result.schedule.approval?.protected_assignment_ids??result.result.assignments.filter(shift=>shift.protected).map(shift=>shift.id));
  }
  async function propose(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!data?.roster||!data.availability||!runId) return;
    const form = new FormData(event.currentTarget);
    const amount = String(form.get('budget')??'').trim();
    if(amount&&!/^\d+(?:\.\d{1,2})?$/.test(amount)){setError('Enter a nonnegative wage budget with at most two decimal places.');return}
    const [whole, fraction=''] = amount.split('.');
    const budget = amount?Number(whole)*100+Number(fraction.padEnd(2,'0')):null;
    if(budget!==null&&!Number.isSafeInteger(budget)){setError('Enter a smaller wage budget.');return}
    await handle('Calculating employee assignments',async()=>{
      const result = await api<Plan|Infeasible>(path+'/schedules',json({source_run_id:runId,roster_id:data.roster!.id,
        availability_id:data.availability!.id,parent_schedule_id:parent||null,budget_cents:budget,coverage_policy:form.get('coverage')}));
      if(!('schedule' in result)){setFailure(result);return}
      open(result);await refresh();
    });
  }
  async function approve() {
    if(!plan?.schedule) return;
    const id = plan.schedule.id;
    await handle('Approving reviewed assignments',async()=>{
      open(await api<Plan>(path+'/schedules/'+id+'/approval',json({protected_assignment_ids:protection})));await refresh();
    });
  }
  const shifts = plan?.result.assignments ?? [];
  const comparison = plan?.result.comparison;
  const approved = data?.schedules.filter(item=>item.status==='approved') ?? [];
  const source = runs.find(run=>run.id===runId);
  const employees = data?.roster?.employees??[];
  const rosterNames = new Map(employees.map(employee=>[employee.worker_id,employee.display_name]));

  return <div className="workforce-form">
    {busy&&<p role="status">{busy}…</p>}
    {error&&<p role="alert" className="error">{error}</p>}
    <section className="review-box" aria-labelledby="workforce-sources"><h2 id="workforce-sources">Roster and availability</h2>
      <p>Changed imports save a new version. Existing approvals keep the roster and availability used to calculate them.</p>
      <form onSubmit={event=>void upload(event,'rosters')}>
        <fieldset disabled={!!busy}><legend>Import employee roster</legend>
          <div className="fields"><label>Roster CSV or XLSX <input type="file" name="file" accept=".csv,.xlsx" required/></label>
            <label>Business timezone <input name="timezone" placeholder="America/Indiana/Indianapolis" required/></label>
            <label>Payroll week starts <select name="workweek_start_weekday" defaultValue="0">{['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'].map((day,i)=><option key={day} value={i}>{day}</option>)}</select></label>
            <label>XLSX sheet name <input name="sheet" placeholder="Required for multiple worksheets"/></label></div>
          <div className="actions"><button type="submit">Import roster</button> <a href={base+path+'/templates/roster'}>Download roster template</a></div>
        </fieldset>
      </form>
      {data?.roster&&<details><summary>Roster version {data.roster.version} · {employees.length} employees</summary>
        <ul>{employees.map(employee=><li key={employee.worker_id}>{employee.display_name} · {money(employee.hourly_wage_cents)} per hour</li>)}</ul></details>}
      <form onSubmit={event=>void upload(event,'availability')}>
        <fieldset disabled={!!busy||!data?.roster}><legend>Import availability</legend>
          <div className="fields"><label>Availability CSV or XLSX <input type="file" name="file" accept=".csv,.xlsx" required/></label>
            <label>First operating date <input type="date" name="start_date" required/></label>
            <label>Last operating date <input type="date" name="end_date" required/></label>
            <label>XLSX sheet name <input name="sheet" placeholder="Required for multiple worksheets"/></label></div>
          <div className="actions"><button type="submit">Import availability</button> <a href={base+path+'/templates/availability'}>Download availability template</a></div>
        </fieldset>
      </form>
      {data?.availability&&<details><summary>Availability version {data.availability.version} · {data.availability.start_date} to {data.availability.end_date}</summary>
        <div className="table" tabIndex={0} aria-label="Availability entries"><table><thead><tr><th scope="col">Employee</th><th scope="col">Type</th><th scope="col">Location</th><th scope="col">Window or outside-plan hours</th></tr></thead>
        <tbody>{data.availability.entries.map((entry,i)=><tr key={i}><td>{rosterNames.get(entry.worker_id)||entry.worker_id}</td><td>{entry.kind.replaceAll('_',' ')}</td><td>{entry.location_id||'—'}</td>
          <td>{entry.start&&entry.end?dateTime(entry.start)+' – '+dateTime(entry.end):`${entry.week_start||''} · ${(entry.outside_plan_paid_minutes??0)/60} h`}</td></tr>)}</tbody></table></div>
      </details>}
    </section>

    <section className="review-box" aria-labelledby="workforce-propose"><h2 id="workforce-propose">Propose employee assignments</h2>
      <p>A saved staffing plan supplies required coverage. This step assigns available employees and reports remaining gaps.</p>
      {!planningInput&&<p>Approve a planning input in Data library before assigning employees.</p>}
      <form onSubmit={propose}><fieldset disabled={!!busy||!planningInput||!data?.roster||!data.availability}>
        <legend>Review scope and coverage</legend>
        <div className="fields"><label>Required staffing plan <select value={runId} onChange={event=>setRunId(event.target.value)} required>
          <option value="">Choose a saved plan</option>{runs.map(run=><option key={run.id} value={run.id}>{run.scope.start} to {run.scope.end} · {run.scope.location||'All locations'}</option>)}</select></label>
          <label>Revise an approved roster <select value={parent} onChange={event=>setParent(event.target.value)}><option value="">New roster schedule</option>
            {approved.map(item=><option key={item.id} value={item.id}>{item.scope.start} to {item.scope.end} · approved {dateTime(item.created_at)}</option>)}</select></label>
          <label>Optional hard wage cap in USD <input name="budget" inputMode="decimal" placeholder="No cap"/></label>
          <label>Coverage policy <select name="coverage" defaultValue="required"><option value="required">Require full coverage</option>
            <option value="minimize_shortages">Explicitly allow shortages</option></select></label></div>
        {source&&<p>Assignments use the selected plan’s calendar and approved demand.</p>}
        <button className="primary" type="submit" disabled={!runId}>Calculate proposed roster</button>
      </fieldset></form>
      {failure&&<div role="alert"><p>{failure.reason||'No verified employee schedule is available for these inputs.'}</p>
        {failure.diagnosis?.conclusion==='undetermined'&&<p>Feasibility remains undetermined.</p>}
        {failure.diagnosis?.conflicting_group&&failure.diagnosis.conflicting_group!==failure.reason&&<p>{failure.diagnosis.conflicting_group}</p>}
        {failure.diagnosis?.unchanged_constraints&&<p>Held fixed in the test · {failure.diagnosis.unchanged_constraints}.</p>}
        {failure.diagnosis?.proof&&<p>{failure.diagnosis.proof}</p>}
        {failure.capacity_evidence?.findings.length ? <details>
          <summary>Review staffing limits for {failure.capacity_evidence.finding_count} coverage checks</summary>
          <ul>{failure.capacity_evidence.findings.map((finding,index)=><li key={index}>
            {dateTime(finding.bucket_start)} · {finding.location_id??'Simultaneous locations or roles'}
            {finding.role_ids?.length ? ' · '+finding.role_ids.join(', ') : ''} ·
            {finding.required} required and at most {finding.capacity_upper_bound} assignable.
            {' '+finding.constraint_groups.map(group=>group.replaceAll('_',' ')).join(', ')}.
          </li>)}</ul>
        </details> : null}
        {failure.work_time_conflicts?.length ? <ul>{failure.work_time_conflicts.slice(0,20).map(item=><li key={item.worker_id+item.date}>
          {rosterNames.get(item.worker_id)??item.worker_id} · {item.period_type} starting {item.date} ·
          {item.outside_paid_minutes} outside-plan paid minutes against a {item.limit_paid_minutes}-minute limit.
        </li>)}</ul> : null}
        {failure.budget?.minimum_budget_cents!==undefined&&<p>Minimum feasible budget {money(failure.budget.minimum_budget_cents)}.</p>}
        {failure.budget?.additional_budget_cents!==undefined&&<p>Additional budget needed {money(failure.budget.additional_budget_cents)}.</p>}</div>}
    </section>

    {!!data?.schedules.length&&<section className="review-box"><h2>Saved roster schedules</h2>
      <ul>{data.schedules.map(item=><li key={item.id}><button type="button" disabled={!!busy} onClick={()=>void handle('Opening schedule',async()=>open(await api<Plan>(path+'/schedules/'+item.id)))}>
        {item.status} · {item.scope.start} to {item.scope.end}</button></li>)}</ul>
    </section>}
    {plan?.schedule&&<section className="review-box" aria-labelledby="workforce-review"><h2 id="workforce-review">Employee schedule</h2>
      <p role="status">Status · {plan.schedule.status} · {plan.schedule.scope.start} to {plan.schedule.scope.end}</p>
      <VerificationStatus value={plan.schedule.verification_binding_valid&&plan.schedule.verification_status?{
        outcome:plan.schedule.verification_status,eligible_for_approval:plan.schedule.verification_eligible===true}:undefined}/>
      <dl className="workforce-summary"><div><dt>Modeled wages</dt><dd>{money(plan.result.estimated_labor_cost*100)}</dd></div>
        <div><dt>Active hours</dt><dd>{plan.result.active_hours.toLocaleString()}</dd></div>
        <div><dt>Paid hours</dt><dd>{plan.result.paid_hours.toLocaleString()}</dd></div>
        <div><dt>Uncovered worker-intervals</dt><dd>{plan.result.uncovered_worker_slots}</dd></div></dl>
      {plan.result.outstanding_wage_cent_minutes!==undefined&&<p>Total modeled wages {money((plan.result.total_modeled_wage_cost??plan.result.estimated_labor_cost)*100)}, including {money(plan.result.outstanding_wage_cent_minutes/60)} in cancellation pay.</p>}
      {plan.schedule.status==='approved'&&<div className="actions">
        <button type="button" className="primary" disabled={!!busy||disruption} onClick={()=>setDisruption(true)}>Report employee absences</button>
      </div>}
      {shifts.length?<div className="table workforce-assignments" tabIndex={0} aria-label="Employee assignments"><table><thead><tr>
        <th scope="col">Employee</th><th scope="col">Location</th><th scope="col">Role</th><th scope="col">Active shift</th>
        <th scope="col">Paid interval</th><th scope="col">Protect</th></tr></thead><tbody>{shifts.map((shift,i)=>{
          const key = shift.id;
          const checked = !!shift.protected||protection.includes(key);
          return <tr key={key}><td>{shift.display_name}</td><td>{shift.location_id}</td><td>{shift.role_id}</td>
            <td>{dateTime(shift.coverage_start)} – {dateTime(shift.coverage_end)}</td><td>{dateTime(shift.shift_start)} – {dateTime(shift.shift_end)}</td>
            <td><input aria-label={'Protect assignment '+(i+1)} type="checkbox" checked={checked} disabled={!!busy||shift.protected||plan.schedule.status!=='proposed'}
              onChange={event=>setProtection(previous=>event.target.checked?[...previous,key]:previous.filter(id=>id!==key))}/></td></tr>;
        })}</tbody></table></div>:<p>This proposal contains no assignments.</p>}
      <div className="actions"><a className="button" href={base+plan.schedule.download_url}>Download roster workbook</a>
        <button type="button" onClick={()=>onAsk(plan.schedule.id)} disabled={!!busy}>Ask about this roster</button>
        {plan.schedule.budget_cents!==null&&<button type="button" disabled={!!busy} onClick={()=>void handle('Reading comparable budget proposals',async()=>{
          const comparison = await api<{points:BudgetPoint[]}>(path+'/schedules/'+plan.schedule.id+'/budget-alternatives');
          setAlternatives(comparison.points);
        })}>Compare tested budgets</button>}
        {plan.schedule.status==='proposed'&&<button className="primary" type="button" disabled={!!busy||plan.schedule.verification_eligible!==true} onClick={()=>void approve()}>Approve reviewed roster</button>}</div>
      {comparison&&<details><summary>Compare with the prior roster</summary>
        <p>{comparison.matched_dates.length} matched dates and {comparison.appended_dates.length} appended dates. The matching dates have {comparison.removed_assignment_ids.length} removed and {comparison.added_assignment_ids.length} new assignments.</p>
        {(comparison.previous_only_intervals>0||comparison.current_only_intervals>0)&&<p>Opening intervals changed. Shortages are compared only on shared intervals.</p>}
        <div className="table" tabIndex={0}><table><thead><tr><th>Period</th><th>Modeled wages</th><th>Paid hours</th><th>Uncovered worker-intervals</th></tr></thead><tbody>
          {([['Previous matching dates',comparison.previous_matched],['Revised matching dates',comparison.current_matched],['Appended dates',comparison.appended]] as const).map(([period,totals])=>
            <tr key={period}><th scope="row">{period}</th><td>{money(totals.wage_cent_minutes/60)}</td><td>{(totals.paid_minutes/60).toLocaleString()}</td><td>{totals.uncovered_worker_slots}</td></tr>)}
        </tbody></table></div></details>}
      {alternatives&&<section aria-label="Named budget alternatives"><h3>Named budget alternatives</h3>
        {alternatives.length?<div className="table" tabIndex={0}><table><thead><tr><th>Hard cap</th><th>Modeled wages</th><th>Uncovered worker-intervals</th><th>Weighted shortage</th><th>Comparison</th></tr></thead>
          <tbody>{alternatives.map(point=><tr key={point.schedule_id}><td>{money(point.limit_cents)}</td><td>{money(point.wage_cent_minutes/60)}</td><td>{point.uncovered_worker_intervals}</td>
            <td>{point.weighted_shortage}</td><td>{point.efficient?'Efficient':'Dominated'}</td></tr>)}</tbody></table></div>:<p>Calculate a proposal with a hard cap to compare tested budgets.</p>}
      </section>}
    </section>}
    {disruption&&plan?.schedule.status==='approved'&&<div ref={disruptionPanel} tabIndex={-1}>
      <GuidedStudio workspace={workspace} starting={{kind:'absence',source_id:plan.schedule.id}}
        onClose={()=>setDisruption(false)} onOpenRun={onOpenRun}
        onRoster={id=>{if(id)void handle('Opening repair',async()=>{
          open(await api<Plan>(path+'/schedules/'+id));
          await refresh();
        })}}/>
    </div>}
  </div>;
}

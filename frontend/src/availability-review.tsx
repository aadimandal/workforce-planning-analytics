import React, {useEffect, useState} from 'react';
import {api, json} from './studio-api';

type Period = {start:string;end:string;location_id?:string|null};
type Assignment = {id:string;display_name:string;location_id:string;role_id:string;coverage_start:string;coverage_end:string;shift_start:string;shift_end:string};
type Commitment = {id?:string;assignment_id?:string;location_id:string;role_id:string;coverage_start:string;coverage_end:string;paid_start:string;paid_end:string};
type Change = Period & {employee_name:string;operation:'unavailable'|'available'|'weekends_only'};
type ResolvedChange = Omit<Change,'employee_name'> & {worker_id:string;display_name:string;timezone:string};
type WindowsImpact = {current_availability:Period[];proposed_availability:Period[]};
type CoverageRisk = {kind:'role'|'fixed';location_id:string;role_id?:string;eligible_roles?:string[];bucket_start:string;additional_shortage_headcount:number};
export type AvailabilityAction = {mode:'availability';parent_schedule_id:string;review_id?:string;change?:Change;
  candidates?:{worker_id:string;display_name:string}[]};
type Review = {id:string;status:'proposed'|'approved';review_fingerprint:string;parent_schedule_id:string;roster_id:string;
  source_run_id?:string;
  impact:{affected_assignments:Assignment[];
    protected_commitments:Commitment[];coverage_risk:CoverageRisk[];protected_wages_cent_minutes:number;parent_budget_cents:number|null;
    parent_coverage_policy:'required'|'minimize_shortages'};
  approval?:{availability_id:string};latest_release?:Release|null;
  release_choices?:{id:string;status:string;reason:string;commitment_count:number;outstanding_wage_cent_minutes:number}[]} &
  ({change:ResolvedChange;changes?:never;impact:WindowsImpact} |
   {change?:never;changes:ResolvedChange[];impact:{availability_by_worker:Record<string,WindowsImpact>}});
type Release = {id:string;status:'proposed'|'approved'|'applied'|'superseded';review_fingerprint:string;outstanding_wage_cent_minutes:number;
  revision?:{schedule_id:string}};
type Repair = {schedule?:{id:string};result?:{estimated_labor_cost:number;total_modeled_wage_cost?:number;outstanding_wage_cent_minutes?:number;
  uncovered_worker_slots:number;decision_verification?:{remaining_wage_cent_minutes:number|null;verified_protected:number};
  repair?:{preserved_assignments:number;changed_assignments:number;employees_with_assignment_changes?:number;
    changed_shift_minutes?:number;additional_modeled_wages_cent_minutes?:number}};
  reason?:string;budget?:{minimum_budget_cents?:number;additional_budget_cents?:number}};
type FrontierPoint = {kind:'minimum_wages'|'minimum_disruption'|'wage_allowance'|'assignment_edit_limit'|
  'minimum_affected_employees'|'affected_employee_limit'|'retained_assignment_minimum'; solver_status:string;
  allowance_percent:number|null; maximum_assignment_edits:number|null; wage_cap_cent_minutes:number|null; wage_cent_minutes?:number;
  maximum_affected_employees?:number;minimum_retained_assignments?:number;assignment_edits?:number;
  affected_employees?:number;changed_shift_minutes?:number;preserved_assignments?:number;additional_wage_cent_minutes?:number|null;
  uncovered_worker_intervals?:number; reason?:string; minimum_wage_cent_minutes?:number;minimum_wage_witness_reconciled?:boolean};
type Frontier = {points:FrontierPoint[];hard_budget_cents:number|null;approved_parent_budget_cents:number|null;
  protected_assignments:number;outstanding_wage_cent_minutes:number};
const when = (value:string) => value.replace('T',' ').slice(0,16);
const money = (value:number) => new Intl.NumberFormat(undefined,{style:'currency',currency:'USD',maximumFractionDigits:4}).format(value);
const label = {unavailable:'Unavailable',available:'Additional availability',weekends_only:'Weekends only'};

function wages(value:string) {
  if(!/^\d+(?:\.\d{1,2})?$/.test(value)) throw new Error('Enter a nonnegative dollar amount with up to two decimal places.');
  const [amount, fraction=''] = value.split('.');
  const cents = Number(amount)*100+Number(fraction.padEnd(2,'0'));
  if(!Number.isSafeInteger(cents)) throw new Error('Enter a smaller dollar amount.');
  return cents;
}

function frontierLabel(point:FrontierPoint) {
  if(point.kind==='minimum_wages') return 'Lowest wages';
  if(point.kind==='minimum_disruption') return 'Fewest changes';
  if(point.kind==='minimum_affected_employees') return 'Fewest affected employees';
  if(point.kind==='affected_employee_limit') return `Lowest wages affecting at most ${point.maximum_affected_employees} employees`;
  if(point.kind==='retained_assignment_minimum') return `Lowest wages preserving at least ${point.minimum_retained_assignments} assignments`;
  if(point.kind==='wage_allowance') return `Fewest changes with up to ${point.allowance_percent}% more wages`;
  return `Lowest wages with at most ${point.maximum_assignment_edits} ${point.maximum_assignment_edits===1?'change':'changes'}`;
}

function RepairTradeoffs({comparison}:{comparison:Frontier}) {
  return <section aria-label="Repair trade-offs"><h4>Repair trade-offs</h4>
    <p>This comparison leaves the approved roster unchanged. Every verified result keeps full required coverage and {comparison.protected_assignments} protected assignments.</p>
    {comparison.hard_budget_cents!==null&&comparison.hard_budget_cents!==comparison.approved_parent_budget_cents&&
      <p>This comparison uses a separate wage cap of {money(comparison.hard_budget_cents/100)}.</p>}
    {comparison.outstanding_wage_cent_minutes>0&&<p>All wages include {money(comparison.outstanding_wage_cent_minutes/6000)} in confirmed cancellation pay.</p>}
    <div className="table" tabIndex={0}><table><thead><tr><th scope="col">Scenario</th><th scope="col">Wage cap</th><th scope="col">Modeled wages</th>
      <th scope="col">Extra vs lowest wages</th><th scope="col">Employees affected</th><th scope="col">Assignment edits</th>
      <th scope="col">Changed paid hours</th><th scope="col">Assignments preserved</th><th scope="col">Coverage and status</th></tr></thead><tbody>
      {comparison.points.map(point=><tr key={point.kind+String(point.allowance_percent)}><th scope="row">{frontierLabel(point)}</th>
        <td>{point.wage_cap_cent_minutes===null?'No cap':money(point.wage_cap_cent_minutes/6000)}</td>
        {point.wage_cent_minutes!==undefined?
          <><td>{money(point.wage_cent_minutes/6000)}</td>
            <td>{point.additional_wage_cent_minutes==null?'—':money(point.additional_wage_cent_minutes/6000)}</td>
            <td>{point.affected_employees??'—'}</td><td>{point.assignment_edits}</td>
            <td>{point.changed_shift_minutes==null?'—':(point.changed_shift_minutes/60).toLocaleString(undefined,{maximumFractionDigits:2})}</td>
            <td>{point.preserved_assignments??'—'}</td>
            <td>{point.uncovered_worker_intervals===0?'Full coverage':String(point.uncovered_worker_intervals)+' uncovered worker-intervals'}
              {' · '}{point.solver_status==='optimal'?'Proved optimum':point.solver_status.replaceAll('_',' ')}</td></>:
          <td colSpan={7}>{point.reason??'A verified result is unavailable.'}{point.minimum_wage_cent_minutes!==undefined&&
            <> Minimum feasible wages {money(point.minimum_wage_cent_minutes/6000)}.
              {point.minimum_wage_witness_reconciled&&' The schedule at this amount was independently reconciled.'}</>}</td>}</tr>)}
    </tbody></table></div>
    <p>Moving one employee from an assignment to another can count as a removal and an addition. Each employee is counted once in the affected total. Changed paid hours count the time each employee is paid in only one of the two schedules. Percentage allowances use the lowest verified wages and respect the comparison cap.</p>
  </section>;
}

function Windows({periods}:{periods:Period[]}) {
  return periods.length?<ul>{periods.map((item,index)=><li key={index}>{when(item.start)} to {when(item.end)}{item.location_id&&` · ${item.location_id}`}</li>)}</ul>:<p>No available hours in this period.</p>;
}

function wholeLimit(form:FormData,key:string,maximum:number,label:string){
  const raw=String(form.get(key)??'').trim();
  if(raw==='')return null;
  if(!/^\d+$/.test(raw)||!Number.isSafeInteger(Number(raw))||Number(raw)>maximum)throw new Error(`Enter a whole number from zero to ${maximum} for ${label}.`);
  return Number(raw);
}

function ChangeWindows({change,impact}:{change:ResolvedChange;impact:WindowsImpact}) {
  return <div>
    <h3>{label[change.operation]} · {change.display_name}</h3>
    <p>{when(change.start)} to {when(change.end)} · {change.timezone}{change.location_id&&' · '+change.location_id}</p>
    <div className="availability-windows"><div><h4>Current availability</h4><Windows periods={impact.current_availability}/></div>
      <div><h4>Proposed availability</h4><Windows periods={impact.proposed_availability}/></div></div>
  </div>;
}

export function AvailabilityReview({workspace,action,onRoster}:{workspace:string;action:AvailabilityAction;onRoster:(id?:string)=>void}) {
  const base = '/api/workspaces/'+encodeURIComponent(workspace)+'/workforce';
  const path = base+'/availability-changes';
  const releases = base+'/commitment-releases';
  const [review,setReview] = useState<Review|null>(null);
  const [release,setRelease] = useState<Release|null>(null);
  const [repair,setRepair] = useState<Repair|null>(null);
  const [frontier,setFrontier] = useState<Frontier|null>(null);
  const [budget,setBudget] = useState('');
  const [worker,setWorker] = useState('');
  const [releaseChoice,setReleaseChoice] = useState('');
  const [busy,setBusy] = useState('');
  const [error,setError] = useState('');
  const repairFloor = repair?.budget?.minimum_budget_cents;
  useEffect(()=>{
    if(!action.review_id) return;
    const abort = new AbortController();
    api<Review>(path+'/'+action.review_id,{signal:abort.signal}).then(value=>{setReview(value);setRelease(value.latest_release??null)})
      .catch(reason=>{if(!abort.signal.aborted)setError(reason.message)});
    return ()=>abort.abort();
  },[path,action.review_id]);

  async function perform(task:string,run:()=>Promise<void>) {
    setError('');setBusy(task);
    try {await run()} catch(reason){setError(reason instanceof Error?reason.message:'The request failed.')}
    finally {setBusy('')}
  }
  function clearRepairResults() {
    setRepair(null);
    setFrontier(null);
  }
  function changeBudget(value:string) {
    setBudget(value);
    clearRepairResults();
  }
  async function chooseEmployee(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!worker||!action.change) return;
    const {employee_name:_,...change} = action.change;
    await perform('Checking availability',async()=>setReview(await api<Review>(path,json({parent_schedule_id:action.parent_schedule_id,worker_id:worker,...change}))));
  }
  async function authorizeChange() {
    if(!review) return;
    await perform('Confirming availability',async()=>setReview(await api<Review>(path+'/'+review.id+'/approval',json({reviewed_fingerprint:review.review_fingerprint}))));
  }
  async function proposeRelease(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!review) return;
    const form = new FormData(event.currentTarget);
    await perform('Checking selected commitments',async()=>{
      const assignments = form.getAll('commitments').map(id=>({assignment_id:id,cancellation_pay_cents:wages(String(form.get('pay-'+id)??'').trim())}));
      if(!assignments.length) throw new Error('Select at least one protected assignment.');
      setRelease(await api<Release>(releases,json({availability_change_id:review.id,reason:form.get('reason'),assignments})));
    });
  }
  async function authorizeRelease() {
    if(!release) return;
    await perform('Authorizing selected releases',async()=>setRelease(await api<Release>(releases+'/'+release.id+'/approval',json({reviewed_fingerprint:release.review_fingerprint}))));
  }
  async function calculate(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if(!review?.approval) return;
    const compare = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'frontier';
    const form = new FormData(event.currentTarget);
    await perform(compare?'Calculating repair trade-offs':'Calculating a repair proposal',async()=>{
      const cap = String(form.get('budget')??'').trim();
      const employees=wholeLimit(form,'employee-limit',80,'affected employees');
      const retained=wholeLimit(form,'retained-minimum',12000,'retained assignments');
      if(compare){
        setFrontier(null);
        setFrontier(await api<Frontier>(base+'/repair-frontier',json({availability_change_id:review.id,release_id:release?.id??null,
          budget_cents:cap?wages(cap):null,maximum_assignment_edits:wholeLimit(form,'edit-limit',24000,'assignment changes'),
          include_stability:true,maximum_affected_employees:employees,minimum_retained_assignments:retained})));
        return;
      }
      const parent = await api<{schedule:{source_run_id:string;coverage_policy:string;budget_cents:number|null}}>(base+'/schedules/'+review.parent_schedule_id);
      setRepair(await api<Repair>(base+'/schedules',json({source_run_id:parent.schedule.source_run_id,parent_schedule_id:review.parent_schedule_id,
        roster_id:review.roster_id,availability_id:review.approval!.availability_id,availability_change_id:review.id,
        release_id:release?.id??null,repair_objective:form.get('objective'),coverage_policy:parent.schedule.coverage_policy,
        maximum_affected_employees:employees,minimum_retained_assignments:retained,
        budget_cents:cap?wages(cap):parent.schedule.budget_cents})));
    });
  }

  return <section className="review-box availability-review" aria-label="Availability change review">
    {error&&<p role="alert" className="error">{error}</p>}{busy&&<p role="status">{busy}…</p>}
    {!review&&action.candidates&&<form onSubmit={event=>void chooseEmployee(event)}>
      <label>Employee <select required value={worker} onChange={event=>setWorker(event.target.value)}><option value="">Choose an employee</option>
        {action.candidates.map(item=><option value={item.worker_id} key={item.worker_id}>{item.display_name} · {item.worker_id}</option>)}</select></label>
      <button disabled={!worker||!!busy}>Review availability change</button>
    </form>}
    {review&&<>
      {review.changes ? <><h3>Review changes for {review.changes.length} employees</h3>
        {review.changes.map(change=><ChangeWindows key={change.worker_id} change={change} impact={review.impact.availability_by_worker[change.worker_id]}/>)}</> :
        <ChangeWindows change={review.change} impact={review.impact}/>}
      <p>{review.impact.affected_assignments.length} affected assignments · {review.impact.protected_commitments.length} protected</p>
      {!!review.impact.affected_assignments.length&&<details><summary>See affected assignments and paid intervals</summary><ul>
        {review.impact.affected_assignments.map(item=><li key={item.id}>{item.display_name} · {item.location_id} · {item.role_id} · {when(item.shift_start)} to {when(item.shift_end)}</li>)}</ul></details>}
      {!!review.impact.coverage_risk.length&&<details><summary>{review.impact.coverage_risk.length} coverage checks at risk before repair</summary><ul>
        {review.impact.coverage_risk.map((item,index)=><li key={index}>{when(item.bucket_start)} · {item.location_id} · {item.role_id??item.eligible_roles?.join(', ')} · {item.additional_shortage_headcount} missing</li>)}</ul>
        <p>Role and fixed coverage checks can refer to the same worker-interval.</p></details>}
      {review.impact.parent_budget_cents!==null&&<p>Approved wage cap {money(review.impact.parent_budget_cents/100)}.</p>}
      {!!review.impact.protected_commitments.length&&<p>{money(review.impact.protected_wages_cent_minutes/6000)} in original protected wages. Availability approval preserves those commitments.</p>}
      {review.status==='proposed'?<button type="button" disabled={!!busy} onClick={()=>void authorizeChange()}>Confirm availability change</button>:<p role="status">Availability confirmed</p>}
      {review.status==='approved'&&!!review.release_choices?.length&& !release&&<form onSubmit={event=>{
        event.preventDefault();void perform('Opening selected release',async()=>setRelease(await api<Release>(releases+'/'+releaseChoice)));
      }}><label>Recorded release review <select required value={releaseChoice} onChange={event=>setReleaseChoice(event.target.value)}>
        <option value="">Choose a release review</option>{review.release_choices.map(item=><option value={item.id} key={item.id}>
          {item.reason} · {item.commitment_count} assignments · {money(item.outstanding_wage_cent_minutes/6000)} · {item.status}</option>)}</select></label>
        <button disabled={!!busy||!releaseChoice}>Open release review</button></form>}
      {review.status==='approved'&&!!review.impact.protected_commitments.length&& !release&&<form onSubmit={event=>void proposeRelease(event)}>
        <fieldset disabled={!!busy}><legend>Review commitment releases</legend><p>Choose only the assignments to release. Enter the applicable cancellation pay for each, including an explicit zero when appropriate.</p>
          {review.impact.protected_commitments.map(item=>{const id=item.assignment_id??item.id!;return <div className="fields" key={id}>
            <label className="check"><input type="checkbox" name="commitments" value={id}/>{review.impact.affected_assignments.find(row=>row.id===id)?.display_name} · {item.location_id} · {when(item.paid_start)} to {when(item.paid_end)}</label>
            <label>Cancellation pay in USD <input name={'pay-'+id} inputMode="decimal" placeholder="Confirm amount"/></label></div>})}
          <label>Reason for release <input name="reason" required maxLength={240}/></label><button>Review selected releases</button>
        </fieldset>
      </form>}
      {release&&<p>{money(release.outstanding_wage_cent_minutes/6000)} confirmed cancellation pay. {release.status==='proposed'&&
        <button type="button" disabled={!!busy} onClick={()=>void authorizeRelease()}>Authorize these exact releases</button>}{release.status==='approved'&&'Release authorized for a repair proposal.'}
        {release.revision&&<button type="button" onClick={()=>onRoster(release.revision!.schedule_id)}>Open approved repair</button>}</p>}
      {review.status==='approved'&&(!review.impact.protected_commitments.length||release?.status==='approved')&&<form onSubmit={event=>void calculate(event)}>
        <fieldset disabled={!!busy}><legend>Compare repair proposals</legend><div className="fields">
          <label>Repair objective <select name="objective" onChange={()=>setRepair(null)}><option value="minimum_disruption">Minimize assignment changes</option><option value="lowest_cost">Minimize modeled wages</option><option value="minimum_affected_employees">Minimize affected employees</option></select></label>
          <label>Optional hard wage cap in USD <input name="budget" inputMode="decimal" placeholder="Use approved cap, if set"
            value={budget} onChange={event=>changeBudget(event.target.value)}/></label></div>
          <div className="fields"><label>Optional maximum affected employees <input name="employee-limit" inputMode="numeric" onChange={clearRepairResults}/></label>
            <label>Optional minimum preserved assignments <input name="retained-minimum" inputMode="numeric" onChange={clearRepairResults}/></label></div>
          <div className="actions"><button>Calculate repair proposal</button>
            {review.impact.parent_coverage_policy==='required'&&<button value="frontier">Compare cost and edits</button>}</div>
          {review.impact.parent_coverage_policy==='required'&&<details>
            <summary>Compare cost and assignment changes</summary>
            <label>Optional assignment-change limit <input name="edit-limit" inputMode="numeric" placeholder="For the comparison only" onChange={()=>setFrontier(null)}/></label>
            <p>The comparison uses the wage cap above, or the approved cap when blank.</p></details>}
        </fieldset>
      </form>}
      {frontier&&<RepairTradeoffs comparison={frontier}/>}
      {repair?.schedule&&repair.result&&<><p>{money(repair.result.total_modeled_wage_cost??repair.result.estimated_labor_cost)} total modeled wages · {repair.result.uncovered_worker_slots} uncovered worker-intervals.</p>
        {!!repair.result.outstanding_wage_cent_minutes&&<p>Includes {money(repair.result.outstanding_wage_cent_minutes/6000)} in confirmed cancellation pay.</p>}
        {repair.result.repair&&<p>{repair.result.repair.preserved_assignments} exact assignments preserved · {repair.result.repair.changed_assignments} removals and additions.</p>}
        {repair.result.decision_verification&&<p>Verified against the approved roster · {repair.result.decision_verification.verified_protected} protected assignments
          {repair.result.decision_verification.remaining_wage_cent_minutes!==null&&
            <> · {money(repair.result.decision_verification.remaining_wage_cent_minutes/6000)} remaining wage budget</>}.</p>}
        {repair.result.repair?.employees_with_assignment_changes!==undefined&&<p>{repair.result.repair.employees_with_assignment_changes} employees with assignment changes
          {repair.result.repair.changed_shift_minutes!==undefined&&<> · {Number((repair.result.repair.changed_shift_minutes/60).toFixed(2))} changed paid hours</>}
          {repair.result.repair.additional_modeled_wages_cent_minutes!==undefined&&<> · {money(repair.result.repair.additional_modeled_wages_cent_minutes/6000)} wage difference from the approved roster</>}.</p>}
        <button type="button" onClick={()=>onRoster(repair.schedule!.id)}>Review saved repair</button></>}
      {repair&&!repair.schedule&&<div role="alert"><p>{repair.reason||'A verified repair could not be calculated.'}</p>
        {repairFloor!==undefined&&<>
          <p>Minimum feasible budget {money(repairFloor/100)}.
            {repair.budget?.additional_budget_cents!==undefined&&<> Add {money(repair.budget.additional_budget_cents/100)} to the tested cap to keep the required coverage.</>}</p>
          <button type="button" disabled={!!busy} onClick={()=>changeBudget((repairFloor/100).toFixed(2))}>
            Use {money(repairFloor/100)} as proposed cap
          </button>
        </>}</div>}
    </>}
  </section>;
}

import React, {useEffect, useRef, useState} from 'react';
import {api, base, json} from './studio-api';
import {calculatePlan,currency,dateAt,LIMIT_MS,moneyCents,workforcePath,
  type Coverage,type NamedResult,type PlanResult,type PlanSpec,type ReadyTask,type Shift} from './study-tasks';
import type {Task} from './study-allocation';

export type Outcome = 'completed'|'timed_out'|'withdrawn'|'technical_failure'|'abandoned';
type EventName = 'structured_draft'|'chat_turn'|'clarification_pending'|'clarification_needed'|'clarification_unnecessary'|
  'correction'|'assistance'|'accepted_specification'|'authorization_attempt'|'wrong_authorization_attempt'|
  'wrongly_confirmed_availability'|'wrongly_confirmed_release'|'wrongly_authorized_plan'|'solver_wait';
type StudyEvent = {kind:EventName; elapsed_ms:number; pending_ms?:number};
type Stamp = {elapsed_ms:number;active_ms:number};
type ReviewProjection =
  {kind:'staffing';fields:PlanSpec;result:'feasible'|'infeasible';minimum_budget_cents?:number} |
  {kind:'availability';changes:Change[]} |
  {kind:'release';payments:{worker_id:string;date:string;cents:number}[]} |
  {kind:'repair';budget_cents:number;coverage_policy:string;objective:string;result:'feasible'|'infeasible'};
type Captured = ReviewProjection & {elapsed_ms:number;matches_task:boolean};
export type Measurement = {
  task:string; arm:Task['arm']; family:Task['family']; variant:string;
  outcome:Outcome; first_valid_spec_ms:number|null; first_valid_active_ms:number|null;
  elapsed_ms:number; visible_non_solver_ms:number; solver_pending_ms:number;
  counts:Partial<Record<EventName,number>>;
  understanding:number|null; usability:number|null;
  final_plan_feasible:boolean|null;
  checked_specifications:Captured[];
  events?:StudyEvent[];
};
type Operation = {label:string;controller:AbortController;start:number;solver:boolean};
type Controls = {
  event:(name:EventName)=>void;
  stamp:()=>Stamp;
  checked:(valid:boolean,stamp:Stamp,projection:ReviewProjection,eligible?:boolean)=>void;
  authorized:(correct:boolean)=>void;
  feasible:(status:boolean|null)=>void;
  complete:()=>void;
  perform:(label:string,run:(signal:AbortSignal)=>Promise<void>,solver?:boolean)=>Promise<void>;
};
type WagesDraft = Partial<PlanSpec> & {formulation_ref?:unknown;mode?:string};
type ChatAction = WagesDraft & {review_id?:string};
type ChatResult = {reply:string;conversation_id:string;action?:ChatAction;requirement_ledger?:{status:string}};

function elapsed(since:number) {return Math.max(0,Math.round(performance.now()-since))}

export function StudyTrial({task,ready,logEvents,onFinish}:{task:Task;ready:ReadyTask;logEvents:boolean;
  onFinish:(measurement:Measurement)=>Promise<void>}) {
  const [instructions,setInstructions] = useState(true);
  const [busy,setBusy] = useState('');
  const [error,setError] = useState('');
  const [readyToFinish,setReadyToFinish] = useState(false);
  const [seconds,setSeconds] = useState(720);
  const [clarification,setClarification] = useState('');
  const [understanding,setUnderstanding] = useState('');
  const [usability,setUsability] = useState('');
  const now = useRef(performance.now());
  const activity = useRef({mark:now.current,active:0,visible:!document.hidden,solving:false});
  const operation = useRef<Operation|null>(null);
  const state = useRef({ending:false,first:null as number|null,firstActive:null as number|null,
    solver:0,feasible:null as boolean|null,counts:{} as Measurement['counts'],events:[] as StudyEvent[],
    completedAt:null as number|null,completedActive:null as number|null,checked:[] as Captured[]});
  const shouldSuspend = useRef(false);

  function updateActivity() {
    const clock = activity.current;
    const tick = performance.now();
    if (clock.visible && !clock.solving) clock.active += tick-clock.mark;
    clock.mark = tick;
    clock.visible = !document.hidden;
  }
  function record(name:EventName,pending?:number) {
    const {counts,events} = state.current;
    counts[name] = (counts[name]??0)+1;
    if (logEvents && events.length<1000) events.push({kind:name,elapsed_ms:elapsed(now.current),pending_ms:pending});
  }
  async function finish(outcome:Outcome) {
    if (state.current.ending) return;
    state.current.ending = true;
    updateActivity();
    const running = operation.current;
    if (running) {
      if (running.solver) {
        const pending = elapsed(running.start);
        state.current.solver += pending;
        record('solver_wait',pending);
      }
      running.controller.abort();
    }
    const {first,firstActive,solver,counts,events,feasible,completedAt,completedActive,checked} = state.current;
    const measurement:Measurement = {task:task.id,arm:task.arm,family:task.family,variant:task.variant.code,outcome,
      first_valid_spec_ms:first,first_valid_active_ms:firstActive,elapsed_ms:Math.min(completedAt??elapsed(now.current),LIMIT_MS),
      visible_non_solver_ms:Math.min(completedActive??Math.round(activity.current.active),LIMIT_MS),solver_pending_ms:solver,counts:{...counts},
      understanding:Number(understanding)||null,usability:Number(usability)||null,
      final_plan_feasible:feasible,checked_specifications:[...checked],events:logEvents ? [...events] : undefined};
    setBusy('Closing synthetic workspace');
    try { await onFinish(measurement) }
    catch (reason) {setError(reason instanceof Error?reason.message:'Task cleanup failed.');setBusy('')}
  }
  const timerCallback = useRef(()=>{});
  timerCallback.current = ()=>{void finish('timed_out')};
  useEffect(()=>{
    const timer = window.setInterval(()=>{
      if (state.current.completedAt!==null || state.current.ending) return;
      const remaining = Math.max(0,LIMIT_MS-elapsed(now.current));
      setSeconds(Math.ceil(remaining/1000));
      if (!remaining) timerCallback.current();
    },250);
    document.addEventListener('visibilitychange',updateActivity);
    return ()=>{
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange',updateActivity);
      operation.current?.controller.abort();
    };
  },[]);

  const controls:Controls = {
    event(name) {
      if (state.current.ending) return;
      record(name);
      if (name==='clarification_pending') setClarification('pending');
    },
    stamp() {
      updateActivity();
      return {elapsed_ms:elapsed(now.current),active_ms:Math.round(activity.current.active)};
    },
    checked(valid,stamp,projection,eligible=true) {
      if (state.current.ending) return;
      record('accepted_specification');
      state.current.checked.push({...projection,elapsed_ms:stamp.elapsed_ms,matches_task:valid});
      if (eligible && valid && state.current.first === null && stamp.elapsed_ms<LIMIT_MS) {
        state.current.first = stamp.elapsed_ms;
        state.current.firstActive = stamp.active_ms;
      }
    },
    authorized(correct) {
      if (state.current.ending) return;
      if (!correct) record('wrongly_authorized_plan');
    },
    feasible(status) {if (!state.current.ending) state.current.feasible = status},
    complete() {
      if (state.current.ending) return;
      const time = elapsed(now.current);
      if (time>=LIMIT_MS) {void finish('timed_out');return}
      updateActivity();
      state.current.completedAt = time;
      state.current.completedActive = Math.round(activity.current.active);
      setReadyToFinish(true);
    },
    async perform(label,run,solver=false) {
      if (operation.current || state.current.ending) return;
      const controller = new AbortController();
      const request = {label,controller,solver,start:performance.now()};
      operation.current = request;
      setBusy(label);setError('');
      updateActivity();
      activity.current.solving = solver;
      try {await run(controller.signal)}
      catch(reason) {
        if (!controller.signal.aborted) setError(reason instanceof Error?reason.message:'The request failed.');
      }
      finally {
        if (!state.current.ending) {
          updateActivity();
          activity.current.solving = false;
          if (solver) {
            const duration = elapsed(request.start);
            state.current.solver += duration;record('solver_wait',duration);
          }
          setBusy('');
        }
        if (operation.current === request) operation.current = null;
      }
    },
  };
  function codeClarification(required:boolean) {
    record(required?'clarification_needed':'clarification_unnecessary');
    setClarification('');
  }
  const clock = `${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}`;
  return <section aria-labelledby="study-task-heading">
    <div className="study-heading"><h2 id="study-task-heading">{task.variant.name} · {task.arm==='structured'?'Structured entry':'Conversation'}</h2>
      <span className="study-clock" aria-label="Time remaining">{clock}</span></div>
    <button className="link" aria-expanded={instructions} onClick={()=>setInstructions(!instructions)}>{instructions?'Hide task':'Show task'}</button>
    {instructions&&<TaskCard task={task} ready={ready}/>}
    {error&&<p role="alert" className="error">{error}</p>}
    {busy&&<p role="status">{busy}…</p>}
    <fieldset disabled={!!busy||state.current.ending||readyToFinish}>
      <legend>Planning workspace</legend>
      {task.family==='repair'?<RepairTrial task={task} ready={ready} control={controls}/>:<PlanTrial task={task} ready={ready} control={controls}/>}
    </fieldset>
    <details>
      <summary>Facilitator controls</summary>
      <div className="study-actions">
        <button disabled={state.current.ending} onClick={()=>record('assistance')}>Record one standardized hint</button>
        <button disabled={!clarification||state.current.ending} onClick={()=>codeClarification(true)}>Code necessary clarification</button>
        <button disabled={!clarification||state.current.ending} onClick={()=>codeClarification(false)}>Code unnecessary clarification</button>
      </div>
      <label><input type="checkbox" ref={node=>{if (node) node.checked = shouldSuspend.current}}
        onChange={event=>{shouldSuspend.current = event.target.checked}}/> Confirm participant asked to end, or facilitator ended the attempt</label>
      <div className="study-actions">
        <button disabled={state.current.ending} onClick={()=>{if(shouldSuspend.current) void finish('withdrawn');else setError('Confirm before ending the attempt.')}}>Withdrawal</button>
        <button disabled={state.current.ending} onClick={()=>{if(shouldSuspend.current) void finish('technical_failure');else setError('Confirm before ending the attempt.')}}>Technical interruption</button>
        <button disabled={state.current.ending} onClick={()=>{if(shouldSuspend.current) void finish('abandoned');else setError('Confirm before ending the attempt.')}}>End incomplete</button>
      </div>
    </details>
    {readyToFinish&&<section aria-label="Attempt outcome">
      <h3>Ready to finish</h3>
      <p>Give each optional rating from 1 (lowest) to 5 (highest).</p>
      <div className="fields"><label>Understanding of the result <Rating value={understanding} change={setUnderstanding}/></label>
        <label>Ease of completing the task <Rating value={usability} change={setUsability}/></label></div>
      <button disabled={state.current.ending} onClick={()=>void finish('completed')}>Finish task</button>
    </section>}
  </section>;
}

function Rating({value,change}:{value:string;change:(value:string)=>void}) {
  return <select value={value} onChange={event=>change(event.target.value)}>
    <option value="">Prefer not to answer</option>
    {[1,2,3,4,5].map(rating=><option value={rating} key={rating}>{rating}</option>)}
  </select>;
}

function TaskCard({task,ready}:{task:Task;ready:ReadyTask}) {
  const {from,site,cap,shortCap,namedCap,cancellation} = task.variant;
  if (task.family==='repair') return <div className="study-card">
    <p>Repair the approved coaching roster at site <strong>{site}</strong> for {from} through {dateAt(from,6)}.</p>
    <p>Maria Reed (<code>maria</code>) cannot work on {from}; Jordan Green (<code>jordan</code>) cannot work on {dateAt(from,1)}. Each is unavailable for the entire local day.</p>
    <p>Release only the exact protected shifts affected. Confirm {currency(cancellation[0])} cancellation pay for Maria and {currency(cancellation[1])} for Jordan. Keep the third protected shift. Use full coverage, at most {currency(namedCap)} in wages including any cancellation pay, and the fewest assignment changes.</p>
    <details><summary>Approved commitments</summary><ul>{ready.named?.protected.map(shift=>
      <li key={shift.id}>{shift.display_name} · {shift.shift_start.replace('T',' ').slice(0,16)}</li>)}</ul></details>
  </div>;
  return <div className="study-card">
    <p>Create a role staffing plan at site <strong>{site}</strong> for all dates from {from} through {dateAt(from,6)}. Require full coverage and cap paid wages at <strong>{currency(task.family==='wage_floor'?shortCap:cap)}</strong>.</p>
    {task.family==='wage_floor'&&<p>If the first cap cannot fund full coverage, identify the proven minimum and use it as the new cap. Keep the same dates, site and required coverage. Approve the feasible proposal.</p>}
    {task.family==='planning'&&<p>Review the requirements and approve the resulting feasible proposal.</p>}
  </div>;
}

type WorkflowProps = {task:Task;ready:ReadyTask;control:Controls};

function Ask({ready,control,onAction}:{ready:ReadyTask;control:Controls;onAction:(action?:ChatAction)=>Promise<void>|void}) {
  const [message,setMessage] = useState('');
  const [reply,setReply] = useState('');
  const thread = useRef<string|undefined>(undefined);
  async function send(event:React.FormEvent) {
    event.preventDefault();
    const question = message.trim();
    if (!question) return;
    await control.perform('Checking your request',async signal=>{
      control.event('chat_turn');
      const context = ready.named?{workforce_schedule_id:ready.named.parent}:{planning_input_id:ready.input};
      const response = await api<ChatResult>('/api/chat',{signal,...json({workspace_id:ready.workspace,...context,provider:{mode:'rules'},
        conversation_id:thread.current,message:question})});
      thread.current = response.conversation_id;
      setReply(response.reply);
      setMessage('');
      if (!response.action && response.requirement_ledger?.status!=='unsupported') control.event('clarification_pending');
      await onAction(response.action);
    });
  }
  return <><form onSubmit={event=>void send(event)}>
    <label>Planning request <textarea value={message} maxLength={1500} required rows={3} onChange={event=>setMessage(event.target.value)}/></label>
    <button>Ask the planner</button>
  </form>{reply&&<p role="status">{reply}</p>}</>;
}

function formPlan(form:HTMLFormElement):PlanSpec {
  const values = new FormData(form);
  const start = String(values.get('start'));
  const days = (Date.parse(String(values.get('end')))-Date.parse(start))/86400000+1;
  if (!Number.isInteger(days)||days<1||days>366) throw new Error('Enter a valid planning date range.');
  return {start_date:start,horizon_days:days,location:String(values.get('site')),coverage_policy:values.get('coverage') as Coverage,
    budget_cents:moneyCents(values.get('budget'))};
}

function PlanFields({site,draft}:{site:string;draft?:WagesDraft}) {
  const start = draft?.start_date;
  const end = start&&draft?.horizon_days ? dateAt(start,draft.horizon_days-1) : undefined;
  return <div className="fields">
    <label>Site <select name="site" aria-label="Site" defaultValue={draft?.location??''} required disabled={!!draft?.location}><option value="">Choose the site</option><option>{site}</option></select>
      {draft?.location&&<input name="site" type="hidden" value={draft.location}/>}</label>
    <label>First date <input name="start" type="date" defaultValue={start} readOnly={!!start} required/></label>
    <label>Last date <input name="end" type="date" defaultValue={end} readOnly={!!end} required/></label>
    <label>Maximum wages in USD <input name="budget" inputMode="decimal" defaultValue={draft?.budget_cents!==undefined?(draft.budget_cents/100).toFixed(2):undefined}
      readOnly={draft?.budget_cents!==undefined} required/></label>
    <label>Coverage policy <select name="coverage" aria-label="Coverage policy" defaultValue={draft?.coverage_policy??''} required disabled={!!draft?.coverage_policy}>
      <option value="">Choose coverage</option><option value="require_full_coverage">Require full coverage</option>
      <option value="allow_shortages">Allow shortages</option></select>
      {draft?.coverage_policy&&<input name="coverage" type="hidden" value={draft.coverage_policy}/>}</label>
  </div>;
}

function PlanTrial({task,ready,control}:WorkflowProps) {
  const [draft,setDraft] = useState<{value:WagesDraft;id:number}|null>(null);
  const [solved,setSolved] = useState<{plan:PlanResult;matches:boolean}|null>(null);
  const [floor,setFloor] = useState<number|null>(null);
  const [failure,setFailure] = useState('');
  const [approved,setApproved] = useState(false);
  const revision = useRef(0);
  const {site,from,cap,shortCap} = task.variant;
  function review(action?:ChatAction) {
    if (draft) control.event('correction');
    if (action?.mode==='budget' && action.formulation_ref) setDraft({value:action,id:++revision.current});
    else setDraft(null);
  }
  function stage(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    void control.perform('Opening the requirement review',async()=>{
      control.event('structured_draft');
      if (draft) control.event('correction');
      setDraft({value:formPlan(form),id:++revision.current});
    });
  }
  function solve(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    void control.perform('Calculating the reviewed staffing plan',async signal=>{
      const spec = formPlan(form);
      const goal = task.family==='wage_floor'?(floor??shortCap):cap;
      const correct = spec.location===site&&spec.start_date===from&&spec.horizon_days===7&&
        spec.budget_cents===goal&&spec.coverage_policy==='require_full_coverage';
      const stamp = control.stamp();
      control.event('authorization_attempt');
      if (!correct) control.event('wrong_authorization_attempt');
      setFailure('');setSolved(null);setApproved(false);
      const result = await calculatePlan(ready,spec,draft?.value.formulation_ref,signal);
      control.checked(correct,stamp,{kind:'staffing',fields:spec,result:result.plan?'feasible':'infeasible',minimum_budget_cents:result.floor});
      if (result.plan) {
        setSolved({plan:result.plan,matches:correct&&(task.family!=='wage_floor'||floor!==null)});
        control.feasible(result.plan.summary.uncovered_worker_slots===0);
      } else {
        const verified = result.floor;
        control.feasible(false);
        if (correct&&task.family==='wage_floor'&&verified!==undefined) setFloor(verified);
        setFailure(verified===undefined?'This plan is infeasible.':`Minimum feasible budget ${currency(verified)}.`);
      }
    },true);
  }
  async function approve() {
    if (!solved) return;
    const {plan,matches} = solved;
    await control.perform('Recording approval',async signal=>{
      await api('/api/workspaces/'+ready.workspace+'/adaptive/runs/'+plan.run_id+'/approval',{signal,...json({})});
      const correct = matches&&plan.summary.uncovered_worker_slots===0;
      control.authorized(correct);
      setApproved(true);
      if (correct) control.complete();
    });
  }
  return <>
    {task.arm==='conversation'?<Ask ready={ready} control={control} onAction={review}/>:
      <form onSubmit={stage}><PlanFields site={site}/><button>Review entered requirements</button></form>}
    {draft&&<form key={draft.id} onSubmit={solve}><fieldset><legend>Reviewed requirements</legend>
      <PlanFields site={site} draft={draft.value}/><button>Calculate reviewed plan</button>
    </fieldset></form>}
    {failure&&<p role="status">{failure}</p>}
    {solved&&<section aria-label="Staffing proposal">
      <p>{currency(solved.plan.summary.estimated_labor_cost*100)} · {solved.plan.summary.uncovered_worker_slots} uncovered worker-intervals</p>
      <a href={base+solved.plan.download_url}>Download verified staffing workbook</a>
      <button disabled={approved} onClick={()=>void approve()}>{approved?'Approved':'Approve synthetic plan'}</button>
    </section>}
  </>;
}

type Change = {worker_id:string;start:string;end:string;operation:string;location_id?:string|null};
type AvailabilityReview = {id:string;review_fingerprint:string;changes:Change[];approval?:{availability_id:string};
  impact:{protected_commitments:{id:string}[]}};
type Release = {id:string;review_fingerprint:string;outstanding_wage_cent_minutes:number};
type AssignmentRelease = {assignment_id:string;cancellation_pay_cents:number};

function RepairTrial({task,ready,control}:WorkflowProps) {
  const [review,setReview] = useState<AvailabilityReview|null>(null);
  const [release,setRelease] = useState<{value:Release;matches:boolean;authorized:boolean;payments:{worker_id:string;date:string;cents:number}[]}|null>(null);
  const [parentCorrect,setParentCorrect] = useState(false);
  const [result,setResult] = useState<{value:NamedResult;matches:boolean;approved:boolean}|null>(null);
  const {named} = ready;
  if (!named) return <p role="alert">The synthetic roster is unavailable.</p>;
  const context = named;
  const path = workforcePath(ready);
  const managerRelease = context.protected.slice(0,2);
  const unaffected = context.protected[2];
  const affected = context.protected.filter(shift=>review?.impact.protected_commitments.some(row=>row.id===shift.id));
  const {from,cancellation,namedCap,site} = task.variant;
  function scoreChanges(items:Change[]) {
    return items.length===2&&['maria','jordan'].every((worker,index)=>items.some(item=>
      item.worker_id===worker&&item.start.slice(0,16)===dateAt(from,index)+'T00:00'&&
      item.end.slice(0,16)===dateAt(from,index+1)+'T00:00'&&item.operation==='unavailable'&&
      (!item.location_id||item.location_id===site)));
  }
  function stage(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void control.perform('Opening one absence review',async signal=>{
      control.event('structured_draft');
      if (review) control.event('correction');
      const changes = [1,2].map(index=>{
        const day = String(form.get('date'+index));
        return {employee_name:null,worker_id:form.get('worker'+index),operation:'unavailable',
          start:day+'T00:00',end:dateAt(day,1)+'T00:00'};
      });
      const value = await api<AvailabilityReview>(path+'/availability-change-batches',{signal,...json({parent_schedule_id:context.parent,changes})});
      setReview(value);
    });
  }
  function acceptChat(action?:ChatAction) {
    if (review) control.event('correction');
    if (!action?.review_id) {setReview(null);return}
    return api<AvailabilityReview>(path+'/availability-changes/'+action.review_id).then(value=>{
      if (Array.isArray(value.changes)&&value.changes.length===2) setReview(value);
      else setReview(null);
    });
  }
  async function confirmChanges() {
    if (!review) return;
    const matches = scoreChanges(review.changes);
    await control.perform('Confirming both absences',async signal=>{
      const stamp = control.stamp();
      control.event('authorization_attempt');
      if (!matches) control.event('wrong_authorization_attempt');
      const checked = await api<AvailabilityReview>(path+'/availability-changes/'+review.id+'/approval',{
        signal,...json({reviewed_fingerprint:review.review_fingerprint}),
      });
      const changes = checked.changes.map(({worker_id,start,end,operation,location_id})=>({worker_id,start,end,operation,location_id}));
      control.checked(matches,stamp,{kind:'availability',changes},false);
      if (!matches) control.event('wrongly_confirmed_availability');
      setReview(checked);setRelease(null);setParentCorrect(matches);
    });
  }
  function reviewRelease(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!review) return;
    const form = new FormData(event.currentTarget);
    void control.perform('Reviewing protected shifts and cancellation pay',async signal=>{
      const assignments:AssignmentRelease[] = form.getAll('release').map(id=>({assignment_id:String(id),cancellation_pay_cents:moneyCents(form.get('pay-'+id))}));
      const correct = assignments.length===2&&managerRelease.every((shift,index)=>assignments.some(row=>
        row.assignment_id===shift.id&&row.cancellation_pay_cents===cancellation[index]));
      const value = await api<Release>(path+'/commitment-releases',{signal,...json({availability_change_id:review.id,
        reason:'Synthetic task review',assignments})});
      const payments = affected.flatMap(shift=>assignments.filter(row=>row.assignment_id===shift.id)
        .map(row=>({worker_id:shift.worker_id,date:shift.shift_start.slice(0,10),cents:row.cancellation_pay_cents})));
      setRelease({value,matches:correct,authorized:false,payments});
    });
  }
  async function authorizeRelease() {
    if (!release) return;
    await control.perform('Confirming exact releases',async signal=>{
      control.event('authorization_attempt');
      if (!release.matches) control.event('wrong_authorization_attempt');
      const stamp = control.stamp();
      const value = await api<Release>(path+'/commitment-releases/'+release.value.id+'/approval',{
        signal,...json({reviewed_fingerprint:release.value.review_fingerprint}),
      });
      control.checked(release.matches,stamp,{kind:'release',payments:release.payments},false);
      if (!release.matches) control.event('wrongly_confirmed_release');
      setRelease({...release,value,authorized:true});
    });
  }
  function solve(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!release||!review?.approval) return;
    const form = new FormData(event.currentTarget);
    const availability = review.approval.availability_id;
    void control.perform('Calculating the named roster repair',async signal=>{
      const wageCap = moneyCents(form.get('budget'));
      const objective = form.get('objective');
      const coverage = form.get('coverage');
      const correct = wageCap===namedCap&&objective==='minimum_disruption'&&coverage==='required'&&parentCorrect&&release.matches;
      const stamp = control.stamp();
      control.event('authorization_attempt');
      if (!correct) control.event('wrong_authorization_attempt');
      const value = await api<NamedResult>(path+'/schedules',{signal,...json({source_run_id:context.run,roster_id:context.roster,
        availability_id:availability,parent_schedule_id:context.parent,budget_cents:wageCap,coverage_policy:coverage,
        availability_change_id:review.id,release_id:release.value.id,repair_objective:objective})});
      if (value.schedule || value.solver_status==='infeasible') control.checked(correct,stamp,{kind:'repair',budget_cents:wageCap,
        coverage_policy:String(coverage),objective:String(objective),result:value.schedule?'feasible':'infeasible'});
      setResult({value,matches:correct,approved:false});
      control.feasible(value.schedule ? value.result?.uncovered_worker_slots===0 : value.solver_status==='infeasible'?false:null);
    },true);
  }
  async function approveRepair() {
    if (!result?.value.schedule) return;
    const schedule = result.value.schedule;
    const plan = result.value.result;
    const preserved = plan?.assignments.some(assignment=>assignment.id===unaffected.id);
    const correct = result.matches&&preserved&&plan?.uncovered_worker_slots===0;
    await control.perform('Approving reviewed repair',async signal=>{
      await api(path+'/schedules/'+schedule.id+'/approval',{signal,...json({protected_assignment_ids:preserved?[unaffected.id]:[]})});
      control.authorized(!!correct);
      setResult({...result,approved:true});
      if (correct) control.complete();
    });
  }
  return <>
    {!review?.approval&&(task.arm==='conversation'?<Ask ready={ready} control={control} onAction={acceptChat}/>:
      <form onSubmit={stage}>
        <div className="fields">{[1,2].map(number=><React.Fragment key={number}>
          <label>Employee {number} <select name={'worker'+number} aria-label={'Employee '+number} defaultValue="" required><option value="">Choose employee</option>
            <option value="maria">Maria Reed</option><option value="jordan">Jordan Green</option><option value="riley">Riley King</option></select></label>
          <label>Entire date {number} <input type="date" name={'date'+number} required/></label>
        </React.Fragment>)}</div>
        <button>Review entered absences</button>
      </form>)}
    {review&&<section aria-label="Reviewed absences"><h3>One review for {review.changes.length} employees</h3>
      <ul>{review.changes.map(row=><li key={row.worker_id}>{row.worker_id} · {row.start.slice(0,10)} · {row.operation}</li>)}</ul>
      {review.approval?<p>Availability confirmed.</p>:<button onClick={()=>void confirmChanges()}>Confirm both absences</button>}
    </section>}
    {review?.approval&&!release?.authorized&&<form onSubmit={reviewRelease}>
      <fieldset><legend>Exact protected assignments</legend>
        {affected.map((shift:Shift)=><div className="fields" key={shift.id}>
          <label><input type="checkbox" name="release" value={shift.id}/>Release {shift.display_name} on {shift.shift_start.slice(0,10)}</label>
          <label>Cancellation pay for {shift.display_name} <input name={'pay-'+shift.id} inputMode="decimal"/></label>
        </div>)}
        {affected.length?<button>Review selected releases</button>:<p>No eligible releases for this absence review.</p>}
      </fieldset>
    </form>}
    {release&&!release.authorized&&<>
      <p>Confirmed cost if released: {currency(release.value.outstanding_wage_cent_minutes/60)}.</p>
      <button onClick={()=>void authorizeRelease()}>Authorize selected releases</button>
    </>}
    {release?.authorized&&<form onSubmit={solve}>
      <div className="fields">
        <label>Repair wage cap in USD <input name="budget" inputMode="decimal" required/></label>
        <label>Repair objective <select name="objective" aria-label="Repair objective" required defaultValue=""><option value="">Choose objective</option>
          <option value="minimum_disruption">Fewest changes</option><option value="lowest_cost">Lowest cost</option></select></label>
        <label>Repair coverage <select name="coverage" aria-label="Repair coverage" required defaultValue=""><option value="">Choose coverage</option>
          <option value="required">Require full coverage</option><option value="minimize_shortages">Allow shortages</option></select></label>
      </div>
      <button>Calculate named repair</button>
    </form>}
    {result&&<section aria-label="Named repair result">
      {result.value.schedule&&result.value.result?<>
        <p>{currency(result.value.result.total_modeled_wage_cost*100)} · {result.value.result.uncovered_worker_slots} uncovered worker-intervals · {result.value.result.repair?.changed_assignments??0} assignment edits</p>
        <a href={base+result.value.schedule.download_url}>Download verified repair workbook</a>
        <button disabled={result.approved} onClick={()=>void approveRepair()}>{result.approved?'Approved':'Approve synthetic repair'}</button>
      </>:<p role="status">{result.value.budget?.minimum_budget_cents!==undefined?`Minimum feasible budget ${currency(result.value.budget.minimum_budget_cents)}.`:result.value.reason}</p>}
    </section>}
  </>;
}

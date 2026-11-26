import {useEffect, useRef, useState} from 'react';
import {api, json} from './studio-api';
import {JobCancellation,type CancellableJob} from './job-cancellation';
import {VerificationStatus,type Verification} from './verification-status';

type BudgetFormulation = {
  source: {statement: string};
  requirements: {field: string; value: string | number | null; units: string; confirmation: string;
    source_text?: string; classification?: string; operator?: string}[];
};

export type AdaptiveAction = {
  kind: 'adaptive_review';
  mode: 'budget' | 'rolling';
  parent_run_id?: string | null;
  budget_cents?: number;
  start_date?: string;
  horizon_days?: number;
  location?: string | null;
  demand_adjustment?: {day: string; percent: number};
  coverage_policy?: 'require_full_coverage' | 'allow_shortages';
  formulation?: BudgetFormulation;
  formulation_ref?: {conversation_id: string; formulation_id: string};
};

export type AdaptiveRun = {
  run_id: string;
  scope: {start: string; end: string; location: string | null; role: string | null};
  run?: {kind?: string; parent_run_id?: string | null; planning_input?: {id: string};
    adaptive?: {protected_through?: string; next_review_on?: string; observation_cutoff_date: string; root_run_id?: string;
      coverage_policy?: string}; formulation?: BudgetFormulation; decision_verification?:Verification};
  revision?: {comparison: Record<string, unknown>; shift_changes: unknown[]};
  original_comparison?: Record<string, unknown>;
  budget?: {limit_cents: number; total_wage_cent_minutes: number; require_full_coverage: boolean};
};

type Approval = {run_id: string; protected_through: string | null};
type Review = {status: 'proposed' | 'approved'; eligible: boolean; approval: Approval | null; current_run_id: string | null;
  verification_status?:string;verification_binding_valid?:boolean;verification_eligible?:boolean};
type Job = {id: string; status: string; stage: string; error?: string | null;
  infeasibility?: {minimum_budget_cents?: number | null; additional_budget_cents?: number | null;
    diagnosis?: {conflicting_group: string; unchanged_constraints: string; budget_increase_can_help: boolean; proof?: string}}};
type BudgetPoint = {run_id: string; limit_cents: number; wage_cent_minutes: number; weighted_shortage: number;
  uncovered_worker_intervals: number; efficient: boolean};
type Props = {
  workspace: string;
  inputId?: string;
  locations?: string[];
  parent?: AdaptiveRun;
  action?: AdaptiveAction | null;
  onRun: (id: string) => void;
  onAsk?: (id: string) => void;
};

const dollars = (cents: number) => (cents / 100).toLocaleString('en-US', {style:'currency', currency:'USD'});

function budgetCents(value: string) {
  if (!/^\d+(?:\.\d{1,2})?$/.test(value)) throw Error('Enter a nonnegative USD amount with up to two decimal places.');
  const [whole, fractional = ''] = value.split('.');
  const cents = Number(whole) * 100 + Number(fractional.padEnd(2, '0'));
  if (!Number.isSafeInteger(cents) || cents > 100_000_000_000) throw Error('Enter a budget within the supported range.');
  return cents;
}

function Metrics({values}: {values: Record<string, unknown>}) {
  const scalar = Object.entries(values).filter(([, value]) => typeof value === 'number' || typeof value === 'string');
  const groups = Object.entries(values).filter(([, value]) => value && typeof value === 'object' && !Array.isArray(value));
  return <>
    {!!scalar.length && <dl className="mapping-list">
      {scalar.map(([key, value]) => <div className="adaptive-metric" key={key}>
        <dt>{key.replaceAll('_', ' ')}</dt><dd>{typeof value === 'number' ? value.toLocaleString('en-US', {maximumFractionDigits:4}) : String(value)}</dd>
      </div>)}
    </dl>}
    {groups.map(([key, value]) => <div key={key}><h3>{key.replaceAll('_', ' ')}</h3><Metrics values={value as Record<string, unknown>}/></div>)}
  </>;
}

function RequirementTrace({formulation}: {formulation: BudgetFormulation}) {
  return <details><summary>Requirements from chat</summary>
    <blockquote>{formulation.source.statement}</blockquote>
    <ul>{formulation.requirements.map(row => <li key={row.field}>
      {row.field === 'budget_cents' ? `Paid-wage cap ${row.operator === '<=' ? '≤ ' : ''}${dollars(Number(row.value))}` :
        `${row.field.replaceAll('_', ' ')} · ${String(row.value ?? 'All approved locations').replaceAll('_', ' ')}`}
      {row.source_text && <div>From “{row.source_text}” · {row.classification}</div>}
    </li>)}</ul>
  </details>;
}

export function AdaptivePanel({workspace, inputId, locations = [], parent, action, onRun, onAsk}: Props) {
  const path = '/api/workspaces/' + encodeURIComponent(workspace) + '/adaptive';
  const eligible = !!parent?.run?.planning_input && !parent.scope.role;
  const [review, setReview] = useState<Review | null>(null);
  const [through, setThrough] = useState(parent?.run?.adaptive?.protected_through ?? '');
  const [start, setStart] = useState('');
  const [horizon, setHorizon] = useState('');
  const [location, setLocation] = useState('');
  const [cadence, setCadence] = useState('');
  const [extra, setExtra] = useState('0');
  const initialBudget = action?.budget_cents ?? parent?.budget?.limit_cents;
  const requiredCoverage = parent?.run?.adaptive?.coverage_policy === 'require_full_coverage';
  const [budget, setBudget] = useState(initialBudget === undefined ? '' : (initialBudget / 100).toFixed(2));
  const [coverage, setCoverage] = useState(parent&&!requiredCoverage ? 'allow_shortages' : 'require_full_coverage');
  const [prefer, setPrefer] = useState(false);
  const [adjustmentDay, setAdjustmentDay] = useState(action?.demand_adjustment?.day ?? '');
  const [adjustment, setAdjustment] = useState(action?.demand_adjustment ? String(action.demand_adjustment.percent) : '');
  const [frontier, setFrontier] = useState<BudgetPoint[] | null>(null);
  const [stage, setStage] = useState('');
  const [error, setError] = useState('');
  const [failure, setFailure] = useState<Job['infeasibility'] | null>(null);
  const [activeJob,setActiveJob]=useState<CancellableJob|null>(null);
  const task = useRef<AbortController | null>(null);
  const keepsFormulation = !!action?.formulation_ref && action.budget_cents !== undefined &&
    !!budget.trim() && Number(budget) === action.budget_cents / 100 &&
    (!action.start_date || start === action.start_date) &&
    (action.horizon_days === undefined || Number(horizon) === action.horizon_days) &&
    (action.location === undefined || (location || null) === action.location) &&
    (!action.coverage_policy || coverage === action.coverage_policy);

  useEffect(() => () => task.current?.abort(), []);
  useEffect(() => {
    if (!eligible || !parent) return;
    const abort = new AbortController();
    api<Review>(path + '/runs/' + parent.run_id + '/approval', {signal: abort.signal})
      .then(setReview).catch(reason => {if (!abort.signal.aborted) setError(reason.message);});
    return () => abort.abort();
  }, [path, parent?.run_id, eligible]);

  useEffect(() => {
    if (!action) return;
    if (action.budget_cents !== undefined) setBudget((action.budget_cents / 100).toFixed(2));
    setStart(action.start_date ?? '');
    setHorizon(action.horizon_days === undefined ? '' : String(action.horizon_days));
    setLocation(action.location ?? '');
    if (action.mode === 'budget') setCoverage(action.coverage_policy ?? 'require_full_coverage');
    if (action.demand_adjustment) {
      setAdjustmentDay(action.demand_adjustment.day);
      setAdjustment(String(action.demand_adjustment.percent));
    }
  }, [action]);

  async function loadFrontier() {
    if (!parent || stage) return;
    setStage('Reading matched budget proposals');
    setError('');
    try {
      setFrontier((await api<{points:BudgetPoint[]}>(path + '/runs/' + parent.run_id + '/budget-frontier')).points);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setStage('');
    }
  }

  async function approve() {
    if (!parent || stage) return;
    setStage('Saving shift commitments');
    setError('');
    try {
      const approvalPath = path + '/runs/' + parent.run_id + '/approval';
      await api<Approval>(approvalPath, json({protected_through: through || null}));
      setReview(await api<Review>(approvalPath));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setStage('');
    }
  }

  async function calculate() {
    if (!inputId || stage || task.current) return;
    const controller = new AbortController();
    task.current = controller;
    setStage('Validating proposal');
    setError('');
    setFailure(null);
    try {
      const amount = budget.trim() ? budgetCents(budget.trim()) : null;
      if (!parent && amount === null) throw Error('Enter a hard paid-wage cap.');
      if (Boolean(adjustmentDay) !== Boolean(adjustment.trim())) throw Error('Enter both the date and percent for a demand adjustment.');
      const request = {
        planning_input_id: inputId, parent_run_id: parent?.run_id, start_date: start || null,
        horizon_days: horizon ? Number(horizon) : null, cadence_days: cadence ? Number(cadence) : null,
        location: parent ? null : location || null,
        coverage_policy: coverage, budget_cents: amount, protect_days: parent ? Number(extra) : 0,
        prefer_existing: !!parent && prefer,
        demand_adjustment: adjustmentDay ? {day:adjustmentDay, percent:Number(adjustment)} : null,
        formulation_ref: keepsFormulation ? action?.formulation_ref : undefined
      };
      let job = await api<Job>(path + '/proposals', {...json(request),signal:controller.signal});
      setActiveJob(job);
      while (['queued','running','cancel_requested'].includes(job.status)) {
        setStage(job.stage);
        await new Promise(resolve => setTimeout(resolve, 500));
        job = await api<Job>('/api/jobs/' + job.id, {signal:controller.signal});
        setActiveJob(job);
      }
      if (job.status !== 'completed') {
        if (job.infeasibility) setFailure(job.infeasibility);
        throw Error(job.error ?? job.stage);
      }
      const result = await api<{run_id:string}>('/api/jobs/' + job.id + '/results', {signal:controller.signal});
      onRun(result.run_id);
    } catch (reason) {
      if (!controller.signal.aborted) setError((reason as Error).message);
    } finally {
      task.current = null;
      if (!controller.signal.aborted) setStage('');
    }
  }

  if (parent && !eligible) return null;
  if (!parent && !inputId) return null;
  const current = review?.approval && review.current_run_id === parent?.run_id;
  const canPropose = inputId && (!parent || current);
  return <section className="sheet planning-review" aria-label={parent ? 'Adaptive plan review' : 'Hard-budget planning'}>
    {activeJob&&<JobCancellation job={activeJob} onChange={setActiveJob}/>}
    <div className="sheet-head">
      <h2>{parent ? 'Adaptive planning' : 'Hard wage budget'}</h2>
      <p>{parent ? 'Review shift commitments and propose a new version from approved observations.'
                  : 'Apply a mathematical cap to modeled direct wages, including paid buffers.'}</p>
    </div>
    <div className="sheet-body">
      {parent?.run?.kind === 'adaptive' && <>
        {!!parent.budget && <p>Hard cap {dollars(parent.budget.limit_cents)} · Pro-rata modeled wages {
          (parent.budget.total_wage_cent_minutes / 6000).toLocaleString('en-US', {style:'currency',currency:'USD',maximumFractionDigits:4})}</p>}
        {parent.budget && <button type="button" disabled={!!stage} onClick={()=>void loadFrontier()}>Compare tested budgets</button>}
        {frontier && <section aria-label="Tested budget trade-offs">
          <h3>Tested budget trade-offs</h3>
          <p className="hint">Efficiency ranks these saved proposals by modeled wages and the configured weighted shortage objective.</p>
          <div className="table"><table><thead><tr><th>Cap</th><th>Modeled wages</th><th>Weighted shortage</th>
            <th>Missing worker-intervals</th><th>Efficiency</th><th>Proposal</th></tr></thead>
            <tbody>{frontier.map(point=><tr key={point.run_id}><td>{dollars(point.limit_cents)}</td>
              <td>{(point.wage_cent_minutes/6000).toLocaleString('en-US',{style:'currency',currency:'USD',maximumFractionDigits:4})}</td>
              <td>{point.weighted_shortage}</td><td>{point.uncovered_worker_intervals}</td><td>{point.efficient?'Efficient':'Dominated'}</td>
              <td>{point.run_id===parent.run_id?'Current':<button type="button" onClick={()=>onRun(point.run_id)}>Open proposal</button>}</td>
            </tr>)}</tbody></table></div>
        </section>}
        {!!parent.run.adaptive?.next_review_on && <p>Suggested review date {parent.run.adaptive.next_review_on}</p>}
        {parent.revision && <details><summary>Compare matched operating periods</summary><Metrics values={parent.revision.comparison}/>
          <p>{parent.revision.shift_changes.length.toLocaleString()} changed shift patterns. The Excel proposal lists the exact changes.</p>
        </details>}
        {parent.original_comparison && <details><summary>Compare with the original approval</summary>
          <Metrics values={parent.original_comparison}/></details>}
        {onAsk && <button type="button" onClick={() => onAsk(parent.run_id)}>Ask about this proposal</button>}
      </>}
      {eligible && !review && !error && <p role="status">Checking approval status…</p>}
      {parent&&<VerificationStatus value={review?.verification_binding_valid&&review.verification_status?{
        outcome:review.verification_status,eligible_for_approval:review.verification_eligible===true}:undefined}/>}
      {review?.status === 'approved' && <p role="status">{current ? 'Current approved plan.' : 'Earlier approved plan.'}
        {review.approval?.protected_through ? ' Protected through ' + review.approval.protected_through + '.' : ' No dates are locked.'}</p>}
      {review?.status === 'proposed' && <form onSubmit={event => {event.preventDefault(); void approve();}}>
        <label>Protect shifts through <input type="date" min={parent?.scope.start} max={parent?.scope.end}
          value={through} onChange={event => setThrough(event.target.value)}/></label>
        <p className="hint">This inclusive date reserves the full shifts and paid obligations. Leave blank to approve without locking any dates.</p>
        <button type="submit" disabled={!!stage || !inputId || !review.eligible}>Approve plan and commitments</button>
      </form>}
      {canPropose && <details open={action?.kind === 'adaptive_review' ? true : undefined}>
        <summary>{parent ? 'Propose a replan' : 'Review budget and coverage'}</summary>
        {action?.formulation && <RequirementTrace formulation={action.formulation}/>}
        {action?.formulation && !keepsFormulation && <p>The form revises a chat requirement. Calculating will create a separate proposal.</p>}
        <form onSubmit={event => {event.preventDefault(); void calculate();}}>
          <fieldset disabled={!!stage}>
            <div className="fields">
              <label>Planning start <input type="date" value={start} onChange={event=>setStart(event.target.value)}/></label>
              <label>Horizon days <input type="number" min="1" max="366" placeholder="Approved horizon" value={horizon}
                onChange={event=>setHorizon(event.target.value)}/></label>
              {!parent&&<label>Planning location <select value={location} onChange={event=>setLocation(event.target.value)}>
                <option value="">All approved locations</option>
                {locations.map(site => <option key={site} value={site}>{site}</option>)}
              </select></label>}
              <label>Review cadence in days <input type="number" min="1" max="366" value={cadence} onChange={event=>setCadence(event.target.value)}/></label>
              <label>Hard budget in USD <input inputMode="decimal" placeholder={parent?'Optional':'Required'} value={budget} required={!parent}
                onChange={event=>setBudget(event.target.value)}/></label>
              <label>Coverage policy <select value={coverage} disabled={requiredCoverage} onChange={event=>setCoverage(event.target.value)}>
                <option value="require_full_coverage">Require full coverage</option>
                <option value="allow_shortages">Explicitly allow shortages</option>
              </select></label>
              {parent && <label>Days to protect from start <input type="number" min="0" max="366" value={extra}
                onChange={event=>setExtra(event.target.value)}/></label>}
              {parent && <label>Dated demand change <input type="date" value={adjustmentDay}
                onChange={event=>setAdjustmentDay(event.target.value)}/></label>}
              {parent && <label>Demand change percent <input type="number" min="-100" max="1000" step="any" value={adjustment}
                onChange={event=>setAdjustment(event.target.value)}/></label>}
            </div>
            <p className="hint">With no start date, planning begins after the last approved observation date.</p>
            {parent && <label className="check"><input type="checkbox" checked={prefer} onChange={event=>setPrefer(event.target.checked)}/>
              Keep the original editable pattern when it reaches the same optimum</label>}
            <button className="primary" type="submit">{parent?'Calculate replan proposal':'Calculate budget proposal'}</button>
          </fieldset>
        </form>
      </details>}
      {parent?.run?.formulation && <RequirementTrace formulation={parent.run.formulation}/>}
      {eligible && !inputId && <p>Approve the current planning input in the Data library before calculating a new proposal.</p>}
      {stage && <p role="status">{stage}…</p>}
      {error && <div role="alert"><p>{error}</p>
        {failure?.diagnosis && <>
          <p>{failure.diagnosis.conflicting_group}.</p>
          <p>Held fixed in the test · {failure.diagnosis.unchanged_constraints}.</p>
          {failure.diagnosis.proof && <p>{failure.diagnosis.proof}.</p>}
          {!failure.diagnosis.budget_increase_can_help && <p>Review staffing capacity and coverage requirements before proposing another budget.</p>}
        </>}
        {failure?.minimum_budget_cents != null && <p>Minimum feasible budget {dollars(failure.minimum_budget_cents)}.
          {' '}<button type="button" onClick={() => setBudget((failure.minimum_budget_cents! / 100).toFixed(2))}>Review this cap</button>
        </p>}
        {failure?.additional_budget_cents != null && <p>Additional budget needed {dollars(failure.additional_budget_cents)}.</p>}
      </div>}
    </div>
  </section>;
}

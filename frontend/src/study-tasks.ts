import {api, json} from './studio-api';
import type {Task, Variant} from './study-allocation';

export type Coverage = 'require_full_coverage' | 'allow_shortages';
export type PlanSpec = {
  budget_cents:number;
  location:string;
  start_date:string;
  horizon_days:number;
  coverage_policy:Coverage;
};
export type Shift = {id:string;worker_id:string;display_name:string;shift_start:string;shift_end:string};
type Context = {workspace:string;input:string};
export type NamedContext = {run:string;roster:string;availability:string;parent:string;protected:Shift[]};
export type ReadyTask = Context & {named?:NamedContext};
type Job = {id:string;status:string;infeasibility?:{minimum_budget_cents?:number};error?:string};
export type PlanResult = {
  run_id:string;
  summary:{estimated_labor_cost:number;uncovered_worker_slots:number};
  scope:{start:string;end:string;location:string};
  download_url:string;
};
export type NamedResult = {
  schedule?:{id:string;download_url:string;status:string};
  solver_status?:string;
  code?:string;
  reason?:string;
  result?:{assignments:Shift[];total_modeled_wage_cost:number;uncovered_worker_slots:number;repair?:{changed_assignments:number}};
  budget?:{minimum_budget_cents?:number};
};

export const LIMIT_MS = 12 * 60 * 1000;

export const currency = (cents:number) => new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(cents/100);
export const dateAt = (date:string,offset:number) => {
  const day = new Date(date + 'T00:00:00Z');
  day.setUTCDate(day.getUTCDate() + offset);
  return day.toISOString().slice(0,10);
};

export function moneyCents(input:FormDataEntryValue|null) {
  const text = String(input??'').trim();
  if (!/^\d{1,9}(?:\.\d{1,2})?$/.test(text)) throw new Error('Enter a nonnegative dollar amount with up to two decimal places.');
  const [dollars, cents=''] = text.split('.');
  return Number(dollars) * 100 + Number(cents.padEnd(2,'0'));
}

function upload(filename:string, rows:string[], fields:Record<string,string>={}) {
  const body = new FormData();
  body.set('file',new Blob([rows.join('\n')],{type:'text/csv'}),filename);
  for (const [key,value] of Object.entries(fields)) body.set(key,value);
  return {method:'POST',body};
}

const workspacePath = (workspace:string) => '/api/workspaces/'+encodeURIComponent(workspace);
export const workforcePath = (context:Context) => workspacePath(context.workspace)+'/workforce';
export const discard = (workspace:string) => api(workspacePath(workspace),{method:'DELETE'});

async function seedDemand(workspace:string,variant:Variant):Promise<Context> {
  const {site,from,wage} = variant;
  const path = workspacePath(workspace);
  const rows = ['location_id,bucket_start,demand_units'];
  const dates = Array.from({length:35},(_,index)=>dateAt(from,index-35));
  for (const day of dates) {
    for (const hour of ['08:00','08:30','09:00','09:30']) rows.push(`${site},${day} ${hour},8`);
  }
  const dataset = await api<{id:string}>('/api/datasets?workspace_id='+workspace,upload('study-demand.csv',rows));
  const config = {
    bucket_minutes:30, operating_hours:Object.fromEntries(Array.from({length:7},(_,day)=>[day,'08:00-10:00'])),
    roles:[{role_id:'coach',hourly_cost:wage,maximum_headcount:3}],
    coverage_rules:[{role_id:'coach',type:'ratio',demand_units_per_worker:10}],fixed_coverage_windows:[],
    shift_constraints:{minimum_hours:2.5,maximum_hours:2.5,start_increment_minutes:30,pre_shift_buffer_minutes:15,post_shift_buffer_minutes:15},
    backtest_settings:{models:['seasonal_median'],metric:'mae',folds:1,training_days:14,evaluation_horizon_days:7,forecast_days:7},
  };
  const activated = await api<{revision:number;config_version:number}>(path+'/activate',json({dataset_id:dataset.id,config}));
  const review = {dataset_id:dataset.id,dataset_revision:activated.revision,configuration_version:activated.config_version,
    timezone:'America/Indiana/Indianapolis',demand_units:'bookings',demand_definition:'Synthetic study bookings',
    observation_windows:[{location_id:site,start_date:dates[0],end_date:dates[34]}]};
  const inputPath = path+'/planning-inputs';
  const assessed = await api<{ready:boolean;fingerprint:string}>(inputPath+'/assess',json(review));
  if (!assessed.ready) throw new Error('Synthetic demand could not be approved.');
  const input = await api<{id:string}>(inputPath,json({...review,reviewed_fingerprint:assessed.fingerprint}));
  return {workspace,input:input.id};
}

const workerNames = [['maria','Maria Reed'],['jordan','Jordan Green'],['riley','Riley King']];

async function seedRoster(context:Context, variant:Variant):Promise<NamedContext> {
  const {site,from,wage,cap} = variant;
  const result = await calculatePlan(context,{location:site,start_date:from,horizon_days:7,budget_cents:cap,coverage_policy:'require_full_coverage'});
  if (!result.plan) throw new Error('Synthetic source plan failed.');
  const path = workforcePath(context);
  const staff = ['worker_id,display_name,eligibility,skills,hourly_wage_usd,minimum_paid_shift_minutes,maximum_paid_shift_minutes,maximum_weekly_paid_minutes,contracted_weekly_paid_minutes'];
  const time = ['kind,worker_id,location_id,start,end,week_start,outside_plan_paid_minutes'];
  workerNames.forEach(([id,name],index)=>{
    staff.push(`${id},${name},${site}:coach,coaching,${wage+[0,2,6][index]}.00,150,150,1500,0`);
    for (let day=0;day<7;day++) {
      if (id==='maria' && day===1) continue;
      const date = dateAt(from,day);
      time.push(`availability,${id},${site},${date}T07:45,${date}T10:15,,`);
    }
    for (const offset of [-3,4]) time.push(`outside_plan,${id},,,,${dateAt(from,offset)},0`);
  });
  const roster = await api<{id:string}>(path+'/rosters/import',upload('study-roster.csv',staff,{
    timezone:'America/Indiana/Indianapolis',workweek_start_weekday:'0',
  }));
  const availability = await api<{id:string}>(path+'/availability/import',upload('study-availability.csv',time,{
    roster_id:roster.id,start_date:from,end_date:dateAt(from,6),
  }));
  const parent = await api<NamedResult>(path+'/schedules',json({source_run_id:result.plan.run_id,roster_id:roster.id,
    availability_id:availability.id,coverage_policy:'required',budget_cents:cap}));
  if (!parent.schedule || !parent.result) throw new Error('Synthetic parent schedule failed.');
  const protectedShifts = [...parent.result.assignments].sort((a,b)=>a.shift_start.localeCompare(b.shift_start)).slice(0,3);
  await api(path+'/schedules/'+parent.schedule.id+'/approval',json({protected_assignment_ids:protectedShifts.map(row=>row.id)}));
  return {run:result.plan.run_id,roster:roster.id,availability:availability.id,parent:parent.schedule.id,protected:protectedShifts};
}

export async function prepare(task:Task):Promise<ReadyTask> {
  const workspace = await api<{id:string}>('/api/workspaces',json({name:'Disposable synthetic study task'}));
  try {
    const context = await seedDemand(workspace.id,task.variant);
    const named = task.family==='repair' ? await seedRoster(context,task.variant) : undefined;
    return {...context,named};
  } catch (error) {
    await discard(workspace.id).catch(()=>undefined);
    throw error;
  }
}

export async function calculatePlan(context:Context,spec:PlanSpec, reference?:unknown, signal?:AbortSignal) {
  const input = {planning_input_id:context.input,...spec,formulation_ref:reference};
  const request = {signal,...json(input)};
  let job = await api<Job>(workspacePath(context.workspace)+'/adaptive/proposals',request);
  const jobPath = '/api/jobs/'+job.id;
  while (job.status==='queued' || job.status==='running') {
    await new Promise(resolve=>setTimeout(resolve,120));
    job = await api<Job>(jobPath,{signal});
  }
  if (job.status==='completed') return {plan:await api<PlanResult>(jobPath+'/results',{signal})};
  if (job.status==='infeasible') return {floor:job.infeasibility?.minimum_budget_cents, infeasible:true};
  throw new Error(job.error||'The planner could not complete this request.');
}

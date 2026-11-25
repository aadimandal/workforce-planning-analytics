import {expect, type APIResponse, type Page} from '@playwright/test';

async function checked(response: APIResponse) {
  expect(response.ok(), await response.text()).toBe(true);
  return response.json();
}

export async function seed(page: Page) {
  const client = page.request;
  const workspace = (await checked(await client.post('/api/workspaces', {data:{name:'Synthetic adaptive studio'}}))).id;
  const workspacePath = '/api/workspaces/' + workspace;
  const rows = ['location_id,bucket_start,demand_units'];
  for (let day = 0; day < 35; day++) {
    const dayText = new Date(Date.UTC(2026, 0, day+1)).toISOString().slice(0,10);
    for (const time of ['08:00','08:30','09:00','09:30']) rows.push(`studio,${dayText} ${time},8`);
  }
  const dataset = await checked(await client.post('/api/datasets?workspace_id='+workspace,
    {multipart:{file:{name:'studio-synthetic.csv',mimeType:'text/csv',buffer:Buffer.from(rows.join('\n'))}}}));
  const config = {bucket_minutes:30,operating_hours:Object.fromEntries(Array.from({length:7},(_,d)=>[d,'08:00-10:00'])),
    roles:[{role_id:'coach',hourly_cost:18,maximum_headcount:3}],
    coverage_rules:[{role_id:'coach',type:'ratio',demand_units_per_worker:10}],
    // Duration bounds cover paid time. Two active hours plus two paid buffers need 2.5 hours.
    fixed_coverage_windows:[],shift_constraints:{minimum_hours:2.5,maximum_hours:2.5,start_increment_minutes:30,
      pre_shift_buffer_minutes:15,post_shift_buffer_minutes:15},
    backtest_settings:{models:['seasonal_median'],metric:'mae',folds:1,training_days:14,evaluation_horizon_days:7,forecast_days:7}};
  const activation = await checked(await client.post(workspacePath+'/activate',{data:{dataset_id:dataset.id,config}}));
  const review = {dataset_id:dataset.id,dataset_revision:activation.revision,configuration_version:activation.config_version,
    timezone:'America/Indiana/Indianapolis',demand_units:'bookings',demand_definition:'Synthetic studio bookings',
    observation_windows:[{location_id:'studio',start_date:'2026-01-01',end_date:'2026-02-04'}]};
  const preview = await checked(await client.post(workspacePath+'/planning-inputs/assess',{data:review}));
  expect(preview.ready).toBe(true);
  const approved = await checked(await client.post(workspacePath+'/planning-inputs',{data:{...review,reviewed_fingerprint:preview.fingerprint}}));
  return {workspace,approved:approved.id};
}

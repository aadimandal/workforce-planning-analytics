import {test, expect, type APIResponse, type Page} from '@playwright/test';

async function checked(response: APIResponse) {
  expect(response.ok(), await response.text()).toBe(true);
  return response.json();
}

async function seed(page: Page) {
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
  await checked(await client.post(workspacePath+'/planning-inputs',{data:{...review,reviewed_fingerprint:preview.fingerprint}}));
}

function nav(page: Page, title: string) {
  return page.getByRole('navigation',{name:'Main navigation'}).getByRole('button',{name:title,exact:true}).click();
}

function nextResult(page: Page) {
  return page.waitForResponse(response=>response.ok()&&/\/api\/jobs\/[^/]+\/results$/.test(response.url()));
}

test('approved shifts survive a demand revision and the workbook opens from chat',async ({page},info)=>{
  await seed(page);
  await page.setViewportSize({width:1440,height:960});
  await page.goto('/');
  await nav(page,'Generate plan');
  const baselineResponse=nextResult(page);
  await page.locator('article').getByRole('button',{name:'Generate plan',exact:true}).click();
  const baseline=await (await baselineResponse).json();
  expect(baseline.summary.estimated_labor_cost).toBe(315);
  const review=page.getByRole('region',{name:'Adaptive plan review'});
  await review.getByLabel('Protect shifts through').fill('2026-02-06');
  await review.getByRole('button',{name:'Approve plan and commitments'}).click();
  await expect(review.getByRole('status')).toContainText('Protected through 2026-02-06');
  await review.getByText('Propose a replan',{exact:true}).click();
  await review.getByLabel('Dated demand change').fill('2026-02-05');
  await review.getByLabel('Demand change percent').fill('100');
  await review.getByLabel('Review cadence in days').fill('7');
  const proposedResponse=nextResult(page);
  await review.getByRole('button',{name:'Calculate replan proposal'}).click();
  const proposed=await (await proposedResponse).json();
  expect(proposed.run.parent_run_id).toBe(baseline.run_id);
  expect(proposed.revision.protected_dates).toEqual(['2026-02-05','2026-02-06']);
  expect(proposed.revision.protected_shortage_worker_intervals).toBe(4);
  expect(proposed.summary.estimated_labor_cost).toBe(315);
  await review.getByText('Compare matched operating periods',{exact:true}).click();
  await expect(review.getByText('changed shift patterns',{exact:false})).toBeVisible();
  await review.evaluate(el=>el.scrollIntoView({block:'start'}));
  await page.screenshot({path:info.outputPath('adaptive-proposal-desktop.png'),animations:'disabled'});
  await review.getByRole('button',{name:'Ask about this proposal'}).click();
  const answer=page.waitForResponse(response=>response.ok()&&new URL(response.url()).pathname==='/api/chat');
  await page.getByLabel('Your question').fill('Compare this proposal with my original plan.');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  const reply=await (await answer).json();
  expect(reply.run_id).toBe(proposed.run_id);
  await expect(page.getByText('Matched operating periods',{exact:true})).toBeVisible();
  const workbook=await checkedWorkbook(page,reply.download_url);
  await page.reload();
  await page.getByRole('button',{name:/^Open Compare this proposal/}).click();
  await expect(page.getByRole('link',{name:'Download this schedule (Excel)'})).toBeVisible();
  expect((await checkedWorkbook(page,reply.download_url)).equals(workbook)).toBe(true);
});

async function checkedWorkbook(page: Page, url: string) {
  const response=await page.request.get(url);
  expect(response.ok()).toBe(true);
  const content=await response.body();
  expect(content.subarray(0,2).toString()).toBe('PK');
  return content;
}

test('a conversational hard cap requires review and shows real infeasibility before an authorized shortage proposal',async ({page},info)=>{
  await seed(page);
  await page.goto('/');
  await page.getByLabel('Your question').fill('I cannot spend more than $0.');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  await page.getByRole('button',{name:'Review hard budget',exact:true}).click();
  const budget=page.getByRole('region',{name:'Hard-budget planning'});
  await expect(budget.getByLabel('Hard budget in USD')).toHaveValue('0.00');
  await budget.getByRole('button',{name:'Calculate budget proposal'}).click();
  await expect(budget.getByRole('alert')).toContainText('Minimum feasible budget $315.00');
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  await budget.getByRole('alert').evaluate(el=>el.scrollIntoView({block:'center'}));
  await page.screenshot({path:info.outputPath('hard-budget-mobile.png'),animations:'disabled'});
  await budget.getByLabel('Coverage policy').selectOption('allow_shortages');
  const saved=nextResult(page);
  await budget.getByRole('button',{name:'Calculate budget proposal'}).click();
  expect((await (await saved).json()).summary.estimated_labor_cost).toBe(0);
  const proposal=page.getByRole('region',{name:'Adaptive plan review'});
  await expect(proposal.getByText('Hard cap $0.00', {exact:false})).toBeVisible();
  await proposal.getByRole('button',{name:'Compare tested budgets'}).click();
  await expect(proposal.getByRole('region',{name:'Tested budget trade-offs'}).getByText('Efficient')).toBeVisible();
});

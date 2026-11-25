import {readFile} from 'node:fs/promises';
import {test,expect,type Page} from '@playwright/test';
import {taskOrder} from '../src/study-allocation';

test('allocation balances start methods, task order and variants',()=>{
  const allocations = Array.from({length:12},(_,index)=>taskOrder(index+1));
  expect(allocations.filter(allocation=>allocation[0].arm==='structured')).toHaveLength(6);
  for (const allocation of allocations) {
    expect(new Set(allocation.map(task=>task.id)).size).toBe(6);
    for (const family of ['planning','wage_floor','repair']) {
      const pair = allocation.filter(task=>task.family===family);
      expect(new Set(pair.map(task=>task.arm)).size).toBe(2);
      expect(new Set(pair.map(task=>task.variant.code)).size).toBe(2);
    }
  }
  expect(new Set(allocations.map(allocation=>allocation[0].family)).size).toBe(3);
});

async function setup(page:Page,slot:number,events=true){
  const manifest = await page.request.get('/api/research/study');
  if(manifest.status()===404) {
    // The normal regression server deliberately has research mode disabled.
    // The rehearsal server exercises the real manifest as well as the shared planning paths.
    await page.route('**/api/research/study',route=>route.fulfill({json:{
      mode:'rehearsal',release_commit:null,source_fingerprint:'a'.repeat(64),protocol:'same-optimizer-v1',
    }}));
  } else expect((await manifest.json()).mode).toBe('rehearsal');
  await page.goto('/?study=1');
  await page.getByLabel('Engineering code').fill('E001');
  await page.getByLabel('Allocation slot').fill(String(slot));
  await page.getByLabel('Allow download of the local session summary').check();
  if(events) await page.getByLabel('Include timestamped action types').check();
  await page.getByText('I confirm this session is an engineering rehearsal').click();
  await page.getByRole('button',{name:'Set session allocation'}).click();
}

function start(page:Page){
  return page.getByRole('button',{name:'Open next task'}).click();
}

async function ask(page:Page,message:string){
  await page.getByLabel('Planning request').fill(message);
  await page.getByRole('button',{name:'Ask the planner'}).click();
}

async function skip(page:Page){
  await page.getByText('Facilitator controls').click();
  await page.getByText('Confirm participant asked to end').click();
  await page.getByRole('button',{name:'End incomplete'}).click();
  await expect(page.getByRole('button',{name:'Open next task'})).toBeVisible();
}

async function record(page:Page){
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button',{name:'Download session JSON'}).click();
  const file = await downloaded;
  return JSON.parse(await readFile((await file.path())!,'utf8'));
}

async function structuredPlan(page:Page,budget:string){
  const form = page.getByRole('button',{name:'Review entered requirements'}).locator('..');
  await form.getByLabel('Site',{exact:true}).selectOption('studio');
  await form.getByLabel('First date').fill('2026-02-05');
  await form.getByLabel('Last date').fill('2026-02-11');
  await form.getByLabel('Maximum wages in USD').fill(budget);
  await form.getByLabel('Coverage policy').selectOption('require_full_coverage');
  await form.getByRole('button',{name:'Review entered requirements'}).click();
}

for (const arm of ['structured','conversation'] as const) test(`${arm} review reaches the same real planner and cleans up`,async({page})=>{
  await setup(page,arm==='structured'?1:2,arm==='conversation');
  await start(page);
  await expect(page.getByRole('heading',{name:`Studio East · ${arm==='structured'?'Structured entry':'Conversation'}`})).toBeVisible();
  if (arm==='structured') {
    await structuredPlan(page,'350');
  } else {
    await ask(page,'Plan with a payroll ceiling from 2026-02-05 to 2026-02-11 at studio and require full coverage.');
    await expect(page.getByText('What exact USD wage cap',{exact:false})).toBeVisible();
    await page.getByText('Facilitator controls').click();
    await page.getByRole('button',{name:'Code necessary clarification'}).click();
    await ask(page,'$350.00');
  }
  await expect(page.getByRole('group',{name:'Reviewed requirements'})).toBeVisible();
  const proposal = page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname.endsWith('/adaptive/proposals'));
  await page.getByRole('button',{name:'Calculate reviewed plan'}).click();
  expect((await proposal).postDataJSON()).toMatchObject({location:'studio',start_date:'2026-02-05',horizon_days:7,
    budget_cents:35000,coverage_policy:'require_full_coverage'});
  const result = page.getByRole('region',{name:'Staffing proposal'});
  await expect(result).toContainText('$315.00 · 0 uncovered worker-intervals');
  await page.getByRole('button',{name:'Approve synthetic plan'}).click();
  await page.getByLabel('Understanding of the result').selectOption('4');
  await page.getByRole('button',{name:'Finish task'}).click();
  const report = await record(page);
  expect(report.release_commit===null||report.release_commit.length===40).toBe(true);
  expect(report.source_fingerprint).toMatch(/^[a-f0-9]{64}$/);
  expect(report).toMatchObject({participant:'E001',evidence:'automated_or_local_engineering',
    attempts:[{arm,task:'planning-A',outcome:'completed',understanding:4,final_plan_feasible:true}]});
  const measured = report.attempts[0];
  expect(measured.first_valid_spec_ms).toBeGreaterThan(0);
  expect(measured.first_valid_spec_ms).toBe(measured.checked_specifications[0].elapsed_ms);
  expect(measured.solver_pending_ms).toBeGreaterThan(0);
  expect(measured.elapsed_ms).toBeGreaterThan(measured.first_valid_spec_ms);
  if(arm==='conversation'){
    expect(measured.counts.clarification_needed).toBe(1);
    expect(measured.events.map((event:{kind:string})=>event.kind)).toContain('solver_wait');
    expect(JSON.stringify(measured)).not.toContain('payroll ceiling');
  }else expect(measured.events).toBeUndefined();
  expect((await (await page.request.get('/api/workspaces')).json()).workspaces).toEqual([]);
});

async function repairSetup(page:Page){
  await setup(page,2);
  await start(page);await skip(page);
  await start(page);await skip(page);
  await start(page);
  await ask(page,'Employee ID maria cannot work 2026-02-05; Employee ID jordan cannot work 2026-02-06.');
  await page.getByRole('button',{name:'Confirm both absences'}).click();
}

async function reviewPayments(page:Page,maria:string,jordan:string){
  await page.getByLabel('Release Maria Reed').check();
  await page.getByLabel('Release Jordan Green').check();
  await page.getByLabel('Cancellation pay for Maria Reed').fill(maria);
  await page.getByLabel('Cancellation pay for Jordan Green').fill(jordan);
  await page.getByRole('button',{name:'Review selected releases'}).click();
}

test('conversation study repair scores the whole specification and keeps a separate shift',async({page})=>{
  await repairSetup(page);
  await reviewPayments(page,'11.25','8.75');
  await expect(page.getByText('Confirmed cost if released: $20.00.')).toBeVisible();
  await page.getByRole('button',{name:'Authorize selected releases'}).click();
  await page.getByLabel('Repair wage cap in USD').fill('365');
  await page.getByLabel('Repair objective').selectOption('minimum_disruption');
  await page.getByLabel('Repair coverage').selectOption('required');
  await page.getByRole('button',{name:'Calculate named repair'}).click();
  const result = page.getByRole('region',{name:'Named repair result'});
  await expect(result).toContainText('$355.00 · 0 uncovered worker-intervals · 4 assignment edits');
  await page.getByRole('button',{name:'Approve synthetic repair'}).click();
  await page.getByRole('button',{name:'Finish task'}).click();
  const report = await record(page);
  expect(report.attempts.map((row:{outcome:string})=>row.outcome)).toEqual(['abandoned','abandoned','completed']);
  const repair = report.attempts[2];
  expect(repair.counts.wrongly_authorized_plan).toBeUndefined();
  expect(repair.checked_specifications.map((row:{kind:string})=>row.kind)).toEqual(['availability','release','repair']);
  expect(repair.checked_specifications[1].payments).toEqual([
    {worker_id:'maria',date:'2026-02-05',cents:1125},{worker_id:'jordan',date:'2026-02-06',cents:875},
  ]);
  expect(repair.first_valid_spec_ms).toBe(repair.checked_specifications[2].elapsed_ms);
  expect(repair.first_valid_spec_ms).toBeGreaterThan(repair.checked_specifications[0].elapsed_ms);
  expect((await (await page.request.get('/api/workspaces')).json()).workspaces).toEqual([]);
});

test('a studied infeasible specification is accepted as valid before correction',async({page})=>{
  await setup(page,2);
  await start(page);await skip(page);
  await start(page);
  await structuredPlan(page,'314.99');
  await page.getByRole('button',{name:'Calculate reviewed plan'}).click();
  await expect(page.getByText('Minimum feasible budget $315.00.')).toBeVisible();
  await structuredPlan(page,'315.00');
  await page.getByRole('button',{name:'Calculate reviewed plan'}).click();
  await page.getByRole('button',{name:'Approve synthetic plan'}).click();
  await page.getByRole('button',{name:'Finish task'}).click();
  const report = await record(page);
  const attempt = report.attempts[1];
  expect(attempt.checked_specifications).toMatchObject([
    {kind:'staffing',result:'infeasible',minimum_budget_cents:31500,fields:{budget_cents:31499}},
    {kind:'staffing',result:'feasible',fields:{budget_cents:31500}},
  ]);
  expect(attempt.first_valid_spec_ms).toBe(attempt.checked_specifications[0].elapsed_ms);
});

test('a wrong confirmed cancellation is distinguished from an approved plan',async({page})=>{
  await repairSetup(page);
  await reviewPayments(page,'0','8.75');
  await page.getByRole('button',{name:'Authorize selected releases'}).click();
  await expect(page.getByRole('button',{name:'Calculate named repair'})).toBeVisible();
  await skip(page);
  const report = await record(page);
  const repair = report.attempts[2];
  expect(repair.outcome).toBe('abandoned');
  expect(repair.first_valid_spec_ms).toBeNull();
  expect(repair.counts.wrong_authorization_attempt).toBe(1);
  expect(repair.counts.wrongly_confirmed_release).toBe(1);
  expect(repair.counts.wrongly_authorized_plan).toBeUndefined();
  expect((await (await page.request.get('/api/workspaces')).json()).workspaces).toEqual([]);
});

import {test, expect, type Page} from '@playwright/test';

import {seed} from './adaptive-fixture';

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

test('a wage clarification keeps site and dates and retires the prior review',async ({page})=>{
  await seed(page);
  await page.goto('/');
  const input = page.getByLabel('Your question');
  const ask = page.getByRole('button',{name:'Ask',exact:true});
  await input.fill('Plan with a payroll ceiling from 2026-02-05 to 2026-02-11 at studio and require full coverage.');
  await ask.click();
  await expect(page.getByRole('log')).toContainText('What exact USD wage cap');
  const latestReview = page.getByRole('button',{name:'Review hard budget',exact:true});
  await expect(latestReview).toHaveCount(0);
  await input.fill('$314.99');
  await ask.click();
  await expect(latestReview).toBeVisible();
  await input.fill('Actually make that $315.00.');
  await ask.click();
  await expect(page.getByRole('log')).toContainText('I updated the paid-wage cap.');
  await expect(latestReview).toHaveCount(1);
  await latestReview.click();
  const budget = page.getByRole('region',{name:'Hard-budget planning'});
  await expect(budget.getByLabel('Hard budget in USD')).toHaveValue('315.00');
  await expect(budget).toContainText('from 2026-02-05 to 2026-02-11');
  const saved = nextResult(page);
  await budget.getByRole('button',{name:'Calculate budget proposal'}).click();
  const result = await (await saved).json();
  expect(result.scope).toMatchObject({location:'studio',start:'2026-02-05',end:'2026-02-11'});
  expect(result.summary.estimated_labor_cost).toBe(315);
  expect(result.summary.uncovered_worker_slots).toBe(0);
  expect(result.run.formulation.requirements.find((row:{field:string})=>row.field==='budget_cents').value).toBe(31500);
});

test('structured wage review selects the same site and hard limits as chat',async ({page})=>{
  await seed(page);
  await page.goto('/');
  await nav(page,'Generate plan');
  await page.getByText('Review budget and coverage',{exact:true}).click();
  const budget = page.getByRole('region',{name:'Hard-budget planning'});
  await budget.getByLabel('Planning location').selectOption('studio');
  await budget.getByLabel('Planning start').fill('2026-02-05');
  await budget.getByLabel('Horizon days').fill('7');
  await budget.getByLabel('Hard budget in USD').fill('314.99');
  await budget.getByRole('button',{name:'Calculate budget proposal'}).click();
  await expect(budget.getByRole('alert')).toContainText('Minimum feasible budget $315.00');
  await budget.getByLabel('Hard budget in USD').fill('315.00');
  const saved = nextResult(page);
  await budget.getByRole('button',{name:'Calculate budget proposal'}).click();
  const result = await (await saved).json();
  expect(result.scope).toMatchObject({location:'studio',start:'2026-02-05',end:'2026-02-11'});
  expect(result.summary).toMatchObject({estimated_labor_cost:315,uncovered_worker_slots:0});
});

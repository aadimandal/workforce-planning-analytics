import { expect, test, type Page } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const fixture = resolve('../data/sample/coffee_shop_sales.xlsx');
const configuration = resolve('../configs/coffee_shop_demo.json');
type Fact = { run_id: string; metric: string; value: number; scope: { location: string | null } };
type Answer = { run_id: string; facts: Fact[]; download_url: string };
type ForecastBucket = { location_id: string; prediction: number };
type Shift = { location_id: string; estimated_labor_cost: number; paid_hours: number; headcount: number };
type Plan = { run_id: string; summary: Record<string, number>; forecast: ForecastBucket[]; shifts: Shift[] };

const navigate = (page: Page, name: string) =>
  page.getByRole('navigation').getByRole('button', { name, exact: true }).click();
const metrics = (answer: Answer): Record<string, number> =>
  Object.fromEntries(answer.facts.filter(fact => fact.run_id === answer.run_id).map(fact => [fact.metric, fact.value]));

async function ask(page: Page, message: string): Promise<Answer> {
  await page.getByLabel('Your question').fill(message);
  const result = page.waitForResponse(response =>
    new URL(response.url()).pathname === '/api/chat' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  const response = await result;
  expect(response.ok()).toBe(true);
  return response.json();
}

test('coffee workbook, dashboard, scenarios and scoped chat reconcile', async ({ page }) => {
  test.setTimeout(240_000);
  await page.goto('/');
  await navigate(page, 'Business configuration');
  await page.getByLabel('Choose configuration JSON').setInputFiles(configuration);
  await page.getByRole('button', { name: 'Apply configuration' }).click();
  await navigate(page, 'Import data');
  await page.getByLabel('Or upload a raw sales/booking export').setInputFiles(fixture);
  await page.getByRole('combobox', { name: 'time column', exact: true }).selectOption('transaction_time');
  await page.getByRole('combobox', { name: 'location column', exact: true }).selectOption('store_location');
  await page.getByRole('combobox', { name: 'quantity column', exact: true }).selectOption('transaction_qty');
  await page.getByLabel('Date format').selectOption('Year-month-day with seconds');
  await page.getByRole('button', { name: 'Build demand' }).click();
  await page.getByRole('button', { name: 'Use this dataset' }).click();
  await expect(page.getByRole('heading', { name: 'Active demand' })).toBeVisible();
  await navigate(page, 'Generate plan');
  const result = page.waitForResponse(r => r.url().endsWith('/results') && r.ok(), { timeout: 120_000 });
  await page.locator('article').getByRole('button', { name: 'Generate plan' }).click();
  const plan: Plan = await (await result).json();
  const expected = { demand_units: 297, paid_hours: 165, estimated_labor_cost: 3354, uncovered_worker_slots: 0 };
  expect(plan.summary).toMatchObject(expected);
  const ledger = page.getByRole('region', { name: 'Plan summary' });
  await expect(ledger).toContainText('$3,354');
  await expect(ledger).toContainText('Covered');
  await expect(page.locator('p.hint code')).toHaveText(plan.run_id);
  await expect(page.getByText(/Demand 297 .* Paid hours 165/)).toBeVisible();
  const schedule = page.getByRole('region', { name: 'Role-level staffing schedule' });
  await expect(schedule).toContainText('barista');
  await expect(schedule.locator('tbody tr')).toHaveCount(plan.forecast.length);
  const downloaded = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download Excel schedule' }).click();
  const path = await (await downloaded).path();
  expect(path).toBeTruthy();
  const dashboardWorkbook = await readFile(path!);
  await page.getByRole('button', { name: 'Compare planning protection' }).click();
  const scenario = page.getByLabel('Review a protection scenario');
  await expect(scenario).toBeVisible({ timeout: 90_000 });
  await scenario.selectOption('Conservative');
  await expect(page.getByRole('link', { name: 'Download Conservative scenario workbook' })).toBeVisible();

  await navigate(page, 'Ask the planner');
  const all = await ask(page, 'Give me total demand, labor cost and paid hours for the next 3 days.');
  expect(all.run_id).toBe(plan.run_id);
  expect(metrics(all)).toMatchObject(expected);
  await expect(page.locator('.chat-msg.planner').last()).toContainText('$3,354');
  const replyWorkbook = await page.request.get(all.download_url);
  expect(replyWorkbook.ok()).toBe(true);
  expect((await replyWorkbook.body()).equals(dashboardWorkbook)).toBe(true);

  const north = await ask(page, 'What about the North location?');
  expect(north.run_id).toBeTruthy();
  expect(north.run_id).not.toBe(all.run_id);
  for (const fact of north.facts) {
    expect(fact.run_id).toBe(north.run_id);
    expect(fact.scope.location).toBe('North');
  }
  const northForecast = plan.forecast.filter(row => row.location_id === 'North');
  const northShifts = plan.shifts.filter(row => row.location_id === 'North');
  expect(metrics(north)).toMatchObject({
    demand_units: northForecast.reduce((sum, row) => sum + row.prediction, 0),
    estimated_labor_cost: northShifts.reduce((sum, row) => sum + row.estimated_labor_cost, 0),
    paid_hours: northShifts.reduce((sum, row) => sum + row.paid_hours * row.headcount, 0),
  });
  const noLead = await ask(page, 'What if I reduce shift lead staffing to zero?');
  expect(noLead.run_id).not.toBe(north.run_id);
  // One lead is required throughout each open half hour at North.
  expect(metrics(noLead).uncovered_worker_slots).toBe(northForecast.length);
  const gaps = await ask(page, 'How many workers are missing?');
  expect(gaps.run_id).toBe(noLead.run_id);
  expect(metrics(gaps).uncovered_worker_slots).toBe(90);

  // Reopen the earlier North reply after the manager has already changed the role cap.
  const northReply = page.locator('.chat-msg.planner').filter({
    has: page.getByText('Planning run ' + north.run_id, { exact: true }),
  });
  await northReply.getByRole('button', { name: 'Open planning result' }).click();
  await expect(page.locator('p.hint code')).toHaveText(north.run_id);
  const wages = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
  await expect(ledger).toContainText(wages.format(metrics(north).estimated_labor_cost));
  await expect(schedule.locator('tbody tr')).toHaveCount(northForecast.length);
  await expect(schedule.locator('tbody')).toContainText('North');
  await expect(schedule.locator('tbody')).not.toContainText('South');
  await expect(page.getByRole('link', { name: 'Download Excel schedule' })).toHaveAttribute('href', north.download_url);
});

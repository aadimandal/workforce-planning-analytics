import { test, expect } from '@playwright/test';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
const exec = promisify(execFile);
test('review operational evidence and approve only a validated, compared policy', async ({
  page,
}) => {
  test.setTimeout(240_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { stdout } = await exec(
    'python',
    ['examples/inference_workflows.py', '--api', 'http://127.0.0.1:18000', '--explorer'],
    { cwd: '..', timeout: 120_000 },
  );
  const link = new URL(stdout.split('\n').find(line => line.startsWith('http://'))!);
  const api = '/api/operations/v1/workspaces/' + link.searchParams.get('workspace');
  const preview = api + '/previews/' + link.searchParams.get('preview');
  const active = async () => (await page.request.get(api + '/configuration')).json();
  await page.goto('/' + link.search + link.hash);
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const table = (name: string) => page.getByRole('table', { name, exact: true });
  const inspect = async (name: string) => button('Inspect ' + name + ' row 1').click();
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
  await expect.poll(() => new URL(page.url()).hash).toBe('');
  const original = await page.request.get(preview);
  expect(original.ok()).toBe(true);
  const baseline = await original.json();
  await button('Demand Forecasts').click();
  await inspect('Demand by planning bucket');
  await expect(page.getByRole('complementary', { name: 'Result inspector' })).toContainText(
    'Demand estimate',
  );
  await page.getByRole('combobox', { name: 'Demand measure', exact: true }).selectOption('food');
  await expect(table('Demand by planning bucket')).toContainText('food');
  await page.getByRole('combobox', { name: 'Demand measure', exact: true }).selectOption('');
  await button('Product Mix').click();
  await page.getByRole('combobox', { name: 'Product group', exact: true }).selectOption('sandwich');
  await page.getByRole('combobox', { name: 'Product', exact: true }).selectOption('turkey');
  await inspect('Product shares');
  await expect(table('Product shares')).toContainText('historical share');
  await expect(table('Actual versus predicted')).toContainText('actual');
  await page.getByText('Historical shares by observation date', { exact: true }).click();
  await expect(table('Observed and estimated shares')).toContainText('observed share');
  await expect(table('Forecast uncertainty')).toContainText('p90');
  await page.getByText('Aggregate reconciliation and joint scenarios', { exact: true }).click();
  await expect(table('Joint draws')).toContainText('total');
  await expect(table('Error distribution')).toContainText('buckets');
  await button('Edit this assumption').click();
  await page.getByLabel('Draft value').fill('37');
  await button('Save to draft').click();
  await button('Validate draft').click();
  await button('Preview proposed plan').click();
  await expect(table('Whole-run outcomes')).toContainText('Proposal');
  await page.getByText('Compare product allocations', { exact: true }).click();
  await expect(table('Compare product allocations')).toContainText('proposal share');
  await button('Discard draft').click();
  await expect(table('Whole-run outcomes')).toHaveCount(0);
  expect((await active()).revision).toBe(1);
  await button('Queue Analysis').click();
  await inspect('Throughput bursts');
  const inspector = page.getByRole('complementary', { name: 'Result inspector' });
  await expect(inspector).toContainText('Observed burst');
  await page.getByText('Completion timeline and gaps', { exact: true }).click();
  await expect(table('Transaction completions')).toContainText('time');
  await expect(table('Inter-completion gaps')).toContainText('from seconds');
  await inspect('Candidate throughput plateaus');
  await expect(inspector).toContainText('Calculation evidence');
  await expect(table('Conditional service-time estimates')).toContainText('conditional service seconds');
  await button('Inspect station assumptions').click();
  await button('Edit this assumption').click();
  await page.getByLabel('Draft value').fill('0');
  await button('Save to draft').click();
  await button('Validate draft').click();
  await expect(page.getByRole('alert')).toContainText('service_seconds');
  await expect(button('Preview proposed plan')).toBeDisabled();
  await page.getByLabel('Draft value').fill('60');
  await button('Save to draft').click();
  await button('Validate draft').click();
  await button('Preview proposed plan').click();
  await expect(table('Whole-run outcomes')).toContainText('Baseline');
  await page.getByText('Compare staffing requirements', { exact: true }).click();
  await expect(table('Compare staffing requirements')).toContainText('proposal required headcount');
  await page.getByRole('combobox', { name: 'Scenario', exact: true }).selectOption('proposal');
  await button('Inspect station assumptions').click();
  await expect(inspector).toContainText('60');
  expect((await active()).revision).toBe(1);
  await button('Optimized Shifts').click();
  await inspect('Optimized role shifts');
  await expect(inspector).toContainText('Optimized shift');
  await button('Costs and Service Levels').click();
  await inspect('Post-optimization service levels');
  await expect(inspector).toContainText('target met');
  await button('Approve and apply proposal').click();
  await expect(page.getByText('Opened the active configuration at revision 2.')).toBeVisible();
  const approved = await active();
  expect(approved.revision).toBe(2);
  expect(
    approved.configuration.period_types.lunch.policy.stations.checkout.assumptions.service_seconds,
  ).toBe(60);
  expect(await (await page.request.get(preview)).json()).toEqual(baseline);
  await page.goto('/' + link.search);
  await button('Staffing Requirements').click();
  await inspect('Required and scheduled slots');
  await inspector
    .getByRole('button', { name: /Inspect sandwich demand/ })
    .first()
    .click();
  await expect(table('Demand by planning bucket')).toContainText('sandwich');
  await inspect('Demand by planning bucket');
  await button('Review food product allocation').click();
  await expect(table('Product shares')).toBeVisible();
  await button('Edit draft').click();
  await page.getByLabel('Draft value').fill('4');
  await button('Save to draft').click();
  await button('Validate draft').click();
  await expect(page.getByRole('alert')).toContainText('Revision conflict');
  await button('Reload active policy and discard old edits').click();
  await expect(page.getByText('Opened the active configuration at revision 2.')).toBeVisible();
  expect(errors).toEqual([]);
});

import {expect, test} from '@playwright/test';

test('a dated forecast keeps its role and date through targeted scope clarification', async ({page}) => {
  await page.goto('/');
  const intro = await page.request.post('/api/chat/intro', {data:{}});
  expect(intro.ok()).toBeTruthy();
  const {data} = await intro.json() as {data:{plan_start:string; locations:string[]; roles:string[]}};
  const [site] = data.locations;
  const [role] = data.roles;
  const question = page.getByLabel('Your question');

  await question.fill(`Forecast demand there on ${data.plan_start} for role ${role}.`);
  await page.getByRole('button', {name:'Ask', exact:true}).click();
  await expect(page.getByText('Which location should I use? I kept the date and any role you supplied.')).toBeVisible();
  await expect(page.getByText('Requirements to review', {exact:true})).toBeVisible();
  await page.getByRole('button', {name:site, exact:true}).click();
  await expect(page.getByText('Verified requirements', {exact:true})).toBeVisible();
  await expect(page.getByText(`This is site demand used for the ${role} role`, {exact:false})).toBeVisible();
  await expect(page.getByRole('button', {name:'Open planning result'})).toHaveCount(0);
  await expect(page.getByRole('link', {name:'Download this schedule (Excel)'})).toHaveCount(0);
});

import {expect, test} from '@playwright/test';

test('unsupported business and named requests stay artifact-free while historical weeks work without AI', async ({page}, info) => {
  await page.goto('/');
  await expect(page.getByText('Built-in planner (no AI model)')).toBeVisible();
  const composer = page.getByLabel('Your question');
  const qs = ['I run a bakery, plan staff for Christmas week', 'Schedule Maria and John only on weekends', 'Last week'];
  const replies = [];
  for (const question of qs) {
    await composer.fill(question);
    const pending = page.waitForResponse(response => new URL(response.url()).pathname === '/api/chat' && response.ok());
    await composer.press('Enter');
    replies.push(await (await pending).json());
  }
  const [bakery, people, history] = replies;
  expect(bakery.reply).toContain('workspace for bakery');
  expect(bakery.reply).toContain('is outside the available planning window');
  expect(people.reply).toContain('cannot schedule named employees such as Maria and John');
  for (const result of [bakery, people]) {
    expect(result).toMatchObject({engine:'rules', run_id:null, download_url:null, facts:[], blocks:[]});
  }
  expect(history.source_evidence.selection).toMatchObject({start:'2026-04-20', end:'2026-04-26'});
  await expect(page.locator('.chat-msg.planner').last()).toContainText('Observed demand across all locations');
  await page.screenshot({path:info.outputPath('published-no-model-intent-qa.png'), animations:'disabled'});
});

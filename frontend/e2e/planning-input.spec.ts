import {test,expect,type Page} from '@playwright/test';

const configuration = {
  bucket_minutes: 30,
  operating_hours: Object.fromEntries(Array.from({length: 7}, (_, day) => [String(day), '08:00-12:00'])),
  roles: [{role_id:'trainer',hourly_cost:18,maximum_headcount:8},{role_id:'manager',hourly_cost:25,maximum_headcount:1}],
  coverage_rules: [{role_id:'trainer',type:'ratio',demand_units_per_worker:5},{role_id:'manager',type:'static',minimum_headcount:1}],
  fixed_coverage_windows: [],
  shift_constraints: {minimum_hours:2,maximum_hours:4,start_increment_minutes:30},
  backtest_settings: {models:['seasonal_median'],metric:'mae',folds:2,training_days:28,evaluation_horizon_days:7,forecast_days:7},
};

function fixture(omitFirst = false) {
  const rows = ['location_id,bucket_start,demand_units'];
  for (let day = 0; day < 56; day++) {
    const date = new Date(Date.UTC(2026, 0, 12 + day)).toISOString().slice(0, 10);
    for (const [site, base] of [['north', 6], ['south', 10]] as const) {
      for (let slot = 0; slot < 8; slot++) {
        if (omitFirst && day === 0 && site === 'north' && slot === 0) continue;
        const hour=String(8 + Math.floor(slot/2)).padStart(2,'0');
        rows.push([site, date+` ${hour}:${slot%2?'30':'00'}`, base + day%7 + slot%4].join(','));
      }
    }
  }
  return {name:'interval-observations.csv',mimeType:'text/csv',buffer:Buffer.from(rows.join('\n'))};
}

function nav(page: Page, name: string) {
  return page.getByRole('navigation',{name:'Main navigation'}).getByRole('button',{name,exact:true}).click();
}

test('approval blocks a missing interval and pins chat, planning and restored artifacts to the reviewed input', async ({page}, info) => {
  await page.setViewportSize({width:1440,height:960});
  await page.goto('/');
  await nav(page,'Business configuration');
  await page.getByLabel('Choose configuration JSON').setInputFiles({
    name:'training-configuration.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(configuration)),
  });
  await page.getByRole('button',{name:'Apply configuration',exact:true}).click();
  await nav(page,'Import data');
  const review = page.getByRole('region',{name:'Planning input review'});
  async function uploadAndAssess(omitFirst: boolean) {
    await page.getByLabel('Ready-to-use demand CSV/XLSX').setInputFiles(fixture(omitFirst));
    await page.getByRole('button',{name:'Use this dataset'}).click();
    await review.getByText('Review and approve an input',{exact:true}).click();
    await review.getByLabel('Business timezone').fill('America/Indiana/Indianapolis');
    await review.getByLabel('Demand definition').fill('Training bookings accepted during each open interval');
    await review.getByLabel('Demand units').fill('bookings');
    for (const location of ['north', 'south']) {
      const window = review.getByRole('group',{name:location+' observations'});
      await window.getByLabel('First observed date').fill('2026-01-12');
      await window.getByLabel('Last observed date').fill('2026-03-08');
    }
    await review.getByRole('button',{name:'Check planning readiness'}).click();
  }
  await uploadAndAssess(true);
  await expect(review).toContainText('1 open intervals are absent');
  await expect(review.getByRole('button',{name:'Approve planning input'})).toHaveCount(0);
  await uploadAndAssess(false);
  await expect(review).toContainText('Ready to approve with the saved configuration');
  await review.evaluate(element=>element.scrollIntoView({block:'start'}));
  await page.screenshot({path:info.outputPath('planning-readiness-desktop.png'),animations:'disabled'});
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  await review.getByRole('button',{name:'Approve planning input'}).evaluate(element=>element.scrollIntoView({block:'center'}));
  await page.locator('.studio-main').evaluate(element=>{element.scrollTop-=48;});
  await page.screenshot({path:info.outputPath('planning-readiness-mobile.png'),animations:'disabled'});
  await page.setViewportSize({width:1440,height:960});
  await review.getByRole('button',{name:'Approve planning input'}).click();
  await expect(review).toContainText('Approved input v1');
  await nav(page,'Generate plan');
  const completed = page.waitForResponse(response => response.ok()&&response.url().endsWith('/results'));
  await page.locator('article').getByRole('button',{name:'Generate plan'}).click();
  const plan = await (await completed).json();
  expect(plan.summary).toMatchObject({demand_units:1400,paid_hours:225.5,estimated_labor_cost:4451});
  await expect(page.getByText('Approved planning input v1')).toBeVisible();
  await nav(page,'Ask the planner');
  const chatbot = page.waitForResponse(response => response.ok()&&new URL(response.url()).pathname==='/api/chat');
  await page.getByLabel('Your question').fill('For next week across all locations, give me total demand, wages and paid hours.');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  const reply = await (await chatbot).json();
  expect(reply.run_id).toBe(plan.run_id);
  expect(reply.planning_input_id).toBe(plan.run.planning_input.id);
  const workbook = await (await page.request.get(reply.download_url)).body();
  await page.reload();
  await page.getByRole('button',{name:/^Open For next week across all locations/}).click();
  await expect(page.getByRole('link',{name:'Download this schedule (Excel)'})).toBeVisible();
  const recovered = await page.request.get(reply.download_url);
  expect(recovered.ok()).toBe(true);
  expect((await recovered.body()).equals(workbook)).toBe(true);
});

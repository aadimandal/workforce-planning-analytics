import { test, expect, type Page } from '@playwright/test';
import { readFile } from 'node:fs/promises';

const jsonFile = (value: unknown) => ({ name: 'settings.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(value)) });
const csvFile = (name: string, text: string) => ({ name, mimeType: 'text/csv', buffer: Buffer.from(text) });
const nav = async (page: Page, name: string) => {
  const button = page.getByRole('navigation').getByRole('button', {name, exact:true});
  if (await page.getByRole('button',{name:'Open sidebar'}).isVisible() && !await button.isVisible()) {
    await page.getByRole('button',{name:'Open sidebar'}).click();
  }
  await button.click();
};

const history = ['location_id,bucket_start,demand_units'];
for (let i = 0; i < 35; i++) {
  const day = new Date(Date.UTC(2026, 0, 5 + i)).toISOString().slice(0, 10);
  for (const clock of ['14:00', '14:30']) history.push([ 'shop', day + ' ' + clock, 2 + i % 7 ].join(','));
}

for (const schema of ['current', 'legacy']) {
  test(schema + ' configuration round trip through planning, scenarios and export', async ({page}) => {
    const errors: string[] = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto('/');
    await nav(page, 'Business configuration');
    const configuration = {
      bucket_minutes: 30, operating_hours: Object.fromEntries(Array.from({length:7}, (_,i)=>[i,'14:00-15:00'])),
      roles: [{role_id:'Coach', hourly_cost:15,maximum_headcount:2}],
      coverage_rules: [{role_id:'Coach',type:'static',minimum_headcount:1}],
      ...(schema === 'legacy' ? {role_definitions:{key:{name:'Coach',hourly_cost:19,maximum_headcount:2,rule_type:'static',minimum_headcount:1,extra:'legacy'}}} : {}),
      shift_constraints:{minimum_hours:1,maximum_hours:1,start_increment_minutes:30},
      backtest_settings:{models:['holt_winters'],folds:1,training_days:14,evaluation_horizon_days:7,forecast_days:1},
      future_settings:{value:42}
    };
    const upload = page.getByLabel('Choose configuration JSON');
    await upload.setInputFiles(jsonFile(configuration));
    await page.getByRole('button',{name:'Apply configuration'}).click();
    const cost = page.getByLabel('Hourly cost');
    await expect(cost).toHaveValue(schema==='legacy'?'19':'15');
    await cost.fill('27');
    await page.getByText('Closures and special hours', {exact:true}).click();
    await page.getByLabel('Closed date', {exact:true}).fill('2026-02-09');
    await page.getByRole('button',{name:'Add closed date'}).click();
    await page.getByLabel('Special date').fill('2026-02-09');
    await page.getByLabel('Open',{exact:true}).fill('14:00');
    await page.getByLabel('Close',{exact:true}).fill('15:00');
    await page.getByRole('button',{name:'Save special hours'}).click();
    const download = page.waitForEvent('download');
    await page.getByRole('button',{name:'Export current configuration'}).click();
    const exported = JSON.parse(await readFile((await (await download).path())!, 'utf8'));
    expect(exported.future_settings).toEqual(configuration.future_settings);
    expect(exported.closed_dates).toEqual(['2026-02-09']);
    expect(exported.special_operating_hours['2026-02-09']).toBe('14:00-15:00');
    if (schema==='legacy') expect(exported.roles).toEqual(configuration.roles);
    if (schema==='legacy') expect(exported.role_definitions.key).toMatchObject({extra:'legacy',hourly_cost:27});
    await upload.setInputFiles(jsonFile(exported));
    await page.getByRole('button',{name:'Apply configuration'}).click();
    await nav(page, 'Demand & risk');
    await page.getByLabel('Demand risk').selectOption('Conservative');
    await page.getByText('Advanced forecasting settings',{exact:true}).click();
    await expect(page.getByLabel('Holt-Winters weekly seasonal')).toBeChecked();
    await nav(page, 'Import data');
    await page.getByLabel('Ready-to-use demand CSV/XLSX').setInputFiles(csvFile('history.csv',history.join('\n')));
    await page.getByRole('button',{name:'Use this dataset'}).click();
    await expect(page.getByRole('heading',{name:'Active demand'})).toBeVisible();
    await page.getByLabel('Ready-to-use demand CSV/XLSX').setInputFiles(csvFile('broken.csv','wrong\n1'));
    await expect(page.getByRole('alert')).toContainText('Replacement not ready');
    await nav(page,'Generate plan');
    await expect(page.locator('article').getByRole('button',{name:'Generate plan'})).toBeDisabled();
    await nav(page,'Import data');
    await page.getByRole('button',{name:'Continue with previous dataset'}).click();
    await nav(page,'Generate plan');
    const result = page.waitForResponse(r=>r.url().endsWith('/results') && r.ok());
    await page.locator('article').getByRole('button',{name:'Generate plan'}).click();
    const plan = await (await result).json();
    expect(plan.model).toBe('holt_winters');
    expect(plan.forecast[0].confidence_quantile).toBe(.9);
    expect(plan.estimated_labor_cost).toBe(27);
    await expect(page.getByRole('region',{name:'Role-level staffing schedule'})).toContainText('1 / 1');
    const schedule = page.getByRole('region',{name:'Role-level staffing schedule'});
    await schedule.getByRole('combobox', {name:'Date',exact:true}).selectOption('2026-02-09');
    await schedule.getByRole('combobox', {name:'Role',exact:true}).selectOption('Coach');
    await expect(schedule.locator('tbody tr')).toHaveCount(2);
    await page.getByRole('button',{name:'Compare planning protection'}).click();
    const selector = page.getByLabel('Review a protection scenario');
    for (const label of ['Typical','Cautious','Conservative']) {
      const response = page.waitForResponse(r => r.url().endsWith('/scenarios/' + label) && r.ok());
      await selector.selectOption(label);
      const scenario = await (await response).json();
      expect(scenario.label).toBe(label);
      expect(scenario.run_id).toBeTruthy();
      expect(scenario.download_url).toBe('/api/runs/' + scenario.run_id + '/workbook');
      const link = page.getByRole('link',{name:'Download '+label+' scenario workbook'});
      await expect(link).toHaveAttribute('href',scenario.download_url);
      const event = page.waitForEvent('download');
      await link.click();
      const bytes = await readFile((await (await event).path())!);
      expect(bytes.subarray(0,2).toString()).toBe('PK');
      const fromRun = await page.request.get(scenario.download_url);
      expect(fromRun.ok()).toBe(true);
      expect(bytes.equals(await fromRun.body())).toBe(true);
    }
    await nav(page,'Business configuration');
    await cost.fill('28');
    await nav(page,'Results');
    await expect(page.getByRole('alert')).toContainText('earlier data or settings');
    expect(errors).toEqual([]);
  });
}

test('portable mapping, changed columns, stale edit and candidate invalidation', async ({page,context})=>{
  async function raw(target:Page, text='when,qty\n2026-01-05 14:00,4') {
    await target.goto('/');
    await nav(target,'Import data');
    await target.getByLabel('Or upload a raw sales/booking export').setInputFiles(csvFile('sales.csv',text));
    await expect(target.getByRole('heading',{name:'Map columns'})).toBeVisible();
  }
  await raw(page);
  await page.getByLabel('quantity column').selectOption('qty');
  await page.getByLabel('Mapping name').fill('Weekly sales');
  async function save(target:Page, action='Save and export mapping') {
    const event = target.waitForEvent('download');
    await target.getByRole('button',{name:action}).click();
    return JSON.parse(await readFile((await (await event).path())!, 'utf8'));
  }
  const original = await save(page);
  const other = await context.newPage();
  await raw(other);
  await other.getByRole('button',{name:'Reload saved mapping'}).click();
  await expect(other.getByLabel('Mapping name')).toHaveValue('Weekly sales');
  await other.getByLabel('Mapping name').fill('Updated profile');
  await save(other);
  await page.getByLabel('Mapping name').fill('Local edits');
  await page.getByRole('button',{name:'Save and export mapping'}).click();
  expect((await save(page,'Save current edits as new')).name).toBe('Local edits');
  // Reloading in another tab restores the same workspace. Its replacement
  // makes the first tab's raw candidate stale, while mapping JSON stays portable.
  await page.getByRole('button',{name:'Build demand'}).click();
  await expect(page.getByRole('alert')).toContainText('Candidate settings changed');
  await raw(page);
  await page.getByLabel('Import mapping JSON').setInputFiles(jsonFile(original));
  await expect(page.getByLabel('Mapping name')).toHaveValue('Weekly sales');
  await page.getByRole('button',{name:'Build demand'}).click();
  await expect(page.getByRole('button',{name:'Use this dataset'})).toBeVisible();
  await page.getByLabel('quantity column').selectOption('');
  await expect(page.getByRole('button',{name:'Use this dataset'})).toHaveCount(0);
  await raw(other,'date,total\n2026-01-05,1');
  await other.getByLabel('Import mapping JSON').setInputFiles(jsonFile(original));
  await expect(other.getByRole('alert')).toContainText('Missing source columns');
});

test('ambiguous local dates require confirmation before activation', async ({page})=>{
  await page.goto('/');
  await nav(page,'Import data');
  await page.getByLabel('Or upload a raw sales/booking export').setInputFiles(
    csvFile('ambiguous.csv','when\n03/04/2026 14:00'));
  const confirm = page.getByLabel('I confirmed the date order');
  await expect(confirm).toBeVisible();
  await page.getByRole('button',{name:'Build demand'}).click();
  await expect(page.getByRole('alert')).toContainText(/confirm/i);
  await page.getByRole('combobox',{name:'Date order',exact:true}).selectOption('true');
  await confirm.check();
  await page.getByRole('button',{name:'Build demand'}).click();
  await expect(page.getByRole('button',{name:'Use this dataset'})).toBeVisible();
  await page.getByRole('button',{name:'Use this dataset'}).click();
  await expect(page.getByRole('heading',{name:'Active demand'})).toBeVisible();
});

test('location rules, fixed windows and calendar settings survive export', async ({page},info)=>{
  await page.goto('/');
  await nav(page,'Business configuration');
  await page.getByRole('button',{name:'Add role',exact:true}).click();
  await page.locator('.role').last().getByRole('textbox').fill('Reception');
  await page.getByRole('button',{name:'Add coverage rule',exact:true}).click();
  await page.getByText('Fixed coverage windows',{exact:true}).click();
  await page.getByRole('button',{name:'Add coverage window'}).click();
  const window = page.getByRole('group',{name:'Coverage window 1'});
  await window.getByRole('textbox',{name:'Name',exact:true}).fill('Opening');
  await window.getByLabel('Reception').check();
  await window.getByLabel('Sunday').uncheck();
  await page.getByText('Location-specific settings',{exact:true}).click();
  await page.getByLabel('Location ID').fill('East');
  await page.getByRole('button',{name:'Add location',exact:true}).click();
  const site = page.getByRole('group',{name:'East',exact:true});
  await site.getByLabel('Use different operating hours').check();
  await site.getByLabel('Monday hours').fill('10:00-15:00');
  await site.getByLabel('Use different recurring closures').check();
  await site.getByLabel('Closed every Tuesday').check();
  await site.getByText('Location calendar exceptions', {exact:true}).click();
  await site.getByLabel('Use different closed dates', {exact:true}).check();
  await site.getByLabel('Closed date', {exact:true}).fill('2026-05-04');
  await site.getByRole('button', {name:'Add closed date', exact:true}).click();
  await site.getByLabel('Use different closed date ranges').check();
  await site.getByLabel('First closed date').fill('2026-05-09');
  await site.getByLabel('Last closed date').fill('2026-05-12');
  await site.getByRole('button', {name:'Add closed range'}).click();
  await site.getByLabel('Use different special hours').check();
  await site.getByLabel('Special date').fill('2026-05-10');
  await site.getByRole('button', {name:'Save special hours'}).click();
  await site.getByLabel('Use different coverage rules').check();
  await site.getByRole('button',{name:'Add location rule'}).click();
  const rule = site.getByRole('group').last();
  await rule.getByRole('combobox',{name:'Role',exact:true}).selectOption('Reception');
  await rule.getByRole('spinbutton',{name:'Minimum staff'}).fill('3');
  const event = page.waitForEvent('download');
  await page.getByRole('button',{name:'Export current configuration'}).click();
  const config = JSON.parse(await readFile((await (await event).path())!, 'utf8'));
  expect(config.location_overrides.East.operating_hours['0']).toBe('10:00-15:00');
  expect(config.location_overrides.East.closed_weekdays).toContain(1);
  expect(config.location_overrides.East.closed_dates).toContain('2026-05-04');
  expect(config.location_overrides.East.closed_date_ranges).toContainEqual({start:'2026-05-09', end:'2026-05-12'});
  expect(config.location_overrides.East.special_operating_hours['2026-05-10']).toBe('09:00-17:00');
  expect(config.location_overrides.East.coverage_rules.at(-1)).toMatchObject({role_id:'Reception',minimum_headcount:3});
  expect(config.fixed_coverage_windows[0].eligible_roles).toContain('Reception');
  expect(config.fixed_coverage_windows[0].weekdays).not.toContain(6);
  await page.getByLabel('Choose configuration JSON').setInputFiles(jsonFile(config));
  await page.getByRole('button',{name:'Apply configuration'}).click();
  await expect(rule.getByRole('spinbutton',{name:'Minimum staff'})).toHaveValue('3');
  await expect(site.getByRole('button', {name:'Remove special hours for 2026-05-10'})).toBeVisible();
  await site.getByLabel('Use different special hours').uncheck();
  const resetDownload = page.waitForEvent('download');
  await page.getByRole('button',{name:'Export current configuration'}).click();
  const reset = JSON.parse(await readFile((await (await resetDownload).path())!, 'utf8'));
  expect(reset.location_overrides.East).not.toHaveProperty('special_operating_hours');
  expect(reset.location_overrides.East.closed_date_ranges).toEqual(config.location_overrides.East.closed_date_ranges);
  await nav(page,'Demand & risk');
  const risk=page.getByRole('combobox',{name:'Demand risk'});
  const days=page.getByRole('spinbutton',{name:'Future days'});
  await days.focus();
  await page.keyboard.press('Shift+Tab');
  await expect(risk).toBeFocused();
  // Native select type-ahead works on macOS, where End can leave a closed select unchanged.
  await page.keyboard.type('con');
  await expect(risk).toHaveValue('Conservative');
  await page.keyboard.press('Tab');
  await expect(days).toBeFocused();
  for(const width of [1200,390]){
    await page.setViewportSize({width,height:780});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.screenshot({path:info.outputPath('planning-'+width+'.png')});
  }
  await nav(page,'Generate plan');
  await expect(page.getByText(/for conservative demand/i)).toBeVisible();
  await nav(page,'Planning guide');
  await expect(page.getByRole('heading',{name:'Manager tutorial'})).toBeVisible();
  await expect(page.getByRole('link',{name:'Download the full methodology'})).toHaveAttribute('download','planning-methodology.md');
});

test('discovers and runs a test-only registered model', async ({page})=>{
  await page.goto('/');
  await nav(page,'Demand & risk');
  await page.getByText('Advanced forecasting settings',{exact:true}).click();
  await expect(page.getByLabel('Holt-Winters with damped trend',{exact:true})).toBeChecked();
  for(const name of ['Damped trend by weekday and time','Seasonal EWMA with automatic tuning','Holt-Winters with proportional seasonality'])
    await expect(page.getByLabel(name,{exact:true})).not.toBeChecked();
  const selected=page.locator('details input[type=checkbox]:checked');
  while(await selected.count()) await selected.first().uncheck();
  await page.getByLabel('Synthetic constant').check();
  await page.getByLabel('Synthetic demand level').fill('11');
  await page.getByLabel('training days').fill('14');
  await page.getByLabel('folds',{exact:true}).fill('1');
  await page.getByLabel('Future days').fill('1');
  await nav(page,'Import data');
  await page.getByLabel('Ready-to-use demand CSV/XLSX').setInputFiles(csvFile('history.csv',history.join('\n')));
  await page.getByRole('button',{name:'Use this dataset'}).click();
  await expect(page.getByRole('heading',{name:'Active demand'})).toBeVisible();
  await nav(page,'Generate plan');
  const completed=page.waitForResponse(r=>r.url().endsWith('/results') && r.ok());
  await page.locator('article').getByRole('button',{name:'Generate plan'}).click();
  const plan=await (await completed).json();
  expect(plan.model).toBe('test_constant');
  expect(plan.scorecard[0].observations).toBe(14);
  expect(plan.forecast[0].point_prediction).toBe(11);
});

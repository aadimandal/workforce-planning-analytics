import {expect, test, type APIResponse, type Page} from '@playwright/test';
import {seed} from './adaptive-fixture';

const roster = ['worker_id,display_name,eligibility,skills,hourly_wage_usd,minimum_paid_shift_minutes,maximum_paid_shift_minutes,maximum_weekly_paid_minutes,contracted_weekly_paid_minutes',
  'maria-01,Maria Reed,studio:coach,coaching,18.00,150,150,1500,0'].join('\n');
const availability = ['kind,worker_id,location_id,start,end,week_start,outside_plan_paid_minutes',
  ...Array.from({length:7},(_,day)=>{
    const date = `2026-02-${String(day+5).padStart(2,'0')}`;
    return `availability,maria-01,studio,${date}T07:45,${date}T10:15,,`;
  }), 'outside_plan,maria-01,,,,2026-02-02,0','outside_plan,maria-01,,,,2026-02-09,0'].join('\n');

async function body(response:APIResponse) {
  expect(response.ok(),await response.text()).toBe(true);
  return response.json();
}
function nav(page:Page,name:string) {
  return page.getByRole('navigation',{name:'Main navigation'}).getByRole('button',{name,exact:true}).click();
}

test('named lifecycle uses reviewed imports, hard budget, exact protection and workbook',async({page},info)=>{
  const {workspace,approved} = await seed(page);
  const route = `/api/workspaces/${workspace}/workforce`;
  let job = await body(await page.request.post('/api/jobs',{data:{workspace_id:workspace,planning_input_id:approved}}));
  await expect.poll(async()=>{
    job = await body(await page.request.get(`/api/jobs/${job.id}`));
    return job.status;
  },{timeout:20_000}).toBe('completed');
  const staffing = await body(await page.request.get(`/api/jobs/${job.id}/results`));
  await page.setViewportSize({width:1440,height:960});
  await page.goto('/');
  await page.getByLabel('Your question').fill('Assign employees using their availability.');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  await page.getByRole('button',{name:'Review employee roster'}).click();
  await page.getByLabel('Roster CSV or XLSX').setInputFiles({name:'roster.csv',mimeType:'text/csv',buffer:Buffer.from(roster)});
  await page.getByLabel('Business timezone').fill('America/Indiana/Indianapolis');
  await page.getByRole('button',{name:'Import roster',exact:true}).click();
  await expect(page.getByText('Roster version 1', {exact:false})).toBeVisible();
  await page.getByLabel('Availability CSV or XLSX').setInputFiles({name:'availability.csv',mimeType:'text/csv',buffer:Buffer.from(availability)});
  await page.getByLabel('First operating date').fill('2026-02-05');
  await page.getByLabel('Last operating date').fill('2026-02-11');
  await page.getByRole('button',{name:'Import availability',exact:true}).click();
  await expect(page.getByText('Availability version 1',{exact:false})).toBeVisible();
  await page.getByLabel('Required staffing plan').selectOption(staffing.run_id);
  await page.getByLabel('Optional hard wage cap in USD').fill('314.99');
  await page.getByRole('button',{name:'Calculate proposed roster'}).click();
  await expect(page.getByRole('alert')).toContainText('Minimum feasible budget $315.00');
  await page.getByLabel('Optional hard wage cap in USD').fill('315');
  const proposed = page.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname===route+'/schedules');
  await page.getByRole('button',{name:'Calculate proposed roster'}).click();
  const proposal = await (await proposed).json();
  expect(proposal.result.estimated_labor_cost).toBe(315);
  expect(proposal.result.paid_hours).toBe(17.5);
  expect(proposal.result.assignments).toHaveLength(7);
  await expect(page.getByRole('region',{name:'Employee schedule'})).toContainText('proposed');
  await page.getByRole('checkbox',{name:'Protect assignment 1',exact:true}).check();
  await page.getByRole('button',{name:'Approve reviewed roster'}).click();
  await expect(page.getByRole('region',{name:'Employee schedule'})).toContainText('approved');
  await page.getByRole('button',{name:'Compare tested budgets',exact:true}).click();
  await expect(page.getByRole('region',{name:'Named budget alternatives'})).toContainText('$315.00');
  await page.getByRole('button',{name:'Ask about this roster'}).click();
  await page.getByRole('button',{name:/Review roster totals/}).click();
  await expect(page.getByRole('log',{name:'Conversation'})).toContainText('$315.00');
  await expect(page.getByRole('log',{name:'Conversation'})).toContainText('1 protected assignments');
  await page.getByRole('button',{name:'Review employee roster'}).click();
  await expect(page.getByRole('region',{name:'Employee schedule'})).toContainText('approved');
  await page.getByRole('region',{name:'Employee schedule'}).evaluate(element=>element.scrollIntoView({block:'start'}));
  await page.screenshot({path:info.outputPath('approved-roster-desktop.png'),animations:'disabled'});
  await page.reload();
  await nav(page,'Employee rosters');
  await page.getByRole('button',{name:/^approved · 2026-02-05/}).click();
  await expect(page.getByRole('checkbox',{name:'Protect assignment 1',exact:true})).toBeChecked();
  const workbook = await page.request.get(proposal.schedule.download_url+'?stage=approved');
  expect(workbook.ok()).toBe(true);
  expect((await workbook.body()).subarray(0,2).toString()).toBe('PK');
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  await page.getByRole('region',{name:'Employee schedule'}).evaluate(element=>element.scrollIntoView({block:'start'}));
  await page.screenshot({path:info.outputPath('approved-roster-mobile.png'),animations:'disabled'});
});

test('exact QA questions preserve business, employee and historical date scope',async({page})=>{
  await page.goto('/');
  async function ask(text:string) {
    const answer = page.waitForResponse(response=>response.ok()&&new URL(response.url()).pathname==='/api/chat');
    await page.getByLabel('Your question').fill(text);
    await page.getByRole('button',{name:'Ask',exact:true}).click();
    return (await answer).json();
  }
  const holiday = await ask('I run a bakery, plan staff for Christmas week');
  expect(holiday.reply).toContain('bakery');
  expect(holiday.reply).toContain('outside the available planning window');
  expect(holiday.download_url).toBeNull();
  const named = await ask('Schedule Maria and John only on weekends');
  expect(named.reply).toContain('employee');
  expect(named.download_url).toBeNull();
  const history = await ask('Last week');
  expect(history.reply).toContain('across all locations');
  expect(history.reply).toContain('2026-04-20 to 2026-04-26');
  expect(history.download_url).toBeNull();
  await expect(page.getByRole('link',{name:'Download this schedule (Excel)'})).toHaveCount(0);
});

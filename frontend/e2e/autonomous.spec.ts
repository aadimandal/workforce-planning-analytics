import {expect,test,type APIResponse,type Page} from '@playwright/test';
import {seed} from './adaptive-fixture';

async function responseJson(response:APIResponse) {
  expect(response.ok(),await response.text()).toBe(true);
  return response.json();
}

async function approvedStudio(page:Page,{twoEmployees=false}={}) {
  const {workspace,approved} = await seed(page);
  const workforce = `/api/workspaces/${workspace}/workforce`;
  const rosterCSV = [
    'worker_id,display_name,eligibility,skills,hourly_wage_usd,minimum_paid_shift_minutes,maximum_paid_shift_minutes,maximum_weekly_paid_minutes,contracted_weekly_paid_minutes',
    'maria-01,Maria Reed,studio:coach,coaching,18.00,150,150,1500,0',
    'jordan-01,Jordan Green,studio:coach,coaching,20.00,150,150,1500,0',
  ].join('\n');
  const availabilityCSV = ['kind,worker_id,location_id,start,end,week_start,outside_plan_paid_minutes',
    ...['maria-01','jordan-01'].flatMap(worker=>[
      ...Array.from({length:7},(_,offset)=>{
        const day = `2026-02-${String(offset+5).padStart(2,'0')}`;
        return twoEmployees&&worker==='maria-01'&&offset===1 ? [] :
          [`availability,${worker},studio,${day}T07:45,${day}T10:15,,`];
      }).flat(),`outside_plan,${worker},,,,2026-02-02,0`,`outside_plan,${worker},,,,2026-02-09,0`,
    ])].join('\n');
  const job = await responseJson(await page.request.post('/api/jobs',{data:{workspace_id:workspace,planning_input_id:approved}}));
  await expect.poll(async()=>(await responseJson(await page.request.get(`/api/jobs/${job.id}`))).status).toBe('completed');
  const source = await responseJson(await page.request.get(`/api/jobs/${job.id}/results`));
  const roster = await responseJson(await page.request.post(workforce+'/rosters/import',{multipart:{
    file:{name:'roster.csv',mimeType:'text/csv',buffer:Buffer.from(rosterCSV)},timezone:'America/Indiana/Indianapolis',workweek_start_weekday:'0'}}));
  const available = await responseJson(await page.request.post(workforce+'/availability/import',{multipart:{
    file:{name:'times.csv',mimeType:'text/csv',buffer:Buffer.from(availabilityCSV)},roster_id:roster.id,start_date:'2026-02-05',end_date:'2026-02-11'}}));
  const initial = await responseJson(await page.request.post(workforce+'/schedules',{data:{source_run_id:source.run_id,roster_id:roster.id,
    availability_id:available.id,coverage_policy:'required',budget_cents:twoEmployees?32000:31500}}));
  const parent = initial.schedule.id;
  const assignments:Array<{id:string;shift_start:string}> = initial.result.assignments;
  const locks = [...assignments].sort((a,b)=>a.shift_start.localeCompare(b.shift_start)).slice(0,2).map(item=>item.id);
  await responseJson(await page.request.post(workforce+`/schedules/${parent}/approval`,{data:{protected_assignment_ids:locks}}));

  await page.setViewportSize({width:1440,height:960});
  await page.goto('/');
  await page.getByRole('navigation',{name:'Main navigation'}).getByRole('button',{name:'Employee rosters',exact:true}).click();
  await page.getByRole('button',{name:/^approved · 2026-02-05/}).click();
  await page.getByRole('button',{name:'Ask about this roster'}).click();
  return {workforce,available,parent,locks};
}

test('conversation reviews availability and exact paid release before creating a repair',async({page},info)=>{
  const {workforce,available,parent,locks} = await approvedStudio(page);
  await page.getByLabel('Your question').fill('Maria cannot work 2026-02-05.');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  const review = page.getByRole('region',{name:'Availability change review'});
  await expect(review.getByRole('heading',{name:'Unavailable · Maria Reed'})).toBeVisible();
  await expect(review).toContainText('1 affected assignments · 1 protected');
  await expect(review).toContainText('4 coverage checks at risk');
  const state = await responseJson(await page.request.get(workforce));
  expect(state.availability.id).toBe(available.id);
  expect(state.schedules).toHaveLength(1);
  await review.evaluate(element=>element.scrollIntoView({block:'center'}));
  await page.screenshot({path:info.outputPath('availability-desktop.png'),animations:'disabled'});
  await review.getByRole('button',{name:'Confirm availability change'}).click();
  await expect(review.getByText('Availability confirmed',{exact:true})).toBeVisible();
  await review.getByRole('checkbox').check();
  await review.getByLabel('Cancellation pay in USD').fill('11.25');
  await review.getByLabel('Reason for release').fill('Synthetic emergency absence');
  await review.getByRole('button',{name:'Review selected releases'}).click();
  await expect(review).toContainText('$11.25 confirmed cancellation pay');
  await review.getByRole('button',{name:'Authorize these exact releases'}).click();
  await expect(review).toContainText('Release authorized for a repair proposal');
  await review.getByLabel('Optional hard wage cap in USD').fill('331.24');
  await review.getByRole('button',{name:'Calculate repair proposal'}).click();
  await expect(review.getByRole('alert')).toContainText('Minimum feasible budget $331.25');
  await review.getByLabel('Optional hard wage cap in USD').fill('331.25');
  await review.getByText('Compare cost and assignment changes',{exact:true}).click();
  await review.getByLabel('Optional assignment-change limit').fill('1');
  await review.getByRole('button',{name:'Compare cost and edits'}).click();
  const frontier = review.getByRole('region',{name:'Repair trade-offs'});
  await expect(frontier).toContainText('a separate wage cap of $331.25');
  await expect(frontier.getByRole('row',{name:/Fewest changes with up to 2%/})).toContainText('Full coverage');
  await expect(frontier.getByRole('row',{name:/Lowest wages with at most 1 change/})).toContainText('assignment-change limit');
  expect((await responseJson(await page.request.get(workforce))).schedules).toHaveLength(1);
  await review.getByRole('button',{name:'Calculate repair proposal'}).click();
  await expect(review).toContainText('$331.25 total modeled wages · 0 uncovered worker-intervals');
  await expect(review).toContainText('6 exact assignments preserved · 2 removals and additions');
  await page.setViewportSize({width:390,height:844});
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  await review.getByRole('button',{name:'Review saved repair'}).evaluate(element=>element.scrollIntoView({block:'center'}));
  await page.screenshot({path:info.outputPath('repair-mobile.png'),animations:'disabled'});
  const stillApproved = await responseJson(await page.request.get(workforce+`/schedules/${parent}`));
  expect(stillApproved.schedule.status).toBe('approved');
  await review.getByRole('button',{name:'Review saved repair'}).click();
  await expect(page.getByRole('region',{name:'Employee schedule'})).toContainText('$331.25');
  await expect(page.getByRole('region',{name:'Employee schedule'})).toContainText('Jordan Green');
  await page.getByRole('button',{name:'Approve reviewed roster'}).click();
  await expect(page.getByRole('region',{name:'Employee schedule'})).toContainText('Status · approved');
  const approvedState = await responseJson(await page.request.get(workforce));
  expect(approvedState.schedules.find((item:{id:string,status:string})=>item.id===parent).status).toBe('superseded');
  const child = approvedState.schedules.find((item:{parent_schedule_id:string})=>item.parent_schedule_id===parent);
  expect(child.approval.protected_assignment_ids).toEqual([locks[1]]);
  const book = await page.request.get(child.download_url);
  expect((await book.body()).subarray(0,2).toString()).toBe('PK');
});

test('two absences stay in one review and need exact authorization for each protected shift',async({page})=>{
  const {workforce,available} = await approvedStudio(page,{twoEmployees:true});
  await page.getByLabel('Your question').fill('Employee ID maria-01 cannot work 2026-02-05; Employee ID jordan-01 cannot work 2026-02-06.');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  const review = page.getByRole('region',{name:'Availability change review'});
  await expect(review.getByRole('heading',{name:'Review changes for 2 employees'})).toBeVisible();
  await expect(review.getByRole('heading',{name:'Unavailable · Maria Reed'})).toBeVisible();
  await expect(review.getByRole('heading',{name:'Unavailable · Jordan Green'})).toBeVisible();
  await expect(review).toContainText('2 affected assignments · 2 protected');
  expect((await responseJson(await page.request.get(workforce))).availability.id).toBe(available.id);
  await review.getByRole('button',{name:'Confirm availability change'}).click();
  await expect(review).toContainText('Availability confirmed');
  expect((await responseJson(await page.request.get(workforce))).availability.version).toBe(2);
  await expect(review.getByRole('checkbox',{name:/Maria Reed/})).toBeVisible();
  await expect(review.getByRole('checkbox',{name:/Jordan Green/})).toBeVisible();
  await expect(review.getByRole('checkbox',{checked:true})).toHaveCount(0);
});

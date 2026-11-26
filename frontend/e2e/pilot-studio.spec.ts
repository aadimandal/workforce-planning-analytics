import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {expect,test,type Page} from '@playwright/test';

const repository=fileURLToPath(new URL('../../',import.meta.url));
const python=process.env.WPA_TEST_PYTHON??'python';
const timezone='America/Indiana/Indianapolis';
const first='2026-02-05';
const last='2026-02-11';

function nav(page:Page,name:string){
  return page.getByRole('navigation',{name:'Main navigation'}).getByRole('button',{name,exact:true}).click();
}

async function ask(page:Page,message:string){
  await page.getByLabel('Your question').fill(message);
  await page.getByRole('button',{name:'Ask',exact:true}).click();
}

function nextResult(page:Page){
  return page.waitForResponse(response=>response.ok()&&/\/api\/jobs\/[^/]+\/results$/.test(response.url()));
}

test('protected pilot records conditions and verifies the complete pseudonymous financial workflow',async({page},info)=>{
  const fixture=info.outputPath('synthetic-studio');
  execFileSync(python,['-m','examples.edelman_grand_workflow','--fixtures','--out',fixture],
    {cwd:repository,env:{...process.env,WPA_CHAT_PROVIDER:'disabled',WPA_GEMINI_ENABLED:'0'}});
  const codes=JSON.parse(execFileSync(python,['-c',[
    'import json,sys',
    'from pathlib import Path',
    'from examples.edelman_team_package import pilot_workforce_fixtures',
    'directory=Path(sys.argv[1])',
    "files,codes=pilot_workforce_fixtures((directory/'studio-roster.csv').read_bytes(),(directory/'studio-availability.csv').read_bytes())",
    'for name,data in files.items(): (directory/name).write_bytes(data)',
    'print(json.dumps(codes))',
  ].join('\n'),fixture],{cwd:repository}).toString()) as Record<string,string>;
  const maria=codes.maria,jordan=codes.jordan;
  await page.setViewportSize({width:1440,height:960});
  await page.goto('/');

  await test.step('Create a workspace, import the studio files and approve planning input',async()=>{
    const workspace=page.getByLabel('Business workspace');
    const original=await workspace.inputValue();
    await workspace.selectOption('+');
    await page.getByLabel('Workspace name').fill('Synthetic studio acceptance');
    await page.getByRole('button',{name:'Create workspace',exact:true}).click();
    await expect(workspace).not.toHaveValue(original);
    const pilot=page.getByRole('region',{name:'Protected shadow pilot'});
    await expect(pilot).toBeVisible();
    await pilot.getByLabel('Agreement reference code').fill('SYNTHETIC-AGREEMENT-001');
    await pilot.getByLabel('Device reference code').fill('SYNTHETIC-DEVICE-001');
    await pilot.getByLabel('Custodian reference code').fill('SYNTHETIC-CUSTODIAN-001');
    for(const checkbox of await pilot.getByRole('checkbox').all())await checkbox.check();
    await pilot.getByRole('button',{name:'Record pilot conditions',exact:true}).click();
    await expect(pilot.getByRole('status')).toContainText('Pilot conditions recorded until');

    await nav(page,'Business configuration');
    await page.getByLabel('Choose configuration JSON').setInputFiles(join(fixture,'configuration.json'));
    await page.getByRole('button',{name:'Apply configuration',exact:true}).click();
    await expect(page.getByLabel('Hourly cost')).toHaveValue('18');
    await nav(page,'Import data');
    await page.getByLabel('Ready-to-use demand CSV/XLSX').setInputFiles(join(fixture,'studio.csv'));
    await page.getByRole('button',{name:'Use this dataset'}).click();
    const review=page.getByRole('region',{name:'Planning input review'});
    await review.getByText('Review and approve an input',{exact:true}).click();
    await review.getByLabel('Business timezone').fill(timezone);
    await review.getByLabel('Demand definition').fill('Synthetic studio bookings');
    await review.getByLabel('Demand units').fill('bookings');
    const hours=review.getByRole('group',{name:'studio observations'});
    await hours.getByLabel('First observed date').fill('2026-01-01');
    await hours.getByLabel('Last observed date').fill('2026-02-04');
    await review.getByRole('button',{name:'Check planning readiness'}).click();
    await expect(review).toContainText('Ready to approve with the saved configuration');
    await review.getByRole('button',{name:'Approve planning input'}).click();
    await expect(review).toContainText('Approved input v1');
  });

  const rolePlan=await test.step('Open a guided budget from chat and revise only the wage cap',async()=>{
    await nav(page,'Ask the planner');
    await ask(page,'Start a guided budget review.');
    await page.getByRole('button',{name:'Continue with guided review'}).click();
    const budget=page.getByRole('region',{name:'Guided decision studio'});
    await budget.getByRole('button',{name:'Start guided review'}).click();
    await budget.getByLabel('First operating date').fill(first);
    await budget.getByLabel('Last operating date').fill(last);
    await budget.getByRole('combobox',{name:'Site',exact:true}).selectOption('studio');
    await budget.getByRole('combobox',{name:'Coverage',exact:true}).selectOption('require_full_coverage');
    await budget.getByLabel('Hard budget in USD').fill('314.99');
    await budget.getByRole('button',{name:'Calculate guided budget'}).click();
    await expect(budget.getByRole('alert')).toContainText('Minimum feasible budget $315.00');
    await budget.getByRole('button',{name:'Revise these choices'}).click();
    await expect(budget.getByRole('combobox',{name:'Site',exact:true})).toHaveValue('studio');
    await expect(budget.getByLabel('First operating date')).toHaveValue(first);
    await expect(budget.getByLabel('Hard budget in USD')).toHaveValue('314.99');
    await budget.getByLabel('Hard budget in USD').fill('315.00');
    const result=nextResult(page);
    await budget.getByRole('button',{name:'Calculate guided budget'}).click();
    const plan=await (await result).json();
    expect(plan.scope).toMatchObject({location:'studio',start:first,end:last});
    expect(plan.summary).toMatchObject({estimated_labor_cost:315,uncovered_worker_slots:0});
    expect(plan.run.guided_review.canonical).toMatchObject({budget_cents:31500,coverage_policy:'require_full_coverage'});
    expect(plan.run.guided_review.revises.revision).toBeGreaterThan(0);
    expect(plan.run.decision_verification.remaining_wage_cent_minutes).toBe(0);
    await budget.getByRole('button',{name:'Open budget proposal'}).click();
    return plan;
  });

  await test.step('Import named workers and approve the two affected commitments plus one to preserve',async()=>{
    await nav(page,'Employee rosters');
    await page.getByLabel('Roster CSV or XLSX').setInputFiles(join(fixture,'studio-pilot-roster.csv'));
    await page.getByLabel('Business timezone').fill(timezone);
    await page.getByRole('button',{name:'Import roster',exact:true}).click();
    await expect(page.getByText('Roster version 1 · 3 employees',{exact:true})).toBeVisible();
    await page.getByLabel('Availability CSV or XLSX').setInputFiles(join(fixture,'studio-pilot-availability.csv'));
    await page.getByLabel('First operating date').fill(first);
    await page.getByLabel('Last operating date').fill(last);
    await page.getByRole('button',{name:'Import availability',exact:true}).click();
    await expect(page.getByText(/Availability version 1/)).toBeVisible();
    await page.getByLabel('Required staffing plan').selectOption(rolePlan.run_id);
    await page.getByLabel('Optional hard wage cap in USD').fill('320.00');
    await page.getByRole('button',{name:'Calculate proposed roster'}).click();
    const schedule=page.getByRole('region',{name:'Employee schedule'});
    await expect(schedule).toContainText('$320.00');
    for(const [name,date] of [[maria,'2026-02-05'],[jordan,'2026-02-06'],[maria,'2026-02-07']]){
      await schedule.getByRole('row').filter({hasText:name}).filter({hasText:date}).getByRole('checkbox').check();
    }
    await schedule.getByRole('button',{name:'Approve reviewed roster'}).click();
    await expect(schedule.getByRole('status')).toContainText('approved');
    await schedule.getByRole('button',{name:'Report employee absences'}).click();
  });

  await test.step('Review two absences, authorize precise pay, compare feasible repairs and download Excel',async()=>{
    const guided=page.getByRole('region',{name:'Guided decision studio'});
    await guided.getByRole('button',{name:'Start guided review'}).click();
    for(const [index,worker,start,end] of [[1,maria,'2026-02-05','2026-02-06'],[2,jordan,'2026-02-06','2026-02-07']]){
      await guided.getByRole('button',{name:'Add absence'}).click();
      const row=guided.getByRole('group',{name:`Absence ${index}`});
      await row.getByLabel('Employee').selectOption(String(worker));
      await row.getByRole('combobox',{name:'Site',exact:true}).selectOption('studio');
      await row.getByLabel('Unavailable from').fill(`${start}T00:00`);
      await row.getByLabel('Available again').fill(`${end}T00:00`);
    }
    await guided.getByRole('button',{name:'Prepare availability review'}).click();
    const review=page.getByRole('region',{name:'Availability change review'});
    await expect(review).toContainText('2 affected assignments · 2 protected');
    await review.getByRole('button',{name:'Confirm availability change'}).click();
    await expect(review).toContainText('Availability confirmed');
    const releases=review.getByRole('group',{name:'Review commitment releases'});
    for(const [name,amount] of [[maria,'11.25'],[jordan,'8.75']]){
      const person=releases.locator('.fields').filter({has:page.getByRole('checkbox',{name:new RegExp(name)})});
      await person.getByRole('checkbox').check();
      await person.getByLabel('Cancellation pay in USD').fill(amount);
    }
    await releases.getByLabel('Reason for release').fill('Two synthetic staff absences');
    await releases.getByRole('button',{name:'Review selected releases'}).click();
    await expect(review).toContainText('$20.00 confirmed cancellation pay');
    await review.getByRole('button',{name:'Authorize these exact releases'}).click();
    await expect(review).toContainText('Release authorized for a repair proposal');
    const cap=review.getByLabel('Optional hard wage cap in USD');
    await review.getByRole('button',{name:'Calculate repair proposal'}).click();
    await expect(review.getByRole('alert')).toContainText('Minimum feasible budget $355.00');
    await expect(review.getByRole('alert')).toContainText('Add $35.00 to the tested cap');
    await cap.fill('354.99');
    await review.getByRole('button',{name:'Calculate repair proposal'}).click();
    await expect(review.getByRole('alert')).toContainText('Minimum feasible budget $355.00');
    await review.getByRole('button',{name:'Use $355.00 as proposed cap'}).click();
    await expect(cap).toHaveValue('355.00');
    // The protected profile rejects exploratory frontier execution server-side.
    const workspaceId=await page.getByLabel('Business workspace').inputValue();
    expect((await page.request.post('/api/workspaces/'+workspaceId+'/workforce/repair-frontier',{data:{}})).status()).toBe(403);
    await review.getByLabel('Repair objective').selectOption('minimum_affected_employees');
    await review.getByRole('button',{name:'Calculate repair proposal'}).click();
    await expect(review).toContainText('$355.00 total modeled wages · 0 uncovered worker-intervals');
    await expect(review).toContainText('5 exact assignments preserved · 4 removals and additions');
    await expect(review).toContainText('3 employees with assignment changes · 10 changed paid hours');
    await review.getByRole('button',{name:'Review saved repair'}).click();
    const schedule=page.getByRole('region',{name:'Employee schedule'});
    await expect(schedule.getByRole('row').filter({hasText:'2026-02-07'}).getByRole('checkbox')).toBeChecked();
    await schedule.getByRole('button',{name:'Approve reviewed roster'}).click();
    await expect(schedule.getByRole('status')).toContainText('approved');
    const pending=page.waitForEvent('download');
    await schedule.getByRole('link',{name:'Download roster workbook'}).click();
    const book=await pending;
    expect(book.suggestedFilename()).toMatch(/\.xlsx$/);
    const downloaded=info.outputPath('studio-approved-repair.xlsx');
    await book.saveAs(downloaded);
    execFileSync(python,['-c',[
      'import sys',
      'from openpyxl import load_workbook',
      'with open(sys.argv[1], "rb") as file:',
      '    book = load_workbook(file, read_only=True)',
      '    assert dict(book["Schedule overview"].values)["Total modeled wage cost including cancellation pay (USD)"] == 355',
      '    assert len(list(book["Released commitments"].values)) == 3',
      '    assert len(list(book["Protected commitments"].values)) == 2',
      `    assert {row[0] for row in list(book["Guided requirements"].values)[1:]} == {${JSON.stringify(maria)}, ${JSON.stringify(jordan)}}`,
      '    repair = dict(list(book["Repair summary"].values)[1:])',
      '    assert repair["Objective"] == "Fewest affected employees"',
      '    assert (repair["Affected employees"], repair["Changed paid shift minutes"]) == (3, 600)',
    ].join('\n'),downloaded],{cwd:repository});
  });
});

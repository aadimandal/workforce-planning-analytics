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

test('a blank studio workspace reaches the verified wage boundary, exact paid repair and Excel export',async({page},info)=>{
  const fixture=info.outputPath('synthetic-studio');
  execFileSync(python,['-m','examples.edelman_grand_workflow','--fixtures','--out',fixture],
    {cwd:repository,env:{...process.env,WPA_CHAT_PROVIDER:'disabled',WPA_GEMINI_ENABLED:'0'}});
  await page.setViewportSize({width:1440,height:960});
  await page.goto('/');

  await test.step('Create a workspace, import the studio files and approve planning input',async()=>{
    const workspace=page.getByLabel('Business workspace');
    const original=await workspace.inputValue();
    await workspace.selectOption('+');
    await page.getByLabel('Workspace name').fill('Synthetic studio acceptance');
    await page.getByRole('button',{name:'Create workspace',exact:true}).click();
    await expect(workspace).not.toHaveValue(original);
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

  const rolePlan=await test.step('Review a typed chat scope and prove the full-coverage wage floor',async()=>{
    await nav(page,'Ask the planner');
    await ask(page,'At studio, cap payroll at 314.99 USD from 2026-02-05 to 2026-02-11 and require full coverage.');
    await page.getByRole('button',{name:'Review hard budget',exact:true}).click();
    const budget=page.getByRole('region',{name:'Hard-budget planning'});
    await expect(budget.getByLabel('Hard budget in USD')).toHaveValue('314.99');
    await budget.getByRole('button',{name:'Calculate budget proposal'}).click();
    await expect(budget.getByRole('alert')).toContainText('Minimum feasible budget $315.00');
    await nav(page,'Ask the planner');
    await ask(page,'Actually make that $315.00.');
    await page.getByRole('button',{name:'Review hard budget',exact:true}).click();
    await expect(budget.getByLabel('Hard budget in USD')).toHaveValue('315.00');
    const result=nextResult(page);
    await budget.getByRole('button',{name:'Calculate budget proposal'}).click();
    const plan=await (await result).json();
    expect(plan.scope).toMatchObject({location:'studio',start:first,end:last});
    expect(plan.summary).toMatchObject({estimated_labor_cost:315,uncovered_worker_slots:0});
    return plan;
  });

  await test.step('Import named workers and approve the two affected commitments plus one to preserve',async()=>{
    await nav(page,'Employee rosters');
    await page.getByLabel('Roster CSV or XLSX').setInputFiles(join(fixture,'studio-roster.csv'));
    await page.getByLabel('Business timezone').fill(timezone);
    await page.getByRole('button',{name:'Import roster',exact:true}).click();
    await expect(page.getByText('Roster version 1 · 3 employees',{exact:true})).toBeVisible();
    await page.getByLabel('Availability CSV or XLSX').setInputFiles(join(fixture,'studio-availability.csv'));
    await page.getByLabel('First operating date').fill(first);
    await page.getByLabel('Last operating date').fill(last);
    await page.getByRole('button',{name:'Import availability',exact:true}).click();
    await expect(page.getByText(/Availability version 1/)).toBeVisible();
    await page.getByLabel('Required staffing plan').selectOption(rolePlan.run_id);
    await page.getByLabel('Optional hard wage cap in USD').fill('320.00');
    await page.getByRole('button',{name:'Calculate proposed roster'}).click();
    const schedule=page.getByRole('region',{name:'Employee schedule'});
    await expect(schedule).toContainText('$320.00');
    for(const [name,date] of [['Maria Reed','2026-02-05'],['Jordan Green','2026-02-06'],['Maria Reed','2026-02-07']]){
      await schedule.getByRole('row').filter({hasText:name}).filter({hasText:date}).getByRole('checkbox').check();
    }
    await schedule.getByRole('button',{name:'Approve reviewed roster'}).click();
    await expect(schedule.getByRole('status')).toContainText('approved');
    await schedule.getByRole('button',{name:'Ask about this roster'}).click();
  });

  await test.step('Review two absences, authorize precise pay, compare feasible repairs and download Excel',async()=>{
    await ask(page,'Employee ID maria cannot work 2026-02-05; Employee ID jordan cannot work 2026-02-06.');
    const review=page.getByRole('region',{name:'Availability change review'});
    await expect(review).toContainText('2 affected assignments · 2 protected');
    await review.getByRole('button',{name:'Confirm availability change'}).click();
    await expect(review).toContainText('Availability confirmed');
    const releases=review.getByRole('group',{name:'Review commitment releases'});
    for(const [name,amount] of [['Maria Reed','11.25'],['Jordan Green','8.75']]){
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
    await cap.fill('354.99');
    await review.getByRole('button',{name:'Calculate repair proposal'}).click();
    await expect(review.getByRole('alert')).toContainText('Minimum feasible budget $355.00');
    await cap.fill('355.00');
    await review.getByText('Compare cost and assignment changes',{exact:true}).click();
    await review.getByLabel('Optional assignment-change limit').fill('4');
    await review.getByRole('button',{name:'Compare cost and edits'}).click();
    const frontier=review.getByRole('region',{name:'Repair trade-offs'});
    const minimumEdits=frontier.getByRole('row').filter({has:page.getByRole('rowheader',{name:'Fewest changes',exact:true})});
    await expect(minimumEdits).toContainText('$355.00');
    await expect(minimumEdits).toContainText('Full coverage');
    await review.getByRole('button',{name:'Calculate repair proposal'}).click();
    await expect(review).toContainText('$355.00 total modeled wages · 0 uncovered worker-intervals');
    await expect(review).toContainText('5 exact assignments preserved · 4 removals and additions');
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
    ].join('\n'),downloaded],{cwd:repository});
  });
});

import {execFileSync} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {expect,test} from '@playwright/test';

test('cancel a real planning job, preserve inputs and calculate a fresh proposal',async({page},info)=>{
  const repository=fileURLToPath(new URL('../../',import.meta.url));
  const fixture=info.outputPath('synthetic-cancellation');
  execFileSync(process.env.WPA_TEST_PYTHON??'python',['-m','examples.edelman_grand_workflow','--fixtures','--out',fixture],
    {cwd:repository,env:{...process.env,WPA_CHAT_PROVIDER:'disabled',WPA_GEMINI_ENABLED:'0'}});
  const workspace=(await (await page.request.post('/api/workspaces',{data:{name:'Synthetic browser cancellation'}})).json()).id;
  const path='/api/workspaces/'+workspace;
  const uploaded=await page.request.post('/api/datasets?workspace_id='+workspace,{multipart:{file:{
    name:'studio.csv',mimeType:'text/csv',buffer:readFileSync(join(fixture,'studio.csv'))}}});
  expect(uploaded.ok()).toBeTruthy();
  const dataset=await uploaded.json();
  const config=JSON.parse(readFileSync(join(fixture,'configuration.json'),'utf8'));
  expect((await page.request.post(path+'/activate',{data:{dataset_id:dataset.id,config}})).ok()).toBeTruthy();
  const before=await (await page.request.get(path)).json();
  await page.goto('/?workspace='+workspace);
  await page.getByRole('navigation',{name:'Main navigation'}).getByRole('button',{name:'Generate plan',exact:true}).click();
  const created=page.waitForResponse(response=>response.status()===202&&response.url().endsWith('/api/jobs'));
  await page.getByRole('button',{name:'Generate plan',exact:true}).last().click();
  const job=await (await created).json();
  await page.getByRole('button',{name:'Cancel calculation',exact:true}).click();
  await expect.poll(async()=> (await (await page.request.get('/api/jobs/'+job.id)).json()).status).toBe('cancelled');
  await expect(page.getByRole('button',{name:'Cancel requested',exact:true})).toHaveCount(0);
  expect((await page.request.get('/api/jobs/'+job.id+'/results')).status()).toBe(409);
  expect(await (await page.request.get(path)).json()).toEqual(before);
  const completed=page.waitForResponse(response=>response.ok()&&/\/api\/jobs\/[^/]+\/results$/.test(response.url()));
  await page.getByRole('button',{name:'Generate plan',exact:true}).last().click();
  const plan=await (await completed).json();
  expect(plan.summary).toMatchObject({estimated_labor_cost:315,uncovered_worker_slots:0});
  await page.request.delete(path);
});

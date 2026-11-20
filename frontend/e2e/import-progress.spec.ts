import {test,expect,type Page} from '@playwright/test';

const canonical=(page:Page)=>page.getByLabel('Ready-to-use demand CSV/XLSX');
const raw=(page:Page)=>page.getByLabel('Or upload a raw sales/booking export');
const windowFor=(page:Page)=>page.getByRole('complementary',{name:'Dataset import'});
const file=(name:string,body:string)=>({name,mimeType:'text/csv',buffer:Buffer.from(body)});
const history='location_id,bucket_start,demand_units\nshop,2026-01-05 14:00,3';

async function openImport(page:Page){
  await page.goto('/');
  await page.getByRole('navigation').getByRole('button',{name:'Import data'}).click();
}

test('real file transfer, server processing, candidate review and explicit activation',async({page,context},info)=>{
  await page.clock.install();
  await openImport(page);
  await expect(canonical(page)).toBeEnabled();
  const client=await context.newCDPSession(page);
  await client.send('Network.enable');
  await client.send('Network.emulateNetworkConditions',{
    offline:false,latency:5,downloadThroughput:2000000,uploadThroughput:140000,
  });
  // Pause only delivery of the real FastAPI response. The normal upload body is sent.
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve});
  await client.send('Fetch.enable',{patterns:[{urlPattern:'*/api/datasets?*',requestStage:'Response'}]});
  let uploads=0;
  client.on('Fetch.requestPaused',async event=>{
    uploads++;
    await gate;
    await client.send('Fetch.continueRequest',{requestId:event.requestId});
  });
  const name='weekly-demand.csv';
  const body='location_id,bucket_start,demand_units,note\nshop,2026-01-05 14:00,3,'+'x'.repeat(420000);
  const box=windowFor(page);
  try{
    await canonical(page).setInputFiles(file(name,body));
    await expect(box).toContainText(name);
    const transfer=box.getByRole('progressbar',{name:'Uploading file'});
    await expect(transfer).toHaveAttribute('aria-valuenow',/^[1-9]\d?$/);
    await expect(box).toContainText('request bytes');
    await expect(raw(page)).toBeDisabled();
    await expect(canonical(page)).toBeDisabled();
    // A synthetic change event bypasses native disabled control behavior.
    await canonical(page).evaluate(input=>{
      const dt=new DataTransfer();
      dt.items.add(new File(['bad'],'duplicate.csv'));
      (input as HTMLInputElement).files=dt.files;
      input.dispatchEvent(new Event('change',{bubbles:true}));
    });
    const progress=box.getByRole('progressbar',{name:'Reading and validating records'});
    await expect(progress).toBeVisible();
    expect(await progress.getAttribute('aria-valuenow')).toBeNull();
    await expect(box.getByRole('status')).toContainText('Upload complete');
    await expect(box).toContainText(name);
    await expect(page.getByRole('button',{name:'Use this dataset'})).toHaveCount(0);
    await page.emulateMedia({reducedMotion:'reduce'});
    await expect(progress.locator('div')).toHaveCSS('animation-name','none');
    await page.setViewportSize({width:390,height:800});
    expect(await box.evaluate(el=>el.getBoundingClientRect().right)).toBeLessThanOrEqual(390);
    await box.screenshot({path:info.outputPath('dataset-processing.png')});
  } finally {release()}
  await expect(box.getByRole('status')).toContainText('Accepted: 1. Rejected: 0.');
  await expect(box.getByRole('progressbar')).toHaveCount(0);
  const elapsed=await box.getByText(/^Elapsed /).innerText();
  await page.clock.fastForward(3000);
  await expect(box.getByText(/^Elapsed /)).toHaveText(elapsed);
  expect(uploads).toBe(1);
  await expect(page.getByRole('heading',{name:'Active demand'})).toHaveCount(0);
  await page.getByRole('button',{name:'Use this dataset'}).click();
  await expect(box.getByRole('status')).toContainText('Dataset active');
  await expect(page.getByRole('heading',{name:'Active demand'})).toBeVisible();
});

test('failed replacement, retry of same filename and explicit recovery',async({page})=>{
  await openImport(page);
  await canonical(page).setInputFiles(file('original.csv',history));
  await page.getByRole('button',{name:'Use this dataset'}).click();
  await expect(page.getByRole('heading',{name:'Active demand'})).toBeVisible();
  await canonical(page).setInputFiles(file('replacement.csv','bad\n1'));
  const box=windowFor(page);
  await expect(box.getByRole('alert')).toContainText(/missing/i);
  await expect(box).toContainText('replacement.csv');
  await expect(page.getByRole('button',{name:'Use this dataset'})).toHaveCount(0);
  await page.route('**/api/datasets?*',route=>route.abort('failed'));
  await canonical(page).setInputFiles(file('replacement.csv',history));
  await expect(box.getByRole('alert')).toContainText('Connection lost');
  await page.getByRole('navigation').getByRole('button',{name:'Generate plan'}).click();
  await expect(page.locator('article').getByRole('button',{name:'Generate plan'})).toBeDisabled();
  await page.getByRole('navigation').getByRole('button',{name:'Import data'}).click();
  await page.getByRole('button',{name:'Continue with previous dataset'}).click();
  await expect(box.getByRole('status')).toContainText('Dataset active');
  await expect(box).toContainText('original.csv');
});

test('raw preparation reports exclusions and clears stale candidate status on edits',async({page})=>{
  await openImport(page);
  let finishPreview!:()=>void;
  const previewGate=new Promise<void>(resolve=>{finishPreview=resolve});
  await page.route('**/datasets/date-preview',async route=>{await previewGate;await route.continue()},{times:1});
  let finishMap!:()=>void;
  const mapGate=new Promise<void>(resolve=>{finishMap=resolve});
  await page.route('**/datasets/map',async route=>{await mapGate;await route.continue()},{times:1});
  await raw(page).setInputFiles(file('orders.csv','when,qty\n2026-01-05 14:00,2\nnot-a-date,3'));
  const box=windowFor(page);
  const build=page.getByRole('button',{name:'Build demand'});
  try{
    await expect(box.getByRole('progressbar',{name:'Checking date and time formats'})).toBeVisible();
    await expect(build).toBeDisabled();
  }finally{finishPreview()}
  await page.getByLabel('quantity column').selectOption('qty');
  await build.click();
  try{
    const preparing=box.getByRole('progressbar',{name:'Validating records and preparing demand'});
    await expect(preparing).toBeVisible();
    expect(await preparing.getAttribute('aria-valuenow')).toBeNull();
    await expect(build).toBeDisabled();
    await expect(page.getByRole('button',{name:'Use this dataset'})).toHaveCount(0);
  }finally{finishMap()}
  await expect(box.getByRole('status')).toContainText('Accepted: 1. Rejected: 1.');
  await expect(box).toContainText('Warning');
  await expect(page.getByRole('region',{name:'Import validation'})).toContainText('Invalid date or time');
  await page.getByLabel('quantity column').selectOption('');
  await expect(page.getByRole('button',{name:'Use this dataset'})).toHaveCount(0);
  await expect(page.getByText('Dataset ready for review')).toHaveCount(0);
});

test('unsupported and corrupt files expose actionable errors; activation can be retried',async({page})=>{
  await openImport(page);
  const box=windowFor(page);
  await raw(page).setInputFiles(file('unsupported.txt','data'));
  await expect(box.getByRole('alert')).toContainText('CSV or XLSX');
  const broken={name:'corrupt.xlsx',mimeType:'application/octet-stream',buffer:Buffer.from([80,75,3,4,1,2])};
  for(const input of [raw(page),canonical(page)]){
    await input.setInputFiles(broken);
    await expect(box.getByRole('alert')).toContainText('Invalid Excel workbook');
    await expect(input).toBeEnabled();
  }
  await canonical(page).setInputFiles(file('corrected.csv',history));
  await expect(box).toContainText('Dataset ready for review');
  await page.route('**/workspaces/*/activate',route=>route.fulfill({status:503,json:{detail:'Service temporarily unavailable'}}),{times:1});
  const activate=page.getByRole('button',{name:'Use this dataset'});
  await activate.click();
  await expect(box.getByRole('alert')).toContainText('Service temporarily unavailable');
  await expect(activate).toBeEnabled();
  await expect(page.getByRole('heading',{name:'Active demand'})).toHaveCount(0);
  await activate.click();
  await expect(box).toContainText('Dataset active');
});

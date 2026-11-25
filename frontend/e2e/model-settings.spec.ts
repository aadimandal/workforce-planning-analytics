import {expect,test,type Page} from '@playwright/test';

const model='qwen2.5:1.5b';
const gemini='gemini-flash-fixture';

async function settings(page:Page){
  await page.getByRole('navigation',{name:'Workspace preferences'}).getByRole('button',{name:'Settings',exact:true}).click();
  return page.getByRole('dialog',{name:'Workspace settings'});
}

test('assistant settings select an installed model and restore it after reload',async({page})=>{
  await page.route('**/api/chat/providers',route=>route.fulfill({json:{
    ollama:{status:'available',models:[model,'qwen3:4b'],default_model:model},
    gemini:{status:'disabled'},default_mode:'ollama',
  }}));
  await page.goto('/');
  let modal=await settings(page);
  await expect(modal.getByRole('option',{name:'qwen3:4b'})).toBeAttached();
  await expect(modal.getByLabel('Try free Gemini for sample questions')).toBeDisabled();
  const chosen=page.waitForRequest(request=>new URL(request.url()).pathname==='/api/chat/intro'
    &&request.postDataJSON()?.provider?.model==='qwen3:4b');
  await modal.getByLabel('Local processing').selectOption('ollama:qwen3:4b');
  await chosen;
  await modal.getByRole('button',{name:'Close dialog'}).click();
  const restored=page.waitForRequest(request=>new URL(request.url()).pathname==='/api/chat/intro'
    &&request.postDataJSON()?.provider?.model==='qwen3:4b');
  await page.reload();
  await restored;
  modal=await settings(page);
  await expect(modal.getByLabel('Local processing')).toHaveValue('ollama:qwen3:4b');
  await expect(modal.locator('input[type=password]')).toHaveCount(0);
});

test('external opt-in is temporary and disabling it retires the external retry',async({page})=>{
  const sent:{provider?:{mode:string;model?:string;fallback?:{mode:string;model?:string}};request_id:string}[]=[];
  await page.route('**/api/chat/providers',route=>route.fulfill({json:{
    ollama:{status:'available',models:[model]},gemini:{status:'available',model:gemini},default_mode:'rules',
  }}));
  await page.route('**/api/chat/intro',route=>route.fulfill({json:{
    ai:route.request().postDataJSON()?.provider?.mode==='gemini'?{provider:'gemini',model:gemini,local:false}:null,
  }}));
  await page.route('**/api/chat',route=>{
    const request=route.request().postDataJSON();
    sent.push(request);
    if(sent.length===2)return route.abort();
    return route.fulfill({json:{
      conversation_id:'frozen-external-ui',reply:'Use the built-in planner.',blocks:[],workflow:[],
      engine:'rules',ai:null,model_status:sent.length===1?'quota_exhausted':undefined,suggestions:[],understood:[],download_url:null,
    }});
  });
  await page.goto('/');
  let modal=await settings(page);
  const consent=modal.getByLabel('Try free Gemini for sample questions');
  await expect(consent).toBeEnabled();
  await expect(consent).not.toBeChecked();
  await expect(modal).toContainText('What demand do you expect next week?');
  await modal.getByLabel('Local processing').selectOption('rules');
  await consent.check();
  await modal.getByRole('button',{name:'Close dialog'}).click();
  await expect(page.locator('.composer-foot')).toContainText('External · '+gemini);
  await page.getByLabel('Your question').fill('What demand do you expect next week?');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  const log=page.getByRole('log',{name:'Conversation'});
  await expect(log.getByRole('status')).toContainText('reached its free quota');
  await expect(log).toContainText('Built-in planner');
  expect(sent[0].provider).toEqual({mode:'gemini',fallback:{mode:'rules'}});
  modal=await settings(page);
  await modal.getByLabel('Local processing').selectOption('ollama:'+model);
  await modal.getByRole('button',{name:'Close dialog'}).click();
  await page.getByLabel('Your question').fill('Where are the busiest times?');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  const retry=page.getByRole('button',{name:'Retry request'});
  await expect(retry).toBeVisible();
  expect(sent[1].provider).toEqual({mode:'gemini',fallback:{mode:'ollama',model}});

  modal=await settings(page);
  await expect(consent).toBeChecked();
  await consent.uncheck();
  await modal.getByRole('button',{name:'Close dialog'}).click();
  await retry.click();
  await expect(log.getByText('Use the built-in planner.')).toHaveCount(2);
  expect(sent[2].provider).toEqual({mode:'ollama',model});
  expect(sent[2].request_id).not.toEqual(sent[1].request_id);

  modal=await settings(page);
  await consent.check();
  await modal.getByRole('button',{name:'Close dialog'}).click();
  await page.reload();
  modal=await settings(page);
  await expect(consent).not.toBeChecked();
});

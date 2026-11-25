import {test,expect,type Request} from '@playwright/test';

test('workspace history, rename, archive, restore and deletion survive reload',async({page})=>{
  await page.goto('/');
  const workspace=page.getByLabel('Business workspace');
  const original=await workspace.inputValue();
  await page.getByLabel('Your question').fill('What roles do I have?');
  const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/chat'&&r.ok());
  await page.getByLabel('Your question').press('Enter');
  const answer=await (await response).json();
  await expect(page.locator('.chat-msg.planner')).toContainText(answer.reply.slice(0,20).replaceAll('**',''));
  await page.getByRole('button',{name:/^Manage What roles/i}).click();
  await page.getByLabel('Conversation title').fill('Role review');
  await page.getByRole('button',{name:'Save title'}).click();
  await expect(page.getByRole('button',{name:'Open Role review'})).toBeVisible();
  await workspace.selectOption('+');
  await page.getByLabel('Workspace name').fill('East shop');
  await page.getByRole('button',{name:'Create workspace',exact:true}).click();
  await expect(workspace).not.toHaveValue(original);
  await expect(page.getByRole('button',{name:'Open Role review'})).toHaveCount(0);
  await workspace.selectOption(original);
  await expect(page.getByRole('button',{name:'Open Role review'})).toBeVisible();
  await page.reload();
  await page.getByRole('button',{name:'Open Role review'}).click();
  await expect(page.locator('.chat-msg.manager')).toHaveText('What roles do I have?');
  await page.getByRole('button',{name:'Manage Role review'}).click();
  await page.getByRole('button',{name:'Archive conversation'}).click();
  await expect(page.getByRole('button',{name:'Open Role review'})).toHaveCount(0);
  await page.getByRole('button',{name:'Search conversations'}).click();
  await page.getByLabel('Archived conversations').check();
  await page.getByLabel('Search this workspace').fill('Role review');
  await page.getByRole('button',{name:'Manage Role review'}).click();
  await page.getByRole('button',{name:'Restore conversation'}).click();
  await page.getByRole('button',{name:'Manage Role review'}).click();
  await page.getByRole('button',{name:'Delete conversation',exact:true}).click();
  await page.getByRole('button',{name:'Confirm conversation deletion'}).click();
  await expect(page.getByRole('button',{name:'Open Role review'})).toHaveCount(0);
});

test('chat spreadsheet handoff preserves a confirmed column and original file after reload',async({page})=>{
  await page.goto('/');
  await page.getByLabel('Attach spreadsheet',{exact:true}).setInputFiles({
    name:'orders.csv',mimeType:'text/csv',buffer:Buffer.from('timestamp,Quantity,store_id\n2026-01-05 14:00,0,North\n2026-01-05 14:30,4,North\n')
  });
  await page.getByLabel('Your question').fill('Forecast this spreadsheet and create a staffing plan');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  const profile=page.getByRole('region',{name:'Spreadsheet profile'});
  await expect(profile).toContainText('2 rows');
  await profile.getByText('Review column mapping').click();
  await profile.getByLabel('Describe a column').fill('Quantity is the number of products sold.');
  await profile.getByRole('button',{name:'Confirm mapping'}).click();
  await expect(profile).toContainText('Quantity · confirmed');
  await page.reload();
  await page.getByRole('navigation').getByRole('button',{name:'Import data'}).click();
  await page.getByRole('button',{name:'orders.csv'}).click();
  await profile.getByRole('button',{name:'Prepare demand data'}).click();
  await expect(page.getByLabel('quantity column')).toHaveValue('Quantity');
  await expect(page.getByLabel('timestamp column')).toHaveValue('timestamp');
  await page.getByRole('button',{name:'Build demand'}).click();
  const isIntro = (url: string) => new URL(url).pathname === '/api/chat/intro';
  const activatedIntro = page.waitForResponse(response=>isIntro(response.url())&&response.ok()
    &&!!response.request().postDataJSON()?.dataset_id);
  await page.getByRole('button',{name:'Use this dataset'}).click();
  await expect(page.getByRole('heading',{name:'Active demand'})).toBeVisible();
  await activatedIntro;
  const introInputs: {dataset_id?:string;config?:unknown}[] = [];
  const requestedIntros = new Set<Request>();
  page.on('request',request=>{
    if(isIntro(request.url())&&request.method()==='POST'){
      requestedIntros.add(request);
      introInputs.push(request.postDataJSON());
    }
  });
  const restoredIntro=page.waitForResponse(response=>requestedIntros.has(response.request())&&response.ok());
  await page.reload();
  await restoredIntro;
  expect(introInputs.length).toBeGreaterThan(0);
  expect(introInputs.every(input=>input.dataset_id&&input.config)).toBe(true);
  await page.getByRole('navigation').getByRole('button',{name:'Import data'}).click();
  await expect(page.getByRole('heading',{name:'Active demand'})).toBeVisible();
});

test('natural business corrections require separate record and planning confirmation',async({page})=>{
  await page.goto('/');
  await page.getByLabel('Your question').fill('Baristas earn $23.');
  await page.getByRole('button',{name:'Ask',exact:true}).click();
  await page.getByRole('button',{name:'Confirm business requirements'}).click();
  await expect(page.getByRole('heading',{name:'Confirmed requirements'})).toBeVisible();
  await page.getByRole('button',{name:'Review team and rules'}).click();
  await page.getByRole('button',{name:'Preview planning changes'}).click();
  await expect(page.getByRole('heading',{name:'Planning configuration preview'})).toBeVisible();
  await page.getByRole('button',{name:'Apply changes to draft'}).click();
  const barista=page.locator('.role').filter({has:page.locator('input[value="barista"]')});
  await expect(barista.getByLabel('Hourly cost')).toHaveValue('23');
  await page.getByRole('button',{name:'Save workspace settings'}).click();
  await expect(page.getByText('Settings saved to this workspace.')).toBeVisible();
  await page.reload();
  await page.getByRole('navigation').getByRole('button',{name:'Business configuration'}).click();
  await expect(barista.getByLabel('Hourly cost')).toHaveValue('23');
});

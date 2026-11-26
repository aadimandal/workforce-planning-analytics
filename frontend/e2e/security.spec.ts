import {expect,test} from '@playwright/test';

test('browser escapes stored text, blocks foreign-origin writes and loads local assets',async({page,context})=>{
  const requests:string[]=[];
  const remote:string[]=[];
  context.on('request',request=>{
    requests.push(request.url());
    const url=new URL(request.url());
    if(['http:','https:','ws:','wss:'].includes(url.protocol)&&!['127.0.0.1','localhost','[::1]'].includes(url.hostname))remote.push(request.url());
  });
  const payload='<img src=x onerror="window.securityCanary=1">';
  const result=await page.request.post('/api/workspaces',{data:{name:payload}});
  expect(result.ok()).toBeTruthy();
  const workspace=(await result.json()).id;
  await page.goto('/?workspace='+workspace);
  const plannerOrigin=new URL(page.url()).origin;
  await expect(page.getByText(payload,{exact:true}).first()).toBeVisible();
  expect(await page.evaluate(()=>Reflect.get(window,'securityCanary'))).toBeUndefined();
  const home=await page.request.get('/');
  expect(home.headers()['content-security-policy']).toContain("script-src 'self'");
  expect(home.headers()['x-content-type-options']).toBe('nosniff');
  const before=await (await page.request.get('/api/workspaces')).json();
  const foreign=await context.newPage();
  await foreign.route('http://127.0.0.1:18799/**',route=>route.fulfill({contentType:'text/html',body:'<title>Synthetic hostile origin</title>'}));
  await foreign.goto('http://127.0.0.1:18799/attacker');
  await foreign.evaluate(async origin=>{
    try{
      await fetch(origin+'/api/workspaces',{method:'POST',credentials:'include',
        headers:{'Content-Type':'text/plain'},body:'{"name":"foreign-page-canary"}'});
    }catch{/* Browser may hide the refused cross-origin response. */}
  },plannerOrigin);
  const after=await (await page.request.get('/api/workspaces')).json();
  expect(after).toEqual(before);
  expect(remote).toEqual([]);
  expect(requests.length).toBeGreaterThan(5);
  await page.request.delete('/api/workspaces/'+workspace);
  await foreign.close();
});

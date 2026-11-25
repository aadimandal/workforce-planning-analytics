import {execFileSync} from 'node:child_process';
import {readFile, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';

const require = createRequire(new URL('../frontend/package.json', import.meta.url));
const {chromium} = require('@playwright/test');
const root = new URL('../', import.meta.url);
const models = ['qwen2.5:1.5b', 'qwen3:4b', 'gemma4:e2b-it-q4_K_M'];
const prompt = 'What demand do you expect next week?';
const [app, ollama, evidence] = process.argv.slice(2);
for (const url of [app, ollama].map(value => new URL(value))) {
  if (url.protocol !== 'http:' || !['127.0.0.1','localhost','[::1]'].includes(url.hostname) ||
      url.pathname !== '/' || url.username || url.password || url.search || url.hash) {
    throw Error('Use a loopback HTTP origin for both services.');
  }
}
if (!evidence) throw Error('Pass an output JSON path after the two loopback origins.');

async function ollamaRequest(path, payload) {
  const options = payload ? {method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(payload)} : {};
  const response = await fetch(ollama + path, {...options,signal:AbortSignal.timeout(45000)});
  if (!response.ok) throw Error('Ollama HTTP ' + response.status + ' at ' + path);
  return response.json();
}

async function body(response) {
  if (!response.ok()) throw Error('App HTTP ' + response.status() + ' at ' + response.url());
  return response.json();
}

function sys(command, args) {
  try { return execFileSync(command,args,{encoding:'utf8',timeout:3000}).trim(); } catch { return null; }
}
function host() {
  const percent = sys('memory_pressure',['-Q'])?.match(/free percentage: (\d+)%/);
  const swap = sys('sysctl',['-n','vm.swapusage']);
  const daemon = sys('lsof',['-tiTCP:'+new URL(ollama).port,'-sTCP:LISTEN'])?.split(/\s+/)[0];
  const children = daemon ? sys('pgrep',['-P',daemon])?.split(/\s+/).filter(Boolean)??[] : [];
  const shellRss = pid=>Number(sys('ps',['-o','rss=','-p',pid])) || null;
  const runner_rss_kib = children.map(shellRss).filter(value=>value!==null);
  return {free_percent:percent ? Number(percent[1]) : null, swap, ollama_rss_kib:daemon?shellRss(daemon):null, runner_rss_kib};
}
async function loaded() {
  const result = await ollamaRequest('/api/ps');
  return result.models.map(({name,digest,size,size_vram,context_length}) => ({name,digest,size,size_vram,context_length}));
}
async function release(model) {
  await ollamaRequest('/api/chat',{model,messages:[],stream:false,keep_alive:0});
  for(let attempt=0;attempt<20;attempt++){
    if (!(await loaded()).length) return;
    await new Promise(resolve=>setTimeout(resolve,250));
  }
  throw Error('Model failed to unload: ' + model);
}
async function coldLoad(model, num_ctx) {
  const started = performance.now();
  const result = await ollamaRequest('/api/chat',{
    model,messages:[{role:'user',content:'Return the JSON string value OK.'}],stream:false,think:false,
    keep_alive:'2m',format:{type:'object',properties:{value:{type:'string'}},required:['value']},
    options:{num_ctx,num_predict:24,seed:57,temperature:0}
  });
  const memory = await loaded();
  if (memory.length !== 1 || memory[0].name !== model) throw Error('Expected a single loaded model.');
  return {num_ctx,total_ms:performance.now()-started,load_ms:(result.load_duration??0)/1e6,
          generation_tokens:result.eval_count,loaded:memory[0],host:host()};
}
async function prepare(context) {
  const bytes=await readFile(new URL('data/sample/coffee_shop_sales.xlsx',root));
  const config=JSON.parse(await readFile(new URL('configs/coffee_shop_demo.json',root),'utf8'));
  const client=context.request;
  const workspace=await body(await client.post(app+'/api/workspaces',{data:{name:'Synthetic co-load coffee'}}));
  const raw=await body(await client.post(app+'/api/raw-datasets?workspace_id='+workspace.id,
    {multipart:{file:{name:'coffee.xlsx',mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer:bytes}}}));
  const mapping=config.input_mapping;
  const mapped=await body(await client.post(app+'/api/datasets/map',{data:{
    workspace_id:workspace.id,raw_id:raw.id,candidate_revision:raw.candidate_revision,config,
    timestamp_column:mapping.timestamp_column,time_column:mapping.time_column,location_column:mapping.location_column,
    quantity_column:mapping.quantity_column,datetime_format:mapping.datetime_format,day_first:mapping.day_first
  }}));
  const active=await body(await client.post(app+'/api/workspaces/'+workspace.id+'/activate',
    {data:{dataset_id:mapped.id,config}}));
  return {workspace_id:workspace.id,dataset_id:mapped.id,revision:active.revision,config,settings:config.backtest_settings};
}
async function exercise(context, model) {
  const client=context.request;
  const setup=await prepare(context);
  const started=performance.now();
  const job=await body(await client.post(app+'/api/jobs',{data:setup}));
  const getJob=async()=>body(await client.get(app+'/api/jobs/'+job.id));
  const measurements=[];
  let phase = await getJob();
  for (let turn=0;turn<4&&['queued','running'].includes(phase.status);turn++){
    const callStarted=performance.now();
    const answer=await body(await client.post(app+'/api/chat',{data:{message:prompt,provider:{mode:'ollama',model}}}));
    measurements.push({ms:performance.now()-callStarted,engine:answer.engine,model:answer.ai?.model??null,
      operations:answer.understood,verified_facts:answer.facts.length,model_status:answer.model_status??null,
      concurrent_job_stage:phase.stage,host:host(),loaded:await loaded()});
    phase=await getJob();
  }
  const deadline=performance.now()+90000;
  while(['queued','running'].includes(phase.status)&&performance.now()<deadline){
    await new Promise(resolve=>setTimeout(resolve,250));
    phase=await getJob();
  }
  if(phase.status!=='completed')throw Error('Concurrent coffee solve did not complete.');
  const result=await body(await client.get(app+'/api/jobs/'+job.id+'/results'));
  for (const [name,value] of Object.entries({demand_units:297,estimated_labor_cost:3354,paid_hours:165,uncovered_worker_slots:0})) {
    if(result.summary[name]!==value)throw Error('Concurrent coffee metrics failed reconciliation: '+name);
  }
  return {job_wall_including_poll_ms:performance.now()-started,analysis:result.summary,application_calls:measurements};
}

const cloud = await ollamaRequest('/api/status');
if(cloud.cloud?.disabled!==true || (await loaded()).length)throw Error('Require cloud-off Ollama with no loaded model.');
const browser=await chromium.launch();
const results={runtime:(await ollamaRequest('/api/version')).version,cloud_off:true,initial_host:host(),trials:[]};
try {
  for (const model of models) {
    const context=await browser.newContext();
    try {
      const page=await context.newPage();
      await page.goto(app);
      await page.getByRole('navigation',{name:'Main navigation'}).waitFor();
      const short=await coldLoad(model,2048);
      await release(model);
      const primary=await coldLoad(model,4096);
      const usage=await exercise(context,model);
      results.trials.push({model,short,primary,usage});
    } catch(error) {
      results.trials.push({model,error:String(error)});
    } finally {
      if((await loaded()).length)await release(model);
      await context.close();
      await writeFile(evidence,JSON.stringify(results,null,2)+'\n');
    }
  }
} finally {
  await browser.close();
}

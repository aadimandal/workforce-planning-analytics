import React, {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import '@fontsource-variable/archivo/wdth.css';
import './style.css';
import {uploadFile} from './upload-file';
import {OperationStatus, type Operation} from './operation-status';
import {addRole, addRule, editRole, editRule, forecastSettings, preparationSettings, removeRole, removeRule, shiftValue} from './config-model';
import {ForecastOptions, type ModelInfo, type ModelSelection} from './forecast-options';
import {CalendarEditor} from './calendar-editor';
import {FixedCoverageEditor} from './fixed-coverage-editor';
import {LocationOverridesEditor} from './location-overrides-editor';
import {ScheduleView} from './schedule-view';
import {PlanningGuide} from './planning-guide';
import {ChatPanel} from './chat-panel';
import {ResultsExplorer} from './analysis/explorer';
import type {CoverageRow} from './schedule-model';

type Row = Record<string, string | number | null>;
type Role = {role_id:string; hourly_cost:number; maximum_headcount:number|null};
type Config = {bucket_minutes:number; operating_hours:Record<string,string>; roles:Role[]; coverage_rules:Rule[]; shift_constraints:Record<string,number>; backtest_settings:Settings};
type Rule = {role_id:string; type:string; minimum_headcount?:number; demand_units_per_worker?:number; threshold?:number};
type Settings = ModelSelection & { metric:string; folds:number; training_days:number; evaluation_horizon_days:number; forecast_days:number; confidence_label:string};
type Dataset = {id:string; rows:number; locations:string[]; preview:Row[]};
type PlanSummary = {demand_units:number; paid_hours:number; active_hours:number; estimated_labor_cost:number;
  ordinary_shortage_slots:number; fixed_shortage_slots:number; uncovered_worker_slots:number;
  weighted_shortage:number; coverage_status:string; solver_status:string};
type Result = {run_id:string; dataset_id:string|null; dataset_revision:number|null; download_url:string;
  scope:{start:string;end:string;location:string|null;role:string|null}; model:string; status:string; weighted_shortage:number;
  estimated_labor_cost:number; summary:PlanSummary; forecast:Row[]; coverage:CoverageRow[];
  fixed_coverage:Row[]; shortages:Row[]; shifts:Row[]; scorecard:Row[]; forecast_diagnostics:Row[]};
type Scenario = Result & {label:string;comparison_id:string;parent_job_id:string};
// Vite proxies API calls locally. The production build and API share an origin.
const base = import.meta.env.VITE_API_BASE ?? '';
const currency = (amount:number) => amount.toLocaleString(undefined, {style:'currency',currency:'USD'});
class ApiError extends Error { constructor(public status:number, message:string){super(message);} }
async function api<T>(path:string, init?:RequestInit):Promise<T> { const r=await fetch(base+path,{credentials:'include',...init}); if(!r.ok){const body=await r.json().catch(()=>({})); throw new ApiError(r.status,typeof body.detail==='string'?body.detail:'Request failed');} return r.json(); }
const json=(data:unknown):RequestInit=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
async function importApi<T>(path:string, init:RequestInit):Promise<T>{
  try {return await api<T>(path,{...init,signal:AbortSignal.timeout(180_000)})}
  catch(error){
    if(error instanceof DOMException && error.name==='TimeoutError') throw new Error('The server took too long. Review the import and retry.');
    if(error instanceof TypeError) throw new Error('Cannot reach the server. Check the connection and retry.');
    throw error;
  }
}
const ISO_TIME=/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/;
function cell(value:unknown){if(value===null||value===undefined)return '';if(typeof value==='string'&&ISO_TIME.test(value)){const d=new Date(value.replace(' ','T'));if(!Number.isNaN(d.getTime()))return d.toLocaleString('en-US',{weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});}if(typeof value==='number'&&!Number.isInteger(value))return value.toLocaleString('en-US',{maximumFractionDigits:2});return String(value)}
function Grid({rows}:{rows:Row[]}) {if(!rows.length)return <p>No records.</p>; const columns=Object.keys(rows[0]);return <div className="table"><table><thead><tr>{columns.map(c=><th key={c}>{c.replaceAll('_',' ')}</th>)}</tr></thead><tbody>{rows.slice(0,250).map((row,i)=><tr key={i}>{columns.map(c=><td key={c} className={typeof row[c]==='number'?'num':undefined}>{cell(row[c])}</td>)}</tr>)}</tbody></table></div>}
function Sheet({title,help,children}:{title:string;help?:React.ReactNode;children:React.ReactNode}){return <section className="sheet"><div className="sheet-head"><h2>{title}</h2>{help&&<p>{help}</p>}</div><div className="sheet-body">{children}</div></section>}
function App({workspace, startupError}:{workspace:string;startupError:string}){
 const [catalog,setCatalog]=useState<ModelInfo[]>([]);
 const [page,setPage]=useState(new URLSearchParams(location.search).has('workspace')?'Results & Analysis':'Ask the planner'),[cfg,setCfg]=useState<Config|null>(null),[dataset,setDataset]=useState<Dataset|null>(null),[raw,setRaw]=useState<{id:string;columns:string[];rows:number;preview:Row[]}|null>(null),[mapping,setMapping]=useState({timestamp_column:'',time_column:'',location_column:'',quantity_column:'',default_location:'main_location'}),[result,setResult]=useState<Result|null>(null),[status,setStatus]=useState('Ready'),[error,setError]=useState(startupError),[comparison,setComparison]=useState<Row[]>([]);
 const [revision,setRevision]=useState(0),[candidate,setCandidate]=useState<Dataset|null>(null),[pending,setPending]=useState(false),[activeName,setActiveName]=useState(''),[candidateName,setCandidateName]=useState('');
 const [dateFormat,setDateFormat]=useState('Auto-detect mixed formats'),[dayFirst,setDayFirst]=useState(false),[dateConfirmed,setDateConfirmed]=useState(false),[datePreview,setDatePreview]=useState<{ambiguous:boolean;formats:string[];preview:Row[]}|null>(null);
 const [importIssues,setImportIssues]=useState<Row[]>([]);
 const [rejections,setRejections]=useState<Row[]>([]),[importCounts,setImportCounts]=useState('');
 const [reportRevision,setReportRevision]=useState<number|null>(null),[reportPage,setReportPage]=useState(1),[reportTotal,setReportTotal]=useState(0),[reportSearch,setReportSearch]=useState(''),[reportReason,setReportReason]=useState('');
 const [mappingName,setMappingName]=useState('My mapping');
 const [savedMapping,setSavedMapping]=useState<{id:string;revision:number}|null>(null);
 const [mappingConflict,setMappingConflict]=useState(false);
 const [resultSnapshot,setResultSnapshot]=useState('');
 const [comparisonId,setComparisonId]=useState(''),[scenario,setScenario]=useState<Scenario|null>(null);
 const scenarioRequest=useRef(0);
 const [operationalChat,setOperationalChat]=useState<{workspaceId:string;runId:string}|null>(null);
 const [configCandidate,setConfigCandidate]=useState<{config:Config;legacy:boolean;source:Partial<Config>}|null>(null),[legacyConfig,setLegacyConfig]=useState(false);
 const [legacySource,setLegacySource]=useState<Partial<Config>>({});
 const [operation,setOperation]=useState<Operation|null>(null);
 const importLock=useRef(false);
 const [importBusy,setImportBusy]=useState(false);
 const [checkingDates,setCheckingDates]=useState(false);
 const [dateRetry,setDateRetry]=useState(0);
 const [previewFailed,setPreviewFailed]=useState(false);
 const selectedSize=useRef<number|undefined>(undefined);
 function beginImport(filename:string, operation:string, message:string){
   if(importLock.current)return false;
   importLock.current=true;
   setImportBusy(true);
   setError('');
   setOperation({filename,fileBytes:selectedSize.current,operation,message,state:'working',started:Date.now()});
   return true;
 }
 function endImport(){
   importLock.current=false;
   setImportBusy(false);
 }
 function finishImport(state:'success'|'failure',operation:string,message:string){
   setOperation(old=>old && {...old,state,operation,message,transfer:undefined,finished:Date.now()});
   if(state==='failure')setError(message);
 }
 const candidateRevision=useRef<Promise<number>>(Promise.resolve(0));
 useEffect(()=>{
   Promise.all([api<Config>('/api/config/default'),api<ModelInfo[]>('/api/forecast/models')])
     .then(([config,models])=>{setCatalog(models);setCfg(config)}).catch(e=>setError(e.message));
 },[]);
 useEffect(()=>{
   if(!dataset)return;
   let current=true;
   api<ModelInfo[]>('/api/forecast/models?dataset_id='+encodeURIComponent(dataset.id))
     .then(models=>{if(current)setCatalog(models)}).catch(e=>{if(current)setError(e.message)});
   return ()=>{current=false};
 },[dataset?.id]);
 useEffect(()=>{
   setDateConfirmed(false);
   setDatePreview(null);
   setPreviewFailed(false);
   if(!raw||!cfg||!mapping.timestamp_column){setCheckingDates(false);return}
   const controller=new AbortController();
   setCheckingDates(true);
   const op={filename:candidateName,fileBytes:selectedSize.current,started:Date.now()};
   setOperation({...op,state:'working',operation:'Checking date and time formats',message:'Reading examples from the selected columns.'});
   api<{ambiguous:boolean;formats:string[];preview:Row[]}>('/api/datasets/date-preview',{
     ...json({raw_id:raw.id,workspace_id:workspace,config:cfg,timestamp_column:mapping.timestamp_column,
       time_column:mapping.time_column||null,datetime_format:dateFormat,day_first:dayFirst}),
     signal:AbortSignal.any([controller.signal,AbortSignal.timeout(180_000)])
   }).then(value=>{
     if(controller.signal.aborted||importLock.current)return;
     setDatePreview(value);
     setOperation({...op,state:'success',finished:Date.now(),operation:'Ready to map columns',
       message:raw.rows.toLocaleString()+' source records read. '+(value.ambiguous?'Confirm the date order before building demand.':'Review the columns and date examples, then build demand.')});
   }).catch(err=>{
     if(controller.signal.aborted||importLock.current)return;
     setPreviewFailed(true);
     const message='Date preview failed. Check the timestamp columns and retry. '+String(err);
     setOperation({...op,state:'failure',finished:Date.now(),operation:'Check date settings',message});
   }).finally(()=>{if(!controller.signal.aborted)setCheckingDates(false)});
   return ()=>controller.abort();
 },[raw,mapping.timestamp_column,mapping.time_column,dateFormat,dayFirst,workspace,dateRetry]);
 const previousBucket=useRef(cfg?.bucket_minutes);
 useEffect(()=>{
   if(previousBucket.current!==cfg?.bucket_minutes && candidate && !raw){
     setCandidate(null);setOperation(null);setError('Planning interval changed. Select the file again to validate it.');
   }
   previousBucket.current=cfg?.bucket_minutes;
 },[cfg?.bucket_minutes,candidate,raw]);
 function invalidateCandidate(){
   return importApi<{candidate_revision:number}>('/api/workspaces/'+workspace+'/invalidate-candidate',{method:'POST'})
     .then(value=>value.candidate_revision);
 }
 const prepSettings=cfg?preparationSettings(cfg):'';
 useEffect(()=>{
   if(!raw||!workspace)return;
   setCandidate(null);setReportRevision(null);setImportCounts('');setRejections([]);setImportIssues([]);
   setOperation(old=>old?.state==='working'?old:null);
   setError('');
   const next=candidateRevision.current.catch(()=>0).then(invalidateCandidate);
   candidateRevision.current=next;
   next.catch(err=>{if(candidateRevision.current===next)setError(String(err))});
 },[raw,mapping.timestamp_column,mapping.time_column,mapping.location_column,mapping.quantity_column,mapping.default_location,dateFormat,dayFirst,dateConfirmed,prepSettings,workspace]);
 useEffect(()=>{
   if(!raw||reportRevision===null)return;
   let current=true;
   const params=new URLSearchParams({workspace_id:workspace,candidate_revision:String(reportRevision),page:String(reportPage),search:reportSearch,reason:reportReason});
   api<{items:Row[];total:number}>('/api/raw-datasets/'+raw.id+'/rejections?'+params)
     .then(r=>{if(current){setRejections(r.items);setReportTotal(r.total)}}).catch(e=>{if(current)setError(String(e))});
   return ()=>{current=false};
 },[raw,workspace,reportRevision,reportPage,reportSearch,reportReason]);
 async function upload(file:File,mode:'canonical'|'raw'){
   if(importLock.current||!cfg||!workspace)return;
   selectedSize.current=file.size;
   beginImport(file.name,'File selected','Preparing the upload request.');
   setPending(true);setCandidate(null);setCandidateName(file.name);setResult(null);
   setRaw(null);setImportCounts('');setImportIssues([]);setRejections([]);setReportRevision(null);setDatePreview(null);
   try{
     candidateRevision.current=candidateRevision.current.catch(()=>0);
     await candidateRevision.current;
     setOperation(old=>old&&{...old,operation:'Uploading file',message:'Sending the selected file to the planning server.'});
     const canonical=mode==='canonical';
     const route=canonical?'/api/datasets?workspace_id='+workspace+'&bucket_minutes='+cfg.bucket_minutes:'/api/raw-datasets?workspace_id='+workspace;
     type RawFile={id:string;columns:string[];preview:Row[];rows:number};
     const reply=await uploadFile<Dataset|RawFile>(base+route,file,
       transfer=>setOperation(old=>old&&{...old,transfer}),
       ()=>setOperation(old=>old&&{...old,transfer:undefined,operation:canonical?'Reading and validating records':'Reading file and identifying columns',
         message:'Upload complete. Waiting for the server to finish.'}));
     if('columns' in reply){
       setRaw(reply);setMapping({...mapping,timestamp_column:reply.columns[0]??''});
       finishImport('success','File ready for mapping',reply.rows.toLocaleString()+' source records read. Review the column mapping.');
     }else{
       setCandidate(reply);
       finishImport('success','Dataset ready for review','Accepted: '+reply.rows.toLocaleString()+'. Rejected: 0. No warnings. Review the candidate, then choose Use this dataset.');
     }
   }catch(e){finishImport('failure','Import failed','Replacement not ready. '+String(e)+(dataset?' Select a corrected file or explicitly reuse the previous dataset.':' Select the file again after correcting the problem.'))}
   finally{endImport()}
 }
 async function activate(d:Dataset,name:string){
   if(!beginImport(name,'Confirming active dataset','Waiting for the server to confirm the dataset revision.'))return;
   setOperation(old=>old&&{...old,fileBytes:undefined});
   try{
     if(d.id===dataset?.id)await candidateRevision.current.catch(()=>0);
     else await candidateRevision.current;
     const w=await importApi<{revision:number}>('/api/workspaces/'+workspace+'/activate',json({dataset_id:d.id,config:cfg}));
     setRevision(w.revision);setDataset(d);setActiveName(name);setCandidate(null);setRaw(null);setPending(false);setResult(null);
     setImportCounts('');setImportIssues([]);setReportRevision(null);setRejections([]);
     finishImport('success','Dataset active',d.rows.toLocaleString()+' demand intervals available for planning.');
   }catch(e){finishImport('failure','Activation was not confirmed',String(e)+' Review the dataset before continuing.')}
   finally{endImport()}
 }
 async function map(){
   if(!raw||!cfg||checkingDates||!beginImport(candidateName,'Validating records and preparing demand','Checking the mapping, operating hours and demand intervals.'))return;
   setCandidate(null);setImportIssues([]);setRejections([]);setReportRevision(null);setImportCounts('');
   try{
     const generation=candidateRevision.current.catch(invalidateCandidate);
     candidateRevision.current=generation;
     const candidate_revision=await generation;
     const data=await importApi<Dataset & {issues:Row[];invalid_rows:number;total_rows:number;accepted_rows:number}>('/api/datasets/map',
       json({raw_id:raw.id,workspace_id:workspace,candidate_revision,config:cfg,...mapping,time_column:mapping.time_column||null,
         location_column:mapping.location_column||null,quantity_column:mapping.quantity_column||null,datetime_format:dateFormat,day_first:dayFirst,date_order_confirmed:dateConfirmed}));
     if(candidateRevision.current!==generation)throw new Error('Settings changed. Build demand again.');
     const counts='Accepted: '+data.accepted_rows.toLocaleString()+'. Rejected: '+data.invalid_rows.toLocaleString()+'.';
     setImportCounts(counts);setReportPage(1);setReportRevision(candidate_revision);
     if(!data.id){
       setImportIssues(data.issues);
       finishImport('failure','Validation blocked','Some records are outside operating hours. Review the hours and mapping; up to 100 affected time blocks are shown.');
       return;
     }
     setCandidate(data);
     finishImport('success','Dataset ready for review',counts+(data.invalid_rows?' Warning: review excluded records before activation.':' No warnings. Review the candidate before activation.'));
   }catch(e){finishImport('failure','Demand preparation failed',String(e)+' Check the mapping and date settings, then build demand again.')}
   finally{endImport()}
 }
 function chooseFile(event:React.ChangeEvent<HTMLInputElement>,mode:'canonical'|'raw'){
   const file=event.currentTarget.files?.[0];
   event.currentTarget.value='';
   if(file)void upload(file,mode);
 }
 async function wait(id:string){for(;;){const j=await api<{status:string;stage:string;error:string|null}>('/api/jobs/'+id);setStatus(j.stage);if(j.status==='failed')throw new Error(j.error??'Calculation failed');if(j.status==='completed')return;await new Promise(r=>setTimeout(r,700))}}
 const [busy,setBusy]=useState(false);
 const inputSnapshot=JSON.stringify({dataset:dataset?.id,revision,config:cfg,pending});
 const currentSnapshot=useRef(inputSnapshot);
 currentSnapshot.current=inputSnapshot;
 async function run(){
   if(!cfg||!dataset||busy||pending)return;
   const snapshot=inputSnapshot;
   setBusy(true);setError('');setResult(null);setComparison([]);setScenario(null);setComparisonId('');
   scenarioRequest.current++;
   try{
     const j=await api<{id:string}>('/api/jobs',json({dataset_id:dataset.id,workspace_id:workspace,revision,config:cfg,settings:cfg.backtest_settings}));
     await wait(j.id);
     const completed=await api<Result>('/api/jobs/'+j.id+'/results');
     if(snapshot!==currentSnapshot.current)return;
     setResult(completed);setResultSnapshot(snapshot);setPage('Results');
   }catch(e){if(snapshot===currentSnapshot.current)setError(String(e))}
   finally{setBusy(false)}
 }
 async function openRun(runId:string){
   const request=++scenarioRequest.current;
   const snapshot=inputSnapshot;
   try{
     const completed=await api<Result>('/api/runs/'+encodeURIComponent(runId));
     if(request!==scenarioRequest.current||snapshot!==currentSnapshot.current)return;
     setComparison([]);setComparisonId('');setScenario(null);
     setResult(completed);setResultSnapshot(snapshot);setPage('Results');
   }catch(e){if(request===scenarioRequest.current)setError(String(e))}
 }
 async function compare(){
   if(!result?.dataset_id||stale)return;
   setScenario(null);setComparison([]);setComparisonId('');
   const request=++scenarioRequest.current;
   const snapshot=inputSnapshot;
   try{
     const j=await api<{id:string}>('/api/runs/'+result.run_id+'/comparison',{method:'POST'});
     await wait(j.id);
     if(request!==scenarioRequest.current||snapshot!==currentSnapshot.current)return;
     const c=await api<{summary:Row[]}>('/api/jobs/'+j.id+'/comparison');
     if(request===scenarioRequest.current&&snapshot===currentSnapshot.current){setComparison(c.summary);setComparisonId(j.id)}
   }catch(e){if(request===scenarioRequest.current&&snapshot===currentSnapshot.current)setError(String(e))}
 }
 async function chooseScenario(label:string){const request=++scenarioRequest.current;setScenario(null);if(!label||!comparisonId)return;try{const value=await api<Scenario>('/api/jobs/'+comparisonId+'/scenarios/'+encodeURIComponent(label));if(request===scenarioRequest.current)setScenario(value)}catch(e){if(request===scenarioRequest.current)setError(String(e))}}
 async function inspectConfig(text:string){try{const source=JSON.parse(text);const checked=await api<{config:Config;effective_roles:Role[];effective_rules:Rule[];legacy_role_definitions:boolean}>('/api/config/inspect',json({config:source}));const settings=forecastSettings(source.backtest_settings??{},catalog.filter(m=>m.default_enabled).map(m=>m.id));setConfigCandidate({config:{...checked.config,roles:checked.effective_roles,coverage_rules:checked.effective_rules,shift_constraints:source.shift_constraints??{},backtest_settings:settings},legacy:checked.legacy_role_definitions,source:checked.config});setError('')}catch(e){setError(String(e));setConfigCandidate(null)}}
 function exportConfig(){
   if(!cfg)return;
   const documentConfig:Partial<Config> = {...cfg};
   if(legacyConfig){
     // The form displays effective rows, but legacy documents can also carry independent, shadowed arrays.
     for(const key of ['roles','coverage_rules'] as const){
       if(Object.hasOwn(legacySource,key)) Object.assign(documentConfig,{[key]:legacySource[key]});
       else delete documentConfig[key];
     }
   }
   const link=document.createElement('a');
   link.href=URL.createObjectURL(new Blob([JSON.stringify(documentConfig,null,2)],{type:'application/json'}));
   link.download='planning-configuration.json';
   link.click();
   URL.revokeObjectURL(link.href);
 }
 async function saveMapping(saveAsNew=false){const profile={version:1,name:mappingName,mapping,dateFormat,dayFirst};try{const response=savedMapping&&!saveAsNew?await api<{id:string;revision:number}>('/api/mappings/'+savedMapping.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:savedMapping.revision,profile})}):await api<{id:string;revision:number}>('/api/mappings',json(profile));setSavedMapping(response);localStorage.setItem('workforce-mapping-id',response.id);const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(profile,null,2)],{type:'application/json'}));a.download='demand-mapping.json';a.click();URL.revokeObjectURL(a.href);setStatus('Mapping saved and exported.');setMappingConflict(false);setError('')}catch(e){if(e instanceof ApiError&&(e.status===409||e.status===404))setMappingConflict(true);setError(String(e))}}
 function loadMapping(text:string){try{const profile=JSON.parse(text);if(profile.version!==1||!profile.mapping||typeof profile.mapping.timestamp_column!=='string')throw new Error('Unsupported mapping file.');const fields=['timestamp_column','time_column','location_column','quantity_column'] as const;const missing=raw?fields.map(k=>profile.mapping[k]).filter((v:unknown)=>typeof v==='string'&&v&&!raw.columns.includes(v)):[];if(missing.length)throw new Error('Missing source columns: '+missing.join(', '));setMapping(profile.mapping);setDateFormat(profile.dateFormat??'Auto-detect mixed formats');setDayFirst(Boolean(profile.dayFirst));setMappingName(String(profile.name??'My mapping'));setStatus('Mapping loaded; review and validate before use.');setError('');return true}catch(e){setError(String(e));return false}}
 const sections=['Ask the planner','Dashboard','Import data','Business configuration','Demand & risk','Generate plan','Results','Results & Analysis','Planning guide'];
 const LABEL:Record<string,string>={'Ask the planner':'Ask','Dashboard':'Overview','Import data':'Data','Business configuration':'Team & rules','Demand & risk':'Forecast','Generate plan':'Run plan','Results':'Results','Results & Analysis':'Analysis','Planning guide':'Guide'};
 const HEAD:Record<string,[string,string]>={
  'Dashboard':['Overview','Where your staffing plan stands, and what to do next.'],
  'Import data':['Booking data','Bring in your bookings so the forecast has history to learn from.'],
  'Business configuration':['Team and rules','Who you staff, what they cost, when you are open and how many people each role needs.'],
  'Demand & risk':['Forecast settings','How far ahead to plan, and how much cushion to keep for busier days.'],
  'Generate plan':['Run the plan','Forecast demand, then minimize uncovered staffing requirements and estimated wages.'],
  'Results':['Results','Shifts, coverage and cost from the latest run.'],
  'Results & Analysis':['Results and analysis','Open saved planning runs and explore them by period, product and measure.'],
  'Planning guide':['Guide','How the planner works and how to get a reliable schedule.']};
 const stale=!!result&&resultSnapshot!==inputSnapshot;
 return <main className={page==='Ask the planner'?'app is-chat':'app'}>
 <header className="topbar"><div className="brand" aria-label="Workforce Planning"><span className="brand-mark" aria-hidden="true"><i/><i/><i/></span><span className="brand-name">Workforce Planning</span></div>
 <nav aria-label="Sections">{sections.map(s=><button key={s} aria-label={s} aria-current={page===s?'page':undefined} disabled={importBusy&&s==='Business configuration'} className={page===s?'tab active':'tab'} onClick={()=>setPage(s)}><span>{LABEL[s]}</span></button>)}</nav>
 <div className="source" title="Data the planner uses">{dataset&&!pending?activeName:'Sample data'}</div></header>
 <article className={'page page-'+(LABEL[page]??'x').toLowerCase().replace(/[^a-z]+/g,'-')}>
 {page!=='Ask the planner'&&<div className="page-head"><h1>{HEAD[page]?.[0]??page}</h1><p>{HEAD[page]?.[1]}</p></div>}
 {operation&&(page==='Import data'||importBusy)&&<OperationStatus title="Dataset import" value={operation}/>}{error&&!(page==='Import data'&&operation?.state==='failure'&&operation.message===error)&&<div role="alert" className="error">{error}</div>}
 {page==='Dashboard'&&<ol className="checklist">
  <li className={dataset&&!pending?'done':'todo'}><div><h2>Booking data</h2><p>{dataset?`${activeName}: ${dataset.rows.toLocaleString()} half-hour intervals for ${dataset.locations.join(', ')}.`:'No bookings loaded yet. Until you add yours, the planner chat answers from sample data.'}{pending?' A replacement file is waiting for review, so planning is paused.':''}</p></div><button onClick={()=>setPage('Import data')}>{dataset?'Review data':'Add bookings'}</button></li>
  <li className={cfg?'done':'todo'}><div><h2>Team and rules</h2><p>{cfg?`${cfg.roles.length} ${cfg.roles.length===1?'role':'roles'} (${cfg.roles.map(r=>r.role_id).join(', ')}) and ${cfg.coverage_rules.length} coverage ${cfg.coverage_rules.length===1?'rule':'rules'}.`:'Loading settings.'}</p></div><button onClick={()=>setPage('Business configuration')}>Edit team and rules</button></li>
  <li className={result?(stale?'stale':'done'):'todo'}><div><h2>Staffing plan</h2><p>{result?`${stale?'Built from earlier inputs. ':''}Estimated labor ${currency(result.summary.estimated_labor_cost)}, uncovered worker-intervals ${result.summary.uncovered_worker_slots}.`:'No plan yet.'}</p></div><button className="primary" onClick={()=>setPage(dataset&&!pending?'Generate plan':'Import data')}>{dataset&&!pending?'Generate staffing plan':'Import data'}</button></li>
 </ol>}
 {page==='Dashboard'&&<p className="aside-note">Prefer to just ask? <button className="link" onClick={()=>setPage('Ask the planner')}>Ask the planner</button> how many people you need, when, and what it costs.</p>}
 {page==='Import data'&&<fieldset className="import-controls" disabled={importBusy}>
  <Sheet title="Choose your data" help={<>Active: {dataset?`${activeName}, ${dataset.rows.toLocaleString()} intervals`:'none yet'}.{pending?' A replacement is pending, so planning is paused.':''}</>}>
   {pending&&dataset&&<button onClick={()=>activate(dataset,activeName)}>Continue with previous dataset</button>}
   <div className="choice"><label>Ready-to-use demand CSV/XLSX <input disabled={!workspace||!cfg} type="file" accept=".csv,.xlsx" onChange={e=>chooseFile(e,'canonical')}/></label><p className="hint">Columns location_id, bucket_start and demand_units, in local business time.</p></div>
   <div className="choice"><label>Or upload a raw sales/booking export <input disabled={!workspace||!cfg} type="file" accept=".csv,.xlsx" onChange={e=>chooseFile(e,'raw')}/></label><p className="hint">Each record is counted, or its quantity summed, at its timestamp. Tables are not joined.</p></div>
  </Sheet>
  {raw&&<Sheet title="Map columns" help="Tell the planner which column holds each piece of information.">
   <div className="fields">{(['timestamp_column','time_column','location_column','quantity_column'] as const).map(k=><label key={k}>{k.replaceAll('_',' ')} <select value={mapping[k]} onChange={e=>setMapping({...mapping,[k]:e.target.value})}><option value="">{k==='timestamp_column'?'Choose':'None'}</option>{raw.columns.map(c=><option key={c}>{c}</option>)}</select></label>)}</div>
   {datePreview&&<><div className="fields"><label>Date format <select value={dateFormat} onChange={e=>setDateFormat(e.target.value)}>{datePreview.formats.map(x=><option key={x}>{x}</option>)}</select></label>{datePreview.ambiguous&&<label>Date order <select value={String(dayFirst)} onChange={e=>setDayFirst(e.target.value==='true')}><option value="false">Month / day / year</option><option value="true">Day / month / year</option></select></label>}</div>{datePreview.ambiguous&&<label className="check"><input type="checkbox" checked={dateConfirmed} onChange={e=>setDateConfirmed(e.target.checked)}/> I confirmed the date order</label>}<Grid rows={datePreview.preview}/></>}
   {previewFailed&&<button onClick={()=>setDateRetry(value=>value+1)}>Retry date preview</button>}
   <div className="actions"><button className="primary" disabled={checkingDates||previewFailed} onClick={map}>Build demand</button></div>
   {importIssues.length>0&&<><h3>Outside operating hours</h3><Grid rows={importIssues}/></>}
   <h3>First rows of the file</h3><Grid rows={raw.preview}/>
  </Sheet>}
  {candidate&&<Sheet title={`Review candidate: ${candidateName}`} help={`${candidate.rows.toLocaleString()} intervals for ${candidate.locations.join(', ')}.`}><Grid rows={candidate.preview}/><div className="actions"><button className="primary" onClick={()=>activate(candidate,candidateName)}>Use this dataset</button></div></Sheet>}
  {dataset&&<Sheet title="Active demand" help={`${dataset.rows.toLocaleString()} intervals in use.`}><Grid rows={dataset.preview}/></Sheet>}
 </fieldset>}
 {page==='Import data'&&raw&&<fieldset className="import-controls" disabled={importBusy}><Sheet title="Reusable mapping" help="Save this column mapping to reuse with next month's export. Mappings match column names exactly.">
  <div className="fields"><label>Mapping name <input value={mappingName} onChange={e=>setMappingName(e.target.value)}/></label></div>
  <div className="actions"><button onClick={()=>saveMapping()}>Save and export mapping</button><button onClick={async()=>{try{const id=savedMapping?.id??localStorage.getItem('workforce-mapping-id');if(!id)throw new Error('No saved mapping found.');const saved=await api<{id:string;revision:number;profile:unknown}>('/api/mappings/'+id);if(loadMapping(JSON.stringify(saved.profile)))(setSavedMapping({id:saved.id,revision:saved.revision}),setMappingConflict(false))}catch(e){setError(String(e))}}}>Reload saved mapping</button></div>
  {mappingConflict&&<div role="alert" className="error"><p>The saved mapping changed or is no longer available. Reload it to use the server version, or save your current edits as a new mapping.</p><button onClick={()=>saveMapping(true)}>Save current edits as new</button></div>}
  <label>Import mapping JSON <input type="file" accept=".json" onChange={e=>{const file=e.target.files?.[0];if(file)file.text().then(text=>{if(loadMapping(text)){setSavedMapping(null);setMappingConflict(false)}})}}/></label>
  <p className="hint">Saved mappings last while the server runs. Export the JSON to keep one after a restart.</p>
 </Sheet></fieldset>}
 {page==='Import data'&&importCounts&&<section className="sheet" aria-label="Import validation"><div className="sheet-head"><h2>Validation results</h2><p>{importCounts}</p></div><div className="sheet-body">{raw&&reportRevision!==null&&<><p className="hint">Excluded rows are warnings. Rows outside opening hours block preparation. Record numbers count from the first row after the header.</p><div className="fields"><label>Search <input value={reportSearch} onChange={e=>{setReportSearch(e.target.value);setReportPage(1)}}/></label><label>Reason <select value={reportReason} onChange={e=>{setReportReason(e.target.value);setReportPage(1)}}><option value="">All reasons</option><option>Invalid date or time</option><option>Missing location</option><option>Quantity must be a nonnegative number</option></select></label></div><Grid rows={rejections}/><div className="pager"><span>{reportTotal.toLocaleString()} matching rows, page {reportPage}</span><button disabled={reportPage<=1} onClick={()=>setReportPage(reportPage-1)}>Previous</button><button disabled={reportPage*50>=reportTotal} onClick={()=>setReportPage(reportPage+1)}>Next</button><a className="button" href={base+'/api/raw-datasets/'+raw.id+'/rejections.csv?'+new URLSearchParams({workspace_id:workspace,candidate_revision:String(reportRevision)})}>Download all rejections</a></div></>}</div></section>}
 {page==='Business configuration'&&cfg&&<>
  <Sheet title="Opening hours" help="Hours as HH:MM-HH:MM. The planner only staffs time inside these hours."><CalendarEditor config={cfg} onChange={setCfg}/></Sheet>
  <Sheet title="Roles" help="Each role you schedule, its hourly cost and the most people of that role who can work at once.">
   {cfg.roles.map((r,i)=><div className="row-card role" key={i}><div className="fields"><label>Role <input value={r.role_id} onChange={e=>{try{setCfg(editRole(cfg,i,'role_id',e.target.value))}catch(error){setError(String(error))}}}/></label><label>Hourly cost <input type="number" min="0" value={r.hourly_cost} onChange={e=>{try{setCfg(editRole(cfg,i,'hourly_cost',Number(e.target.value)))}catch(error){setError(String(error))}}}/></label><label>Maximum concurrent staff <input type="number" min="0" value={r.maximum_headcount??''} onChange={e=>{try{setCfg(editRole(cfg,i,'maximum_headcount',e.target.value===''?null:Number(e.target.value)))}catch(error){setError(String(error))}}}/></label></div><button type="button" className="quiet" onClick={()=>{try{setCfg(removeRole(cfg,i))}catch(error){setError(String(error))}}}>Remove role</button></div>)}
   <button type="button" onClick={()=>setCfg(addRole(cfg))}>Add role</button>
  </Sheet>
  <Sheet title="Coverage rules" help="How many people each role needs. Minimum staff is always on; demand per worker grows with bookings; a threshold adds staff once bookings pass a level. The largest rule wins in each half hour.">
   {cfg.coverage_rules.map((rule,i)=><div className="row-card" key={i}><div className="fields"><label>Role <select disabled={legacyConfig} value={rule.role_id} onChange={e=>{try{setCfg(editRule(cfg,i,'role_id',e.target.value))}catch(error){setError(String(error))}}}>{cfg.roles.map(role=><option key={role.role_id}>{role.role_id}</option>)}</select></label><label>Rule <select value={rule.type} onChange={e=>{try{setCfg(editRule(cfg,i,'type',e.target.value))}catch(error){setError(String(error))}}}><option value="static">Minimum staff</option><option value="ratio">Demand per worker</option><option value="threshold">Demand threshold</option></select></label>{(rule.type==='static'||rule.type==='threshold')&&<label>Minimum staff <input type="number" min="0" value={rule.minimum_headcount??0} onChange={e=>{try{setCfg(editRule(cfg,i,'minimum_headcount',Number(e.target.value)))}catch(error){setError(String(error))}}}/></label>}{rule.type==='ratio'&&<label>Demand units per worker <input type="number" min="0" value={rule.demand_units_per_worker??0} onChange={e=>{try{setCfg(editRule(cfg,i,'demand_units_per_worker',Number(e.target.value)))}catch(error){setError(String(error))}}}/></label>}{rule.type==='threshold'&&<label>Threshold <input type="number" min="0" value={rule.threshold??0} onChange={e=>{try{setCfg(editRule(cfg,i,'threshold',Number(e.target.value)))}catch(error){setError(String(error))}}}/></label>}</div>{!legacyConfig&&<button type="button" className="quiet" onClick={()=>{try{setCfg(removeRule(cfg,i))}catch(error){setError(String(error))}}}>Remove rule</button>}</div>)}
   {!legacyConfig&&<button type="button" onClick={()=>{try{setCfg(addRule(cfg))}catch(error){setError(String(error))}}}>Add coverage rule</button>}
   <FixedCoverageEditor config={cfg} onChange={setCfg}/><LocationOverridesEditor config={cfg} locations={dataset?.locations??[]} onChange={setCfg}/>
  </Sheet>
  <Sheet title="Shift limits" help="Shortest and longest shift, how often shifts may start, and paid setup and handover time around each shift. Breaks and overtime are not modelled yet."><div className="fields">{['minimum_hours','maximum_hours','start_increment_minutes','pre_shift_buffer_minutes','post_shift_buffer_minutes'].map(k=><label key={k}>{k.replaceAll('_',' ')} <input type="number" value={shiftValue(cfg.shift_constraints,k,cfg.bucket_minutes)} onChange={e=>setCfg({...cfg,shift_constraints:{...cfg.shift_constraints,[k]:Number(e.target.value)}})}/></label>)}</div></Sheet>
  <Sheet title="Import or export setup" help="Save these settings as a file, or load a file you saved earlier.">
   <label>Choose configuration JSON <input type="file" accept=".json" onChange={e=>{const file=e.target.files?.[0];if(file)file.text().then(inspectConfig)}}/></label>
   {configCandidate&&<div className="notice"><p>Checked: {configCandidate.config.roles.length} roles. Applying it clears the last plan, and the data may need checking again.</p><button className="primary" onClick={()=>{setCfg(configCandidate.config);setLegacyConfig(configCandidate.legacy);setLegacySource(configCandidate.source);setConfigCandidate(null);setResult(null)}}>Apply configuration</button></div>}
   <div className="actions"><button onClick={exportConfig}>Export current configuration</button></div>
   {legacyConfig&&<p className="hint">This file uses older role definitions. Your edits update them and keep their other fields.</p>}
  </Sheet></>}
 {page==='Demand & risk'&&cfg&&<>
  <Sheet title="Planning protection" help="Typical plans for an ordinary day (P50). Cautious plans for a busier one (P80), Conservative for a very busy one (P90). Methods without quantiles use their past errors instead.">
   <div className="fields"><label>Demand risk <select value={cfg.backtest_settings.confidence_label} onChange={e=>setCfg({...cfg,backtest_settings:{...cfg.backtest_settings,confidence_label:e.target.value}})}><option>Typical</option><option>Cautious</option><option>Conservative</option></select></label><label>Future days <input type="number" min="1" max="56" value={cfg.backtest_settings.forecast_days} onChange={e=>setCfg({...cfg,backtest_settings:{...cfg.backtest_settings,forecast_days:Number(e.target.value)}})}/></label></div>
  </Sheet>
  <Sheet title="Forecasting methods" help="Every selected method is tested on the same past weeks, and the one with the lowest error is used."><details><summary>Advanced forecasting settings</summary><ForecastOptions catalog={catalog} settings={cfg.backtest_settings} onChange={settings=>setCfg({...cfg,backtest_settings:settings})}/><div className="fields"><label>Evaluation metric <select value={cfg.backtest_settings.metric} onChange={e=>setCfg({...cfg,backtest_settings:{...cfg.backtest_settings,metric:e.target.value}})}><option value="wape">WAPE</option><option value="mae">MAE</option></select></label>{(['folds','training_days','evaluation_horizon_days'] as const).map(key=><label key={key}>{key.replaceAll('_',' ')} <input type="number" min="1" step="1" value={cfg.backtest_settings[key]} onChange={e=>setCfg({...cfg,backtest_settings:{...cfg.backtest_settings,[key]:Number(e.target.value)}})}/></label>)}</div></details></Sheet></>}
 {page==='Generate plan'&&<section className="run"><div className="run-copy"><p className="run-state">{pending?'A replacement dataset is waiting for review. Confirm it on the Data page before planning.':dataset?`${activeName}: ${dataset.rows.toLocaleString()} half-hour intervals ready.`:'Import booking data first.'}</p>{cfg&&<p className="hint">Plans {cfg.backtest_settings.forecast_days} days ahead for {cfg.backtest_settings.confidence_label.toLowerCase()} demand, with {cfg.roles.length} {cfg.roles.length===1?'role':'roles'}.</p>}</div><button className="primary big" disabled={!dataset||busy||pending} onClick={run}>Generate plan</button><p role="status" className="run-status">{status}</p></section>}
 {page==='Results'&&(!result?<div className="empty"><p>No plan yet. Generate one and the shifts, coverage and cost appear here.</p><button className="primary" onClick={()=>setPage('Generate plan')}>Run the plan</button></div>:<>
  {stale&&<p role="alert" className="error">These results use earlier data or settings. Generate a new plan to reflect the current inputs.</p>}
  <section className="ledger" aria-label="Plan summary"><h2 className="visually-hidden">Plan summary</h2>
   <div><span>Estimated labor</span><strong>{currency(result.summary.estimated_labor_cost)}</strong></div>
   <div><span>Uncovered worker-intervals</span><strong className={result.summary.uncovered_worker_slots>0?'bad':'good'}>{result.summary.uncovered_worker_slots}</strong></div>
   <div><span>Forecast method</span><strong className="small">{catalog.find(m=>m.id===result.model)?.label??result.model.replaceAll('_',' ')}</strong></div>
   <div><span>Coverage status</span><strong className="small">{result.summary.coverage_status==='covered'?'Covered':'Coverage shortfall'}</strong></div>
  </section>
  <p className="hint">Run <code>{result.run_id}</code> · {result.scope.start} through {result.scope.end} · {result.scope.location??'All locations'} · {result.scope.role??'All roles'} · Demand {result.summary.demand_units.toLocaleString()} · Paid hours {result.summary.paid_hours.toLocaleString()} · Active hours {result.summary.active_hours.toLocaleString()} · Solver {result.summary.solver_status.replaceAll('_',' ')}</p>
  <div className="actions"><a className="button primary" href={base+result.download_url}>Download Excel schedule</a><button disabled={stale||!result.dataset_id} onClick={compare}>Compare planning protection</button></div>
  <p className="hint">Shifts are role slots, not named employees.</p>
  {comparison.length>0&&<Sheet title="Protection comparison" help="The same forecast planned for a typical, busier and very busy week."><Grid rows={comparison}/><div className="fields"><label>Review a protection scenario <select value={scenario?.label??''} onChange={e=>chooseScenario(e.target.value)}><option value="">Select a scenario</option><option>Typical</option><option>Cautious</option><option>Conservative</option></select></label></div>{scenario&&<div className="scenario"><h3>{scenario.label} scenario</h3><p>Estimated labor {currency(scenario.summary.estimated_labor_cost)}, uncovered worker-intervals {scenario.summary.uncovered_worker_slots}.</p><a className="button" href={base+scenario.download_url}>Download {scenario.label} scenario workbook</a><ScheduleView coverage={scenario.coverage}/><h3>Scenario shifts</h3><Grid rows={scenario.shifts}/><h3>Scenario fixed coverage</h3><Grid rows={scenario.fixed_coverage}/><details><summary>Scenario forecast</summary><Grid rows={scenario.forecast}/></details></div>}</Sheet>}
  <ScheduleView coverage={result.coverage}/>
  <Sheet title="Proposed shifts"><Grid rows={result.shifts}/></Sheet>
  <Sheet title="Ordinary coverage"><Grid rows={result.coverage}/></Sheet>
  <Sheet title="Fixed-window coverage"><Grid rows={result.fixed_coverage}/></Sheet>
  <Sheet title="Uncovered worker-intervals"><Grid rows={result.shortages.filter(row=>Number(row.uncovered_worker_slots)>0)}/></Sheet>
  <details className="sheet-details"><summary>Forecast and diagnostics</summary><Grid rows={result.forecast}/><Grid rows={result.scorecard}/><details><summary>Model fit by evaluation period</summary>{result.forecast_diagnostics.map(row=><p key={String(row.model)+String(row.fold)}>{Object.entries(row).map(([key,value])=>key.replaceAll('_',' ')+': '+value).join(', ')}</p>)}</details></details>
 </>)}
 {page==='Planning guide'&&<PlanningGuide/>}
 {page==='Results & Analysis'&&result&&<p className="aside-note"><button className="link" onClick={()=>setPage('Results')}>Open current single-measure plan</button></p>}
 <div hidden={page!=='Results & Analysis'}><ResultsExplorer base={base} workspace={page==='Results & Analysis'?workspace:''}
   onAsk={(workspaceId,runId)=>{setOperationalChat({workspaceId,runId});setPage('Ask the planner')}}/></div>
 <div className="chat-host" hidden={page!=='Ask the planner'}>
   {operationalChat&&<p><button className="link" onClick={()=>setOperationalChat(null)}>Switch to the basic planner</button></p>}
   {pending&&!operationalChat?<p>Confirm your replacement dataset before asking about it.</p>:
   <ChatPanel apiBase={base} datasetId={operationalChat?undefined:dataset?.id} datasetName={activeName}
     config={cfg??undefined} workspaceId={workspace} datasetRevision={revision} settings={cfg?.backtest_settings}
     runId={result&&!stale&&result.dataset_id===dataset?.id&&result.dataset_revision===revision?result.run_id:undefined}
     onOpenRun={openRun} operationalWorkspaceId={operationalChat?.workspaceId}
     operationalRunId={operationalChat?.runId} onUseOwnData={()=>setPage('Import data')}/>}
 </div>
 </article><footer role="status" className="statusline">{status}</footer></main>
}
async function start(){
 const root=createRoot(document.getElementById('root')!);
 let workspace='', error='';
 const url=new URL(location.href);
 const accessCode=new URLSearchParams(url.hash.slice(1)).get('access');
 const linkedWorkspace=url.searchParams.get('workspace');
 if(accessCode&&linkedWorkspace){
   history.replaceState(null,'',url.pathname+url.search);
   try{await api('/api/workspace-access/claim',json({workspace_id:linkedWorkspace,code:accessCode}));}
   catch(e){error=String(e);}
 }
 try{workspace=(await api<{id:string}>('/api/workspaces',{method:'POST'})).id;}
 catch(e){error=String(e);}
 root.render(<React.StrictMode><App workspace={workspace} startupError={error}/></React.StrictMode>);
}
void start();

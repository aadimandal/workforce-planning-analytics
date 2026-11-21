import React, {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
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
import {ResultsExplorer} from './analysis/explorer';
import type {CoverageRow} from './schedule-model';

type Row = Record<string, string | number | null>;
type Role = {role_id:string; hourly_cost:number; maximum_headcount:number|null};
type Config = {bucket_minutes:number; operating_hours:Record<string,string>; roles:Role[]; coverage_rules:Rule[]; shift_constraints:Record<string,number>; backtest_settings:Settings};
type Rule = {role_id:string; type:string; minimum_headcount?:number; demand_units_per_worker?:number; threshold?:number};
type Settings = ModelSelection & { metric:string; folds:number; training_days:number; evaluation_horizon_days:number; forecast_days:number; confidence_label:string};
type Dataset = {id:string; rows:number; locations:string[]; preview:Row[]};
type Result = {model:string; status:string; weighted_shortage:number; estimated_labor_cost:number; forecast:Row[]; coverage:CoverageRow[]; shifts:Row[]; scorecard:Row[]; forecast_diagnostics:Row[]};
type Scenario = Pick<Result,'status'|'weighted_shortage'|'estimated_labor_cost'|'forecast'|'coverage'|'shifts'> & {label:string;comparison_id:string;parent_job_id:string};
const base = import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8000';
class ApiError extends Error { constructor(public status:number, message:string){super(message);} }
async function api<T>(path:string, init?:RequestInit):Promise<T> { const r=await fetch(base+path,init); if(!r.ok){const body=await r.json().catch(()=>({})); throw new ApiError(r.status,typeof body.detail==='string'?body.detail:'Request failed');} return r.json(); }
const json=(data:unknown):RequestInit=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
async function importApi<T>(path:string, init:RequestInit):Promise<T>{
  try {return await api<T>(path,{...init,signal:AbortSignal.timeout(180_000)})}
  catch(error){
    if(error instanceof DOMException && error.name==='TimeoutError') throw new Error('The server took too long. Review the import and retry.');
    if(error instanceof TypeError) throw new Error('Cannot reach the server. Check the connection and retry.');
    throw error;
  }
}
function Grid({rows}:{rows:Row[]}) {if(!rows.length)return <p>No records.</p>; const columns=Object.keys(rows[0]);return <div className="table"><table><thead><tr>{columns.map(c=><th key={c}>{c.replaceAll('_',' ')}</th>)}</tr></thead><tbody>{rows.slice(0,250).map((row,i)=><tr key={i}>{columns.map(c=><td key={c}>{String(row[c]??'')}</td>)}</tr>)}</tbody></table></div>}
function App(){
 const [catalog,setCatalog]=useState<ModelInfo[]>([]);
 const [page,setPage]=useState(new URLSearchParams(location.search).has('workspace')?'Results & Analysis':'Dashboard'),[cfg,setCfg]=useState<Config|null>(null),[dataset,setDataset]=useState<Dataset|null>(null),[raw,setRaw]=useState<{id:string;columns:string[];rows:number;preview:Row[]}|null>(null),[mapping,setMapping]=useState({timestamp_column:'',time_column:'',location_column:'',quantity_column:'',default_location:'main_location'}),[result,setResult]=useState<Result|null>(null),[job,setJob]=useState(''),[status,setStatus]=useState('Ready'),[error,setError]=useState(''),[comparison,setComparison]=useState<Row[]>([]);
 const [workspace,setWorkspace]=useState(''),[revision,setRevision]=useState(0),[candidate,setCandidate]=useState<Dataset|null>(null),[pending,setPending]=useState(false),[activeName,setActiveName]=useState(''),[candidateName,setCandidateName]=useState('');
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
 useEffect(()=>{api<{id:string}>('/api/workspaces',{method:'POST'}).then(w=>setWorkspace(w.id)).catch(e=>setError(e.message))},[]);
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
 const inputSnapshot=JSON.stringify({dataset:dataset?.id,revision,config:cfg});
 async function run(){if(!cfg||!dataset||busy||pending)return;const snapshot=inputSnapshot;setBusy(true);setError('');setResult(null);setComparison([]);setScenario(null);setComparisonId('');scenarioRequest.current++;try{await api('/api/config/inspect',json({config:cfg}));const j=await api<{id:string}>('/api/jobs',json({dataset_id:dataset.id,workspace_id:workspace,revision,config:cfg,settings:cfg.backtest_settings}));setJob(j.id);await wait(j.id);setResult(await api<Result>('/api/jobs/'+j.id+'/results'));setResultSnapshot(snapshot);setPage('Results')}catch(e){setError(String(e))}finally{setBusy(false)}}
 async function compare(){setScenario(null);setComparison([]);setComparisonId('');const request=++scenarioRequest.current;try{const j=await api<{id:string}>('/api/jobs/'+job+'/comparison',{method:'POST'});await wait(j.id);if(request!==scenarioRequest.current)return;const c=await api<{summary:Row[]}>('/api/jobs/'+j.id+'/comparison');if(request===scenarioRequest.current){setComparison(c.summary);setComparisonId(j.id)}}catch(e){if(request===scenarioRequest.current)setError(String(e))}}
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
 const sections=['Dashboard','Import data','Business configuration','Demand & risk','Generate plan','Results','Results & Analysis','Planning guide'];
 return <main><header><strong>Workforce Planning</strong><span> Role-level staffing workspace</span></header><div className="toolbar">File &nbsp; Edit &nbsp; View &nbsp; Help</div><div className="layout"><nav><h3>Planning tasks</h3>{sections.map(s=><button key={s} disabled={importBusy&&s==='Business configuration'} className={page===s?'active':''} onClick={()=>setPage(s)}>{s}</button>)}</nav><article><h1>{page}</h1>{operation&&(page==='Import data'||importBusy)&&<OperationStatus title="Dataset import" value={operation}/>}{error&&!(page==='Import data'&&operation?.state==='failure'&&operation.message===error)&&<div role="alert" className="error">{error}</div>}
 {page==='Dashboard'&&<section><h2>Planning overview</h2><p>{dataset?`${activeName}: ${dataset.rows} demand intervals loaded for ${dataset.locations.join(', ')}.`:'No demand data loaded.'}{pending?' Replacement pending; planning is blocked.':''}</p><p>{result?`${resultSnapshot!==inputSnapshot?'Earlier plan (inputs changed)':'Latest plan'}: $${result.estimated_labor_cost.toFixed(2)} estimated labor cost; ${result.weighted_shortage} weighted shortage.`:'No completed plan yet.'}</p><button onClick={()=>setPage(dataset&&!pending?'Generate plan':'Import data')}>{dataset&&!pending?'Generate staffing plan':'Import data'}</button></section>}
 {page==='Import data'&&<section><fieldset className="import-controls" disabled={importBusy}><h2>Choose your data</h2><p>Active dataset: {dataset ? `${activeName} (${dataset.rows} intervals)` : 'none'}{pending ? ' — replacement pending; planning is blocked.' : ''}</p>{pending&&dataset&&<button onClick={()=>activate(dataset,activeName)}>Continue with previous dataset</button>}<label>Ready-to-use demand CSV/XLSX <input disabled={!workspace||!cfg} type="file" accept=".csv,.xlsx" onChange={e=>chooseFile(e,'canonical')}/></label><p>Required columns: location_id, bucket_start, demand_units. Times are local business time.</p><label>Or upload a raw sales/booking export <input disabled={!workspace||!cfg} type="file" accept=".csv,.xlsx" onChange={e=>chooseFile(e,'raw')}/></label><p>Raw imports count records or sum quantities at their timestamps; they do not measure simultaneous occupancy or join source tables.</p>{raw&&<><h2>Map columns</h2>{(['timestamp_column','time_column','location_column','quantity_column'] as const).map(k=><label key={k}>{k.replaceAll('_',' ')} <select value={mapping[k]} onChange={e=>setMapping({...mapping,[k]:e.target.value})}><option value="">{k==='timestamp_column'?'Choose':'None'}</option>{raw.columns.map(c=><option key={c}>{c}</option>)}</select></label>)}{datePreview&&<><label>Date format <select value={dateFormat} onChange={e=>setDateFormat(e.target.value)}>{datePreview.formats.map(x=><option key={x}>{x}</option>)}</select></label>{datePreview.ambiguous&&<><label>Date order <select value={String(dayFirst)} onChange={e=>setDayFirst(e.target.value==='true')}><option value="false">Month / day / year</option><option value="true">Day / month / year</option></select></label><label><input type="checkbox" checked={dateConfirmed} onChange={e=>setDateConfirmed(e.target.checked)}/> I confirmed the date order</label></>}<Grid rows={datePreview.preview}/></>}{previewFailed&&<button onClick={()=>setDateRetry(value=>value+1)}>Retry date preview</button>}<button disabled={checkingDates||previewFailed} onClick={map}>Build demand</button>{importIssues.length>0&&<><h2>Outside operating hours</h2><Grid rows={importIssues}/></>}<Grid rows={raw.preview}/></>}{candidate&&<><h2>Review candidate: {candidateName}</h2><p>{candidate.rows} intervals; {candidate.locations.join(', ')}</p><Grid rows={candidate.preview}/><button onClick={()=>activate(candidate,candidateName)}>Use this dataset</button></>}{dataset&&<><h2>Active demand</h2><p>{dataset.rows} intervals</p><Grid rows={dataset.preview}/></>}</fieldset></section>}
 {page==='Business configuration'&&cfg&&<section><CalendarEditor config={cfg} onChange={setCfg}/><h2>Roles and coverage</h2>{cfg.roles.map((r,i)=><div className="role" key={i}><label>Role <input value={r.role_id} onChange={e=>{try{setCfg(editRole(cfg,i,'role_id',e.target.value))}catch(error){setError(String(error))}}}/></label><label>Hourly cost <input type="number" min="0" value={r.hourly_cost} onChange={e=>{try{setCfg(editRole(cfg,i,'hourly_cost',Number(e.target.value)))}catch(error){setError(String(error))}}}/></label><label>Maximum concurrent staff <input type="number" min="0" value={r.maximum_headcount??''} onChange={e=>{try{setCfg(editRole(cfg,i,'maximum_headcount',e.target.value===''?null:Number(e.target.value)))}catch(error){setError(String(error))}}}/></label><button type="button" onClick={()=>{try{setCfg(removeRole(cfg,i))}catch(error){setError(String(error))}}}>Remove role</button></div>)}<button type="button" onClick={()=>setCfg(addRole(cfg))}>Add role</button><h3>Coverage rules</h3>{cfg.coverage_rules.map((rule,i)=><div key={i}><label>Role <select disabled={legacyConfig} value={rule.role_id} onChange={e=>{try{setCfg(editRule(cfg,i,'role_id',e.target.value))}catch(error){setError(String(error))}}}>{cfg.roles.map(role=><option key={role.role_id}>{role.role_id}</option>)}</select></label><label>Rule <select value={rule.type} onChange={e=>{try{setCfg(editRule(cfg,i,'type',e.target.value))}catch(error){setError(String(error))}}}><option value="static">Minimum staff</option><option value="ratio">Demand per worker</option><option value="threshold">Demand threshold</option></select></label>{(rule.type==='static'||rule.type==='threshold')&&<label>Minimum staff <input type="number" min="0" value={rule.minimum_headcount??0} onChange={e=>{try{setCfg(editRule(cfg,i,'minimum_headcount',Number(e.target.value)))}catch(error){setError(String(error))}}}/></label>}{rule.type==='ratio'&&<label>Demand units per worker <input type="number" min="0" value={rule.demand_units_per_worker??0} onChange={e=>{try{setCfg(editRule(cfg,i,'demand_units_per_worker',Number(e.target.value)))}catch(error){setError(String(error))}}}/></label>}{rule.type==='threshold'&&<label>Threshold <input type="number" min="0" value={rule.threshold??0} onChange={e=>{try{setCfg(editRule(cfg,i,'threshold',Number(e.target.value)))}catch(error){setError(String(error))}}}/></label>}{!legacyConfig&&<button type="button" onClick={()=>{try{setCfg(removeRule(cfg,i))}catch(error){setError(String(error))}}}>Remove rule</button>}</div>)}{!legacyConfig&&<button type="button" onClick={()=>{try{setCfg(addRule(cfg))}catch(error){setError(String(error))}}}>Add coverage rule</button>}<FixedCoverageEditor config={cfg} onChange={setCfg}/><LocationOverridesEditor config={cfg} locations={dataset?.locations??[]} onChange={setCfg}/><h2>Shift limits</h2>{['minimum_hours','maximum_hours','start_increment_minutes','pre_shift_buffer_minutes','post_shift_buffer_minutes'].map(k=><label key={k}>{k.replaceAll('_',' ')} <input type="number" value={shiftValue(cfg.shift_constraints,k,cfg.bucket_minutes)} onChange={e=>setCfg({...cfg,shift_constraints:{...cfg.shift_constraints,[k]:Number(e.target.value)}})}/></label>)}<p>Break and overtime constraints are not supported by the current optimizer.</p></section>}
 {page==='Business configuration'&&cfg&&<section><h2>Import or export setup</h2><label>Choose configuration JSON <input type="file" accept=".json" onChange={e=>{const file=e.target.files?.[0];if(file)file.text().then(inspectConfig)}}/></label>{configCandidate&&<><p>Validated configuration: {configCandidate.config.roles.length} roles. Applying it clears the previous result; data may require revalidation.</p><button onClick={()=>{setCfg(configCandidate.config);setLegacyConfig(configCandidate.legacy);setLegacySource(configCandidate.source);setConfigCandidate(null);setResult(null)}}>Apply configuration</button></>}<button onClick={exportConfig}>Export current configuration</button>{legacyConfig&&<p>Legacy role definitions take precedence. Role and rule edits update those definitions while retaining other fields.</p>}</section>}
 {page==='Demand & risk'&&cfg&&<section><h2>Planning protection</h2><label>Demand risk <select value={cfg.backtest_settings.confidence_label} onChange={e=>setCfg({...cfg,backtest_settings:{...cfg.backtest_settings,confidence_label:e.target.value}})}><option>Typical</option><option>Cautious</option><option>Conservative</option></select></label><p>Typical uses P50, Cautious P80, and Conservative P90. Non-quantile models use historical forecast errors.</p><label>Future days <input type="number" min="1" max="56" value={cfg.backtest_settings.forecast_days} onChange={e=>setCfg({...cfg,backtest_settings:{...cfg.backtest_settings,forecast_days:Number(e.target.value)}})}/></label><details><summary>Advanced forecasting settings</summary><p>Select one or more methods. The application evaluates each selected method on the same historical periods and chooses the lowest error. To use a single method, select only that method.</p><ForecastOptions catalog={catalog} settings={cfg.backtest_settings} onChange={settings=>setCfg({...cfg,backtest_settings:settings})}/><label>Evaluation metric <select value={cfg.backtest_settings.metric} onChange={e=>setCfg({...cfg,backtest_settings:{...cfg.backtest_settings,metric:e.target.value}})}><option value="wape">WAPE</option><option value="mae">MAE</option></select></label>{(['folds','training_days','evaluation_horizon_days'] as const).map(key=><label key={key}>{key.replaceAll('_',' ')} <input type="number" min="1" step="1" value={cfg.backtest_settings[key]} onChange={e=>setCfg({...cfg,backtest_settings:{...cfg.backtest_settings,[key]:Number(e.target.value)}})}/></label>)}</details></section>}
 {page==='Generate plan'&&<section><h2>Generate staffing plan</h2><p>{pending?'Replacement pending. Confirm a dataset before planning.':dataset?`${activeName}: ${dataset.rows} demand intervals ready.`:'Import demand data first.'}</p><button disabled={!dataset||busy||pending} onClick={run}>Generate plan</button><p role="status">{status}</p></section>}
 {page==='Results'&&<section>{!result?<p>Generate a plan to see results.</p>:<>{resultSnapshot!==inputSnapshot&&<p role="alert" className="error">These results use earlier data or settings. Generate a new plan to reflect the current inputs.</p>}<h2>Plan summary</h2><p>{result.status} · Estimated labor cost: ${result.estimated_labor_cost.toFixed(2)} · Weighted shortage: {result.weighted_shortage}</p><p>Forecast model: {result.model}. Shifts represent role capacity, not named employees.</p><a className="button" href={base+'/api/jobs/'+job+'/workbook'}>Download Excel schedule</a> <button onClick={compare}>Compare planning protection</button>{comparison.length>0&&<><Grid rows={comparison}/><label>Review a protection scenario <select value={scenario?.label??''} onChange={e=>chooseScenario(e.target.value)}><option value="">Select a scenario</option><option>Typical</option><option>Cautious</option><option>Conservative</option></select></label>{scenario&&<section><h2>{scenario.label} scenario</h2><p>{scenario.status} · Estimated labor cost: ${scenario.estimated_labor_cost.toFixed(2)} · Weighted shortage: {scenario.weighted_shortage}</p><a className="button" href={base+'/api/jobs/'+comparisonId+'/scenarios/'+encodeURIComponent(scenario.label)+'/workbook'}>Download {scenario.label} scenario workbook</a><ScheduleView coverage={scenario.coverage}/><h3>Scenario shifts</h3><Grid rows={scenario.shifts}/><details><summary>Scenario forecast</summary><Grid rows={scenario.forecast}/></details></section>}</>}<ScheduleView coverage={result.coverage}/><h2>Proposed shifts</h2><Grid rows={result.shifts}/><h2>Coverage and shortages</h2><Grid rows={result.coverage}/><details><summary>Forecast and diagnostics</summary><Grid rows={result.forecast}/><Grid rows={result.scorecard}/><details><summary>Model fit by evaluation period</summary>{result.forecast_diagnostics.map(row=><p key={String(row.model)+String(row.fold)}>{Object.entries(row).map(([key,value])=>key.replaceAll('_',' ')+': '+value).join(' ? ')}</p>)}</details></details></>}</section>}
 {page==='Import data'&&raw&&<section><fieldset className="import-controls" disabled={importBusy}><h2>Reusable mapping</h2><label>Mapping name <input value={mappingName} onChange={e=>setMappingName(e.target.value)}/></label><button onClick={()=>saveMapping()}>Save and export mapping</button> <button onClick={async()=>{try{const id=savedMapping?.id??localStorage.getItem('workforce-mapping-id');if(!id)throw new Error('No saved mapping found.');const saved=await api<{id:string;revision:number;profile:unknown}>('/api/mappings/'+id);if(loadMapping(JSON.stringify(saved.profile)))(setSavedMapping({id:saved.id,revision:saved.revision}),setMappingConflict(false))}catch(e){setError(String(e))}}}>Reload saved mapping</button>{mappingConflict&&<div role="alert" className="error"><p>The saved mapping changed or is no longer available. Reload it to use the server version, or save your current edits as a new mapping.</p><button onClick={()=>saveMapping(true)}>Save current edits as new</button></div>}<label>Import mapping JSON <input type="file" accept=".json" onChange={e=>{const file=e.target.files?.[0];if(file)file.text().then(text=>{if(loadMapping(text)){setSavedMapping(null);setMappingConflict(false)}})}}/></label><p>Mappings match column names exactly. Review all fields before preparing demand. Saved mappings remain available while the server runs; export JSON for reuse after restart.</p></fieldset></section>}
 {page==='Import data'&&importCounts&&<section aria-label="Import validation"><h2>Validation results</h2><p>{importCounts}</p>{raw&&reportRevision!==null&&<><p>Exclusions are warnings; out-of-hours blocks prevent preparation. Record numbers count parsed records after the header.</p><label>Search <input value={reportSearch} onChange={e=>{setReportSearch(e.target.value);setReportPage(1)}}/></label><label>Reason <select value={reportReason} onChange={e=>{setReportReason(e.target.value);setReportPage(1)}}><option value="">All reasons</option><option>Invalid date or time</option><option>Missing location</option><option>Quantity must be a nonnegative number</option></select></label><Grid rows={rejections}/><p>{reportTotal} matching issue rows · page {reportPage}</p><button disabled={reportPage<=1} onClick={()=>setReportPage(reportPage-1)}>Previous</button> <button disabled={reportPage*50>=reportTotal} onClick={()=>setReportPage(reportPage+1)}>Next</button> <a className="button" href={base+'/api/raw-datasets/'+raw.id+'/rejections.csv?'+new URLSearchParams({workspace_id:workspace,candidate_revision:String(reportRevision)})}>Download all rejections</a></>}</section>}
 {page==='Planning guide'&&<PlanningGuide/>}
 {page==='Results & Analysis'&&result&&<p><button onClick={()=>setPage('Results')}>Open current single-measure plan</button></p>}
 <div hidden={page!=='Results & Analysis'}><ResultsExplorer base={base} workspace={page==='Results & Analysis'?workspace:''}/></div>
 </article></div><footer role="status">{status}</footer></main>
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);

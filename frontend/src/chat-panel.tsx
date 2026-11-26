import React, {useEffect, useRef, useState} from 'react';
import type {AdaptiveAction} from './adaptive-panel';
import type {ProviderChoice} from './assistant-model-settings';
import {AvailabilityReview} from './availability-review';
import {GuidedStudio,type GuidedStart} from './guided-studio';
import {aiLabel, clockNow, emphasis, formatValue, hourLabel, modelOrigin, modelWarning, niceMax, paragraphs, timelineRange, type AiInfo,
  type BarsBlock, type Block, type ChatAction, type ChatReply, type DataInfo, type Message, type ModelStatus, type TableBlock, type TimelineBlock} from './chat-model';

import {api,base,json,threadPath} from './studio-api';
import {Icon,Mark} from './studio-icons';
import {BusinessReview,FileReview,type Columns,type Profile,type Proposal} from './intake-review';
import {uploadFile} from './upload-file';

type Context = {workspace_id:string;dataset_id?:string;revision?:number;config?:unknown;settings?:unknown;run_id?:string;dataset_name?:string;planning_input_id?:string;adaptive_run_id?:string;workforce_schedule_id?:string;operational_workspace_id?:string;operational_run_id?:string};
type Props = {context:Context;selected:string|null;provider?:ProviderChoice;paused:boolean;onReply:(id:string)=>void;onOpenRun:(id:string)=>void;onUseOwnData:()=>void;
  onAdaptiveReview:(action:AdaptiveAction)=>void;onMapFile:(file:File,sheet:string|null,columns:Columns)=>void;onBusinessSettings:()=>void;onWorkforceReview:(id?:string)=>void};
type Retry = {requestId:string;conversationId:string|null;context:Context;text:string;provider?:ProviderChoice};
type Entry = Message & {profile?:Profile;proposal?:Proposal;action?:ChatAction;workingSteps?:ChatReply['workflow'];
  requirementLedger?:ChatReply['requirement_ledger'];integrity?:ChatReply['material_integrity'];guided?:GuidedStart;retry?:Retry};
const COLORS = ['#ab5137', '#568272', '#6d7296', '#ba8e48'];
const NEUTRAL = '#B7C1CE';
const seriesColor = (name:string, j:number) => /average|usual|recent|last/i.test(name) ? NEUTRAL : COLORS[j % COLORS.length];

function Bars({block}:{block:BarsBlock}){
  const width = 640, height = 210, left = 46, bottom = 46, top = 12;
  const max = niceMax(Math.max(...block.series.flatMap(s => s.values), 0));
  const slot = (width - left - 8) / Math.max(block.labels.length, 1);
  const barW = Math.min(26, (slot * 0.72) / block.series.length);
  const y = (v:number) => top + (height - top - bottom) * (1 - v / max);
  const ticks = [0, 0.5, 1].map(t => t * max);
  const thin = block.labels.length > 14;
  const dated = block.labels.every(l => /^[A-Z][a-z]{2} /.test(l));
  const first = (l:string) => dated ? l.split(' ')[0] : l.replace(':00', '').replace(' AM', 'a').replace(' PM', 'p');
  const rest = (l:string) => dated ? l.split(' ').slice(1).join(' ') : '';
  return <figure className="chat-figure"><figcaption>{block.title}</figcaption>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={block.title}>
      {ticks.map(t => <g key={t}><line x1={left} x2={width - 8} y1={y(t)} y2={y(t)} className="chat-grid"/><text x={left - 6} y={y(t) + 4} textAnchor="end" className="chat-axis">{formatValue(t, block.unit)}</text></g>)}
      {block.labels.map((label, i) => <g key={label + i}>
        {block.series.map((s, j) => { const v = s.values[i] ?? 0, x = left + i * slot + (slot - barW * block.series.length) / 2 + j * barW;
          return <rect key={s.name} x={x} y={y(v)} width={barW - 2} height={Math.max(0, y(0) - y(v))} fill={seriesColor(s.name, j)} rx={1.5}><title>{`${label} · ${s.name}: ${formatValue(v, block.unit)}`}</title></rect>; })}
        {(!thin || i % 2 === 0) && <text x={left + i * slot + slot / 2} y={height - bottom + 16} textAnchor="middle" className="chat-axis">{first(label)}</text>}
        {(!thin || i % 2 === 0) && <text x={left + i * slot + slot / 2} y={height - bottom + 30} textAnchor="middle" className="chat-axis chat-sub">{rest(label)}</text>}
      </g>)}
    </svg>
    {block.series.length > 1 && <div className="chat-legend">{block.series.map((s, j) => <span key={s.name}><i style={{background: seriesColor(s.name, j)}}/>{s.name}</span>)}</div>}
  </figure>;
}

function Timeline({block}:{block:TimelineBlock}){
  const [lo, hi] = timelineRange(block.items);
  const width = 640, row = 22, left = 150, top = 22, height = top + block.items.length * row + 6;
  const x = (iso:string) => { const d = new Date(iso); const h = d.getHours() + d.getMinutes() / 60; return left + (width - left - 10) * ((h || (d.getHours() === 0 ? 24 : 0)) - lo) / (hi - lo); };
  const groups = [...new Set(block.items.map(i => i.group))];
  const hours = Array.from({length: hi - lo + 1}, (_, k) => lo + k);
  return <figure className="chat-figure"><figcaption>{block.title}</figcaption>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Shift timeline">
      {hours.map(h => <g key={h}><line x1={x(new Date(2000, 0, 1, h).toISOString())} x2={x(new Date(2000, 0, 1, h).toISOString())} y1={top - 4} y2={height} className="chat-grid"/>
        <text x={x(new Date(2000, 0, 1, h).toISOString())} y={top - 8} textAnchor="middle" className="chat-axis">{hourLabel(h)}</text></g>)}
      {block.items.map((item, i) => <g key={i}>
        <text x={left - 8} y={top + i * row + 15} textAnchor="end" className="chat-axis chat-label">{item.label}</text>
        <rect x={x(item.start)} y={top + i * row + 3} width={Math.max(4, x(item.end) - x(item.start))} height={row - 7} rx={3} fill={COLORS[groups.indexOf(item.group) % COLORS.length]} className="strip">
          <title>{`${item.label}: ${new Date(item.start).toLocaleTimeString('en-US', {hour:'numeric', minute:'2-digit'})} – ${new Date(item.end).toLocaleTimeString('en-US', {hour:'numeric', minute:'2-digit'})}`}</title></rect>
        <rect x={x(item.start)} y={top + i * row + 3} width={6} height={row - 7} rx={2} className="strip-cap"/>
      </g>)}
    </svg></figure>;
}

function Table({block}:{block:TableBlock}){
  return <div className="chat-table"><div className="chat-table-title">{block.title}</div><div className="table"><table>
    <thead><tr>{block.columns.map(c => <th key={c}>{c}</th>)}</tr></thead>
    <tbody>{block.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{String(c)}</td>)}</tr>)}</tbody></table></div></div>;
}

function Rich({text}:{text:string}){
  return <>{emphasis(text).map((part, i) => part.bold ? <strong key={i}>{part.text}</strong> : <React.Fragment key={i}>{part.text}</React.Fragment>)}</>;
}

function BlockView({block}:{block:Block}){
  if (block.type === 'bars') return <Bars block={block}/>;
  if (block.type === 'table') return <Table block={block}/>;
  if (block.type === 'timeline') return <Timeline block={block}/>;
  return <p className="chat-note">{block.text}</p>;
}

function samePolicy(a:unknown,b:unknown){
  const normalize=(_key:string,v:unknown)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.entries(v).sort(([x],[y])=>x.localeCompare(y))):v;
  return JSON.stringify(a,normalize)===JSON.stringify(b,normalize);
}
function ReplyText({text}:{text:string}){
  return <>{text.split(/(```[\s\S]*?```)/g).map((section,i)=>{
    if(section.startsWith('```'))return <pre key={i}><code>{section.slice(3,-3).replace(/^\w*\n/,'')}</code></pre>;
    return <React.Fragment key={i}>{section.split(/(^#{1,6} .+$)/gm).map((part,j)=>
      /^#{1,6} /.test(part)?<h3 key={j}>{part.replace(/^#+ /,'')}</h3>:<React.Fragment key={j}>{paragraphs(part).map((p,k)=><React.Fragment key={k}>{p.lead&&<p><Rich text={p.lead}/></p>}{p.items.length>0&&<ul>{p.items.map((item,n)=><li key={n}><Rich text={item}/></li>)}</ul>}</React.Fragment>)}</React.Fragment>)}</React.Fragment>
  })}</>;
}
function assistant(reply:ChatReply,id:number):Entry{
  return {id,from:'planner',text:reply.reply,blocks:reply.blocks,suggestions:reply.suggestions,run_id:reply.run_id,source_evidence:reply.source_evidence,
    facts:reply.facts,scope:reply.scope,assumptions:reply.assumptions,download:reply.download_url?base+reply.download_url:null,time:'',engine:reply.engine,ai:reply.ai,
    model_status:reply.model_status,workingSteps:reply.workflow,action:reply.action,requirementLedger:reply.requirement_ledger,
    integrity:reply.material_integrity,guided:reply.guided_start};
}
function RequirementReview({review}:{review:NonNullable<ChatReply['material_integrity']>}){
  function value(term:typeof review.requirements[number]){
    if(term.units==='USD cents'&&typeof term.value==='number')return new Intl.NumberFormat(undefined,{style:'currency',currency:'USD'}).format(term.value/100);
    if(Array.isArray(term.value))return term.value.length?Array.from(new Set(term.value)).join(' to '):'All locations';
    return term.value==null?'':String(term.value);
  }
  return <details open={!review.ready}><summary>{review.ready?'Verified requirements':'Requirements to review'}</summary>
    <dl className="mapping-list">{review.requirements.map(term=><React.Fragment key={term.field}>
      <dt>{term.field.replaceAll('_',' ')}</dt>
      <dd>{[value(term),term.validation_status.replaceAll('_',' ')].filter(Boolean).join(' · ')}
        {term.validation_status!=='supported'&&<blockquote>{Array.from(term.source_statement).slice(...term.source_span).join('')}</blockquote>}
      </dd>
    </React.Fragment>)}</dl>
  </details>;
}
function supersededReview(action:ChatAction, ledger:ChatReply['requirement_ledger']){
  return action.mode==='budget'&&!!action.formulation_ref&&!!ledger&&
    action.formulation_ref.formulation_id!==ledger.active_formulation_id;
}
function Illustration({kind}:{kind:'demand'|'staffing'|'scenario'}){
  return <svg viewBox="0 0 104 58" className={'workflow-art '+kind} fill="none" aria-hidden="true">
    {kind==='demand'&&Array.from({length:11},(_,i)=><path key={i} d={'M8 '+(51-i*1.7)+' C19 '+(51-i*1.7)+' 24 '+(40-i*2.2)+' 34 '+(43-i*2.2)+' S51 '+(54-i*2.4)+' 60 '+(39-i*2.4)+' S72 '+(34-i*2.9)+' 82 '+(27-i*2.2)+' L96 '+(18-i*1.5)} stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"/>)}
    {kind==='staffing'&&<g transform="translate(9,8) skewY(-9)">{[0,1,2,3].map(y=><g key={y} transform={'translate(0,'+(y*11)+')'}>{[0,1,2].map(x=><rect key={x} x={x*26+(y%2)*7} y="0" width={23} height="7" rx="2.2" fill="currentColor" opacity={.40+((x+y)%3)*.27}/>)}</g>)}</g>}
    {kind==='scenario'&&Array.from({length:7},(_,i)=><g key={i} stroke="currentColor" strokeWidth="1.65" strokeLinecap="round"><path d={'M8 '+(30+i*2)+' H31 Q43 '+(30+i*2)+' 53 '+(23+i*1.5)+' L70 '+(10+i*1.5)+' Q76 '+(6+i*1.5)+' 94 '+(6+i*1.5)}/><path d={'M36 '+(30+i*2)+' Q47 '+(30+i*2)+' 61 '+(39+i*1.5)+' Q75 '+(50+i*1.3)+' 94 '+(48+i*1.3)} opacity=".58"/></g>)}
  </svg>;
}
const workflows=[
  {kind:'demand',title:'Forecast demand',detail:'Find your busiest periods.',prompt:'When is the busiest time next week?'},
  {kind:'staffing',title:'Build a staffing plan',detail:'Match shifts to demand.',prompt:"Show me next week’s staffing plan."},
  {kind:'scenario',title:'Explore a scenario',detail:'Test a change in demand.',prompt:'What if bookings go up 20%?'}
] as const;
export function ChatPanel({context,selected,provider,paused,onReply,onOpenRun,onAdaptiveReview,onMapFile,onUseOwnData,onBusinessSettings,onWorkforceReview}:Props){
  const workspace=context.workspace_id;
  const [messages,setMessages]=useState<Entry[]>([]),[input,setInput]=useState(''),[busy,setBusy]=useState('');
  const [guided,setGuided]=useState<GuidedStart|null>(null);
  const [file,setFile]=useState<File|null>(null),[fileError,setFileError]=useState(''),[drag,setDrag]=useState(false);
  const [mode,setMode]=useState<'plan'|'setup'>('plan'),[tools,setTools]=useState(false),[copied,setCopied]=useState<number|null>(null);
  const [intro,setIntro]=useState<{data:DataInfo;ai:AiInfo;model_status?:ModelStatus}|null>(null),[sourceError,setSourceError]=useState('');
  const [loading,setLoading]=useState(!!selected),[loadError,setLoadError]=useState(''),[reload,setReload]=useState(0);
  const counter=useRef(0),cid=useRef<string|null>(selected),active=useRef(true),lock=useRef(false),pending=useRef<AbortController|null>(null);
  const stored=useRef<Context|null>(null),log=useRef<HTMLDivElement>(null),textarea=useRef<HTMLTextAreaElement>(null),picker=useRef<HTMLInputElement>(null);
  const [stale,setStale]=useState(false);
  const source=JSON.stringify({...context,provider});
  const restoringSettings=Boolean(context.dataset_id&&!context.config);
  useEffect(()=>{active.current=true;return ()=>{active.current=false;pending.current?.abort()}},[]);
  useEffect(()=>{
    if(restoringSettings||paused)return;
    const abort=new AbortController();setSourceError('');setIntro(null);
    api<{data:DataInfo;ai:AiInfo;model_status?:ModelStatus}>('/api/chat/intro',{...json(JSON.parse(source)),signal:abort.signal}).then(setIntro)
      .catch(e=>{if(!abort.signal.aborted)setSourceError(e.message)});
    return ()=>abort.abort();
  },[source,restoringSettings,paused]);
  useEffect(()=>{
    if(!selected)return;
    const abort=new AbortController();setLoading(true);setLoadError('');
    api<{context:Context;messages:{role:string;text:string;reply?:ChatReply}[]}>(threadPath(workspace,selected),{signal:abort.signal})
      .then(detail=>{
        stored.current=detail.context;cid.current=selected;
        setMessages(detail.messages.map(m=>m.reply?assistant(m.reply,counter.current++):{id:counter.current++,from:m.role==='user'?'manager':'planner',text:m.text,time:''}));
      }).catch(e=>{if(!abort.signal.aborted)setLoadError(e.message)})
      .finally(()=>{if(!abort.signal.aborted)setLoading(false)});
    return ()=>abort.abort();
  },[selected,workspace,reload]);
  useEffect(()=>{
    const box=log.current;
    if(!box)return;
    const list=box.querySelectorAll<HTMLElement>('.chat-msg.manager');
    if(list.length)box.scrollTop=list[list.length-1].offsetTop-12;
  },[messages.length,busy]);
  useEffect(()=>{const t=textarea.current;if(t){t.style.height='auto';t.style.height=Math.min(t.scrollHeight,145)+'px'}},[input]);
  function addFile(value:File|null){
    if(!value)return;
    if(value.size>25*1024*1024){setFileError('Choose a spreadsheet smaller than 25 MB.');return}
    if(!/\.(xlsx|csv)$/i.test(value.name)){setFileError('Choose a CSV or XLSX spreadsheet.');return}
    setFileError('');setFile(value);setMode('plan');setTools(false);textarea.current?.focus();
  }
  function add(entry:Omit<Entry,'id'|'time'>){if(active.current)setMessages(v=>[...v,{...entry,id:counter.current++,time:clockNow()}])}
  async function send(value:string,retry?:Retry){
    const text=value.trim(),attached=retry?null:file;
    const businessPlusPlan=/^(?:I|we) (?:run|own|operate|manage)\b[\s\S]*(?:[,;.!]|\band\b)\s*(?:please\s+)?(?:plan|schedule|staff|forecast|calculate)\b/i.test(text);
    const setup=!retry&&!businessPlusPlan&&(mode==='setup'||/^(?:I (?:run|own|operate) |(?:actually,? )?(?:our |my )?[^?!.]{1,30} (?:earn|earns) \$|change the minimum number of |never schedule an employee )/i.test(text));
    const newChoice=JSON.stringify(retry?.provider)!==JSON.stringify(provider);
    const attempt:Retry=retry?{...retry,provider,requestId:newChoice?crypto.randomUUID():retry.requestId}:
      {requestId:crypto.randomUUID(),conversationId:cid.current,context:stored.current??context,text,provider};
    if(lock.current||loading||loadError||(!text&&!attached))return;
    if(!attached&&!setup&&blocked)return;
    lock.current=true;setTools(false);setFileError('');
    const ctrl=new AbortController();pending.current=ctrl;
    setBusy(attached?'Uploading spreadsheet':setup?'Reviewing business requirements':'Waiting for the planner');
    if(retry)setMessages(v=>v.filter(item=>item.retry?.requestId!==retry.requestId));
    else add({from:'manager',text:attached?[text,attached.name].filter(Boolean).join('\n'):text});setInput('');
    try{
      if(attached){
        const profile=await uploadFile<Profile>(base+'/api/workspaces/'+workspace+'/files',attached,
          t=>{if(active.current)setBusy(t.total?'Uploading spreadsheet · '+Math.floor(100*t.loaded/t.total)+'%':'Uploading spreadsheet')},
          ()=>{if(active.current)setBusy('Validating your spreadsheet')});
        if(!active.current)return;
        add({from:'planner',text:text?'Review the spreadsheet below. Prepare and activate its demand data to continue with your request.':'Your spreadsheet is ready to review. Check the columns before preparing demand.',profile});
        setFile(null);setInput(text);
      }else if(setup){
        setMode('setup');
        const proposal=await api<Proposal>('/api/workspaces/'+workspace+'/business/proposals',{...json({message:text}),signal:ctrl.signal});
        add({from:'planner',text:'Review the proposed business record before confirming it.',proposal});
      }else{
        const payload=attempt.context;
        const reply=await api<ChatReply>('/api/chat',{...json({...payload,provider:attempt.provider,message:text,conversation_id:attempt.conversationId,request_id:attempt.requestId}),signal:ctrl.signal});
        if(!active.current||ctrl.signal.aborted)return;
        cid.current=reply.conversation_id;stored.current=payload;setMessages(v=>[...v,assistant(reply,counter.current++)]);onReply(reply.conversation_id);
      }
    }catch(e){
      if(!active.current)return;
      if(ctrl.signal.aborted){add({from:'planner',text:'Stopped waiting for the reply. The server may finish this request. Retry to retrieve its result.',error:true,retry:attempt});return}
      const message=e instanceof TypeError?'The planning server could not be reached.':(e as Error).message;
      if(/source has changed|stale|revision changed/i.test(message))setStale(true);
      add({from:'planner',text:message,error:true,retry:attached||setup?undefined:attempt});if(attached)setInput(text);
    }finally{if(active.current){lock.current=false;setBusy('');pending.current=null;textarea.current?.focus()}}
  }
  const started=messages.length>0||loading||!!loadError;
  const last=messages.at(-1);
  const latestLedger=messages.filter(message=>message.requirementLedger).at(-1)?.requirementLedger;
  const localSource=stored.current??context;
  const changed=!!stored.current && !stored.current.adaptive_run_id && !stored.current.workforce_schedule_id && ((stored.current.dataset_id??null)!==(context.dataset_id??null)||(stored.current.revision??null)!==(context.revision??null)
    ||(stored.current.planning_input_id??null)!==(context.planning_input_id??null)||(!!context.dataset_id&&!samePolicy(stored.current.config,context.config)));
  const blocked=((restoringSettings||paused)&&!localSource.adaptive_run_id&&!localSource.workforce_schedule_id)||stale||changed;
  const capLabel=localSource.workforce_schedule_id?'Saved employee roster':localSource.adaptive_run_id?'Saved planning proposal':localSource.operational_run_id?'Operational planning run':localSource.planning_input_id?'Approved planning input':localSource.dataset_id?'Workspace data':'Synthetic sample';
  const isSetup=mode==='setup';
  const showGuided=guided&&((guided.kind==='absence'&&guided.source_id===localSource.workforce_schedule_id)||
    (guided.kind!=='absence'&&guided.source_id===localSource.planning_input_id));
  return <section className={'conversation'+(started?' in-progress':'')} aria-label="Ask the planner">
    {!started&&<div className="welcome"><div className="welcome-inner">
      <div className="welcome-symbol"><Mark large/></div>
      <h1>{context.workforce_schedule_id?'Review an employee roster':<>What are we <em>planning</em> today?</>}</h1>
      <p>{context.workforce_schedule_id?'Ask about the saved roster’s wages, paid hours, coverage, or commitments.':'Explore demand, build staffing plans, and compare scenarios for your business.'}</p>
      <div className="workflow-label">Start with a workflow</div>
      <div className="workflow-grid">{workflows.map((w,i)=><button type="button" key={w.kind} className={'workflow '+w.kind} disabled={!!busy||blocked} onClick={()=>void send(context.workforce_schedule_id?['Show the roster summary','Show the protected assignments','Download the roster'][i]:context.operational_run_id?['Show the cost and modeled waiting time','Show the cheapest feasible alternative','What if I reduce checkout staffing to one?'][i]:w.prompt)}>
        <span className="art-row"><Illustration kind={w.kind}/><Icon name="arrow" size={14}/></span>
        <strong>{context.workforce_schedule_id?['Review roster totals','Check commitments','Download schedule'][i]:context.operational_run_id?['Review service costs','Compare alternatives','Explore a scenario'][i]:w.title}</strong><small>{context.workforce_schedule_id?['See exact wages and paid hours.','View the protection count.','Open the saved workbook.'][i]:context.operational_run_id?['See modeled wait and wages.','Review evaluated plans.','Test a checkout limit.'][i]:w.detail}</small>
      </button>)}</div>
      {!context.operational_run_id&&!context.workforce_schedule_id&&<div className="extra-starters"><button onClick={()=>{setMode('setup');textarea.current?.focus()}}>Set up my business</button><span>·</span><button onClick={()=>picker.current?.click()}>Analyze a spreadsheet</button><span>·</span><button onClick={()=>void send('How much will next week cost?')} disabled={blocked}>Review labor costs</button></div>}
    </div></div>}
    {started&&<div className="message-log" ref={log} role="log" aria-label="Conversation" aria-live="polite">
      {loading&&<p role="status">Opening conversation…</p>}{loadError&&<p role="alert">{loadError} <button onClick={()=>setReload(n=>n+1)}>Retry loading</button></p>}
      {messages.map(m=><div key={m.id} className={'chat-msg '+m.from+(m.error?' failed':'')}>
        {m.from==='planner'&&<div className="author"><Mark/>Workforce AI{m.engine&&<small>{modelOrigin(m.ai??null)}</small>}</div>}
        <div className="message-body">{m.from==='manager'?<p>{m.text}</p>:<ReplyText text={m.text}/>}
          {m.model_status&&<p className="assistant-warning" role="status">{modelWarning(m.model_status)}</p>}
          {m.blocks?.map((b,i)=><BlockView key={i} block={b}/>)}
          {m.profile&&<FileReview workspace={workspace} profile={m.profile} setProfile={profile=>setMessages(items=>items.map(item=>item.id===m.id?{...item,profile}:item))} onMap={onMapFile}/>}
          {m.proposal&&<><BusinessReview workspace={workspace} proposal={m.proposal} onConfirmed={()=>{}}/><button className="text-btn" onClick={onBusinessSettings}>Review team and rules <Icon name="arrow" size={14}/></button></>}
          {m.source_evidence?.fingerprint&&<details><summary>Source evidence</summary><p>{m.source_evidence.kind} · <code>{m.source_evidence.fingerprint}</code></p></details>}
          {m.run_id&&<details><summary>Planning run {m.run_id}</summary>
            {m.scope?.start!=null&&<p>{String(m.scope.start)} through {String(m.scope.end)} · {String(m.scope.location||'All locations')} · {String(m.scope.role||'All roles')}</p>}
            {!!Object.keys(m.assumptions??{}).length&&<dl className="mapping-list">{Object.entries(m.assumptions!).map(([k,v])=><React.Fragment key={k}><dt>{k.replaceAll('_',' ')}</dt><dd>{typeof v==='object'?JSON.stringify(v):String(v)}</dd></React.Fragment>)}</dl>}
            {!!m.facts?.length&&<Table block={{type:'table',title:'Verified plan metrics',columns:['Metric','Value','Unit','Run'],rows:m.facts.map(f=>[f.metric.replaceAll('_',' '),f.value,f.unit,f.run_id])}}/>}</details>}
          {!!m.workingSteps?.length&&<details><summary>Workflow steps</summary><ul>{m.workingSteps.map((s,i)=><li key={i}>{s.label} · {s.status}</li>)}</ul></details>}
          {m.integrity&&<RequirementReview review={m.integrity}/>}
          {m.guided&&<button type="button" onClick={()=>setGuided(m.guided!)}>Continue with guided review</button>}
          {m.action?.mode==='availability'&&<AvailabilityReview workspace={workspace} action={m.action} onRoster={onWorkforceReview}/>}
          {m.action&&m.action.mode!=='availability'&&(supersededReview(m.action,latestLedger)?<p>Earlier wage review</p>:<button type="button" onClick={()=>{
            if(m.action?.mode==='workforce')onWorkforceReview(m.action.schedule_id);
            else if(m.action&&m.action.mode!=='availability')onAdaptiveReview(m.action);
          }}>
            {m.action.mode==='workforce'?'Review employee roster':m.action.mode==='budget'?'Review hard budget':'Review replan'}</button>)}
          {(m.run_id||m.download)&&<div className="artifact-actions">{m.run_id&&!localSource.operational_run_id&&<button onClick={()=>onOpenRun(m.run_id!)}><Icon name="plans" size={15}/>Open planning result</button>}
            {m.download&&<a className="button" href={m.download}><Icon name="file" size={15}/>Download this schedule (Excel)</a>}</div>}
        </div>
        {m.from==='planner'&&!m.error&&<button className="copy-btn" aria-label={copied===m.id?'Copied response':'Copy response'} onClick={async()=>{try{await navigator.clipboard.writeText(m.text);setCopied(m.id)}catch{setFileError('Clipboard access is unavailable. Select and copy the response text.')}}}><Icon name={copied===m.id?'check':'copy'} size={14}/>{copied===m.id?'Copied':'Copy'}</button>}
        {m.error&&m.retry&&m===last&&!blocked&&<button onClick={()=>void send(m.retry!.text,m.retry)} disabled={!!busy}>Retry request</button>}
      </div>)}
      {busy&&<p className="live-status" role="status"><span/>{busy}…</p>}
      {!busy&&!blocked&&!!last?.suggestions?.length&&<div className="follow-ups">{last.suggestions.slice(0,3).map(s=><button key={s} onClick={()=>void send(s)}>{s}<Icon name="arrow" size={13}/></button>)}</div>}
    </div>}
    <aside className="guided-entry" aria-label="Guided workflows">
      {localSource.workforce_schedule_id&&<button type="button" onClick={()=>setGuided({kind:'absence',source_id:localSource.workforce_schedule_id!})}>Open disruption studio</button>}
      {localSource.planning_input_id&&!localSource.workforce_schedule_id&&<>
        <button type="button" onClick={()=>setGuided({kind:'wage',source_id:localSource.planning_input_id!})}>Open guided budget</button>
        <button type="button" onClick={()=>setGuided({kind:'forecast',source_id:localSource.planning_input_id!})}>Open guided forecast</button>
      </>}
      {showGuided&&guided&&<GuidedStudio key={JSON.stringify(guided)} workspace={workspace} starting={guided} onClose={()=>setGuided(null)}
        onOpenRun={onOpenRun} onRoster={onWorkforceReview}/>}
    </aside>
    <div className="composer-dock">
      {restoringSettings&&<p className="composer-notice" role="status">Restoring saved planning settings…</p>}
      {paused&&<p className="composer-notice">Review your data and saved settings before planning. <button className="text-btn" onClick={onUseOwnData}>Open data library</button></p>}
      {(stale||changed)&&<p className="composer-notice">This conversation uses earlier inputs. Start a new conversation to plan with the active data.</p>}
      {(fileError||sourceError)&&<p role="alert" className="composer-notice">{fileError||sourceError}</p>}
      {intro?.model_status&&<p className="composer-notice" role="status">{modelWarning(intro.model_status)}</p>}
      <form className={'composer'+(drag?' dragging':'')} onSubmit={e=>{e.preventDefault();void send(input)}}
        onDragOver={e=>{e.preventDefault();if(!busy)setDrag(true)}} onDragLeave={e=>{if(!e.currentTarget.contains(e.relatedTarget as Node|null))setDrag(false)}} onDrop={e=>{e.preventDefault();setDrag(false);if(!busy)addFile(e.dataTransfer.files[0])}}>
        {file&&<div className="attachment-chip"><Icon name="file" size={17}/><span>{file.name}<small>{Math.max(1,Math.ceil(file.size/1024))} KB</small></span><button type="button" aria-label="Remove attachment" className="icon-btn" disabled={!!busy} onClick={()=>setFile(null)}><Icon name="close" size={14}/></button></div>}
        <label className="visually-hidden" htmlFor="chat-question">Your question</label><textarea id="chat-question" ref={textarea} placeholder={drag?'Drop your spreadsheet here…':isSetup?'Describe your business, roles, or requirements…':file?'What would you like to do with this file?':'Ask about demand, staffing, or your business…'} value={input} rows={1} maxLength={1000}
          onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send(input)}}}/>
        <div className="composer-bar"><input ref={picker} type="file" hidden aria-label="Attach spreadsheet" accept=".csv,.xlsx" onChange={e=>{addFile(e.target.files?.[0]??null);e.target.value=''}}/>
          <button type="button" className="icon-btn attach-btn" aria-label="Attach a spreadsheet" title="Attach CSV or Excel" disabled={!!busy} onClick={()=>picker.current?.click()}><Icon name="attach"/></button>
          <i/><div className="tool-select"><button type="button" aria-expanded={tools} className="tool-trigger" disabled={!!busy} onClick={()=>setTools(!tools)}><Icon name="sliders" size={15}/>{isSetup?'Business setup':'Planning tools'}<Icon name="down" size={12}/></button>
            {tools&&<div className="tool-options" onKeyDown={e=>{if(e.key==='Escape')setTools(false)}}><button type="button" onClick={()=>{setMode('plan');setTools(false);textarea.current?.focus()}}><Icon name="bars"/>Planning assistant</button><button type="button" onClick={()=>{setMode('setup');setFile(null);setTools(false);textarea.current?.focus()}}><Icon name="building"/>Set up my business</button><button type="button" onClick={()=>{setMode('plan');setTools(false);setInput('How much will next week cost?');textarea.current?.focus()}}><Icon name="layers"/>Review labor costs</button></div>}
          </div>{busy==='Waiting for the planner'?<button type="button" className="stop-wait" onClick={()=>pending.current?.abort()}>Stop waiting</button>:<button type="submit" className="send-btn" aria-label="Ask" title="Send message" disabled={!!busy||loading||!!loadError||(!file&&!input.trim())||(!file&&!isSetup&&blocked)}><Icon name="up" size={19}/></button>}
        </div>
      </form>
      <div className="composer-foot"><span title={intro?aiLabel(intro.ai):'Connecting to planner'}><Icon name="layers" size={13}/>{capLabel} · {modelOrigin(intro?.ai??null)}</span><span><kbd>↵</kbd> Send <i>·</i> <kbd>⇧ ↵</kbd> New line</span></div>
    </div>
  </section>;
}

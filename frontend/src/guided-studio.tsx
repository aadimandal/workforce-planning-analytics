import React, {useEffect,useState} from 'react';
import {AvailabilityReview} from './availability-review';
import {api,json} from './studio-api';
import {JobCancellation} from './job-cancellation';

export type GuidedKind = 'wage'|'absence'|'forecast';
export type GuidedStart = {kind:GuidedKind;source_id:string;statement?:string;
  conversation_ref?:{conversation_id:string;review_id:string}};

type Absence = {row_id:string;worker_id:string|null;location:string|null;start:string|null;end:string|null};
type Fields = {start_date?:string|null;end_date?:string|null;location?:string|null;role?:string|null;
  coverage_policy?:string|null;budget_cents?:number|null;absences?:Absence[]};
type Handoff = {type:'wage';job_id:string}|{type:'absence';review_id:string}|{type:'forecast';reply:string};
type Draft = {id:string;kind:GuidedKind;source_id:string;statement:string;revision:number;source_requires_review:boolean;
  separate_scope:boolean;pending:string[];fields:Fields;handoff:Handoff|null;source:{timezone:string;start_date:string;end_date:string;
  locations:string[];roles?:string[];approved_wage_cap_cents?:number|null;employees?:{worker_id:string;display_name:string}[]}};
type Job = {id:string;status:string;error?:string;stage:string;infeasibility?:{minimum_budget_cents?:number}};

const names = {wage:'Check a labor budget',absence:'Repair after employee absences',forecast:'Review a forecast scope'};
const dollars = (amount:number)=>(amount/100).toLocaleString('en-US',{style:'currency',currency:'USD'});
const emptyAbsence = ():Absence => ({row_id:crypto.randomUUID(),worker_id:null,location:null,start:null,end:null});

function parseCents(text:string){
  if(text==='')return null;
  if(!/^\d+(?:\.\d{1,2})?$/.test(text))throw Error('Enter a USD amount with up to two decimal places.');
  const [whole,fraction='']=text.split('.');
  const value=Number(whole)*100+Number(fraction.padEnd(2,'0'));
  if(!Number.isSafeInteger(value)||value>100_000_000_000)throw Error('Enter an amount within the supported wage range.');
  return value;
}

function WageResult({jobId,onOpenRun}:{jobId:string;onOpenRun:(id:string)=>void}){
  const [job,setJob]=useState<Job|null>(null),[run,setRun]=useState(''),[error,setError]=useState('');
  useEffect(()=>{
    const abort=new AbortController();
    let timer:ReturnType<typeof setTimeout>|undefined;
    async function check(){
      try{
        const result=await api<Job>('/api/jobs/'+jobId,{signal:abort.signal});
        if(abort.signal.aborted)return;
        setJob(result);
        if(result.status==='completed'){
          const saved=await api<{run_id:string}>('/api/jobs/'+jobId+'/results',{signal:abort.signal});
          if(!abort.signal.aborted)setRun(saved.run_id);
        }else if(['queued','running','cancel_requested'].includes(result.status))timer=setTimeout(()=>void check(),500);
      }catch(reason){if(!abort.signal.aborted)setError(reason instanceof Error?reason.message:'Cannot reopen the budget calculation.')}
    }
    void check();
    return ()=>{abort.abort();clearTimeout(timer)};
  },[jobId]);
  if(error)return <p role="alert">{error}</p>;
  if(run)return <p>Verified budget proposal saved. <button type="button" onClick={()=>onOpenRun(run)}>Open budget proposal</button></p>;
  if(job?.status==='infeasible')return <p role="alert">{job.infeasibility?.minimum_budget_cents!=null
    ?`Minimum feasible budget ${dollars(job.infeasibility.minimum_budget_cents)}.`
    :job.error??'No feasible proposal under these requirements.'}</p>;
  if(job?.status==='failed'||job?.status==='interrupted')return <p role="alert">{job.error??'The calculation did not finish. Start another review to retry.'}</p>;
  if(job?.status==='cancelled'||job?.status==='timed_out')return <p role="status">{job.stage}. Revise these choices to calculate again.</p>;
  return <><p role="status">{job?.stage??'Opening budget calculation'}…</p>{job&&<JobCancellation job={job} onChange={setJob}/>}</>;
}

export function GuidedStudio({workspace,starting,onClose,onOpenRun,onRoster}:{workspace:string;starting:GuidedStart;
  onClose:()=>void;onOpenRun:(id:string)=>void;onRoster:(id?:string)=>void}){
  const path='/api/workspaces/'+encodeURIComponent(workspace)+'/guided-decisions';
  const [draft,setDraft]=useState<Draft|null>(null),[drafts,setDrafts]=useState<Draft[]>([]);
  const [fields,setFields]=useState<Fields>({}),[separate,setSeparate]=useState(false),[amount,setAmount]=useState('');
  const [busy,setBusy]=useState(''),[error,setError]=useState('');
  function open(record:Draft){
    setDraft(record);setFields(record.fields);setSeparate(record.separate_scope);
    setAmount(record.fields.budget_cents==null?'':(record.fields.budget_cents/100).toFixed(2));
  }
  async function run(label:string,work:()=>Promise<void>){
    setBusy(label);setError('');
    try{await work()}catch(reason){setError(reason instanceof Error?reason.message:'The guided review could not finish.')}
    finally{setBusy('')}
  }
  useEffect(()=>{
    const abort=new AbortController();
    const query=new URLSearchParams({kind:starting.kind,source_id:starting.source_id});
    api<Draft[]>(path+'?'+query,{signal:abort.signal}).then(setDrafts)
      .catch(reason=>{if(!abort.signal.aborted)setError(reason.message)});
    return ()=>abort.abort();
  },[path,starting.kind,starting.source_id]);

  function start(){
    void run('Opening guided review',async()=>open(await api<Draft>(path,json(starting))));
  }
  function field<K extends keyof Fields>(key:K,value:Fields[K]){setFields(old=>({...old,[key]:value}))}
  function absence(index:number,value:Partial<Absence>){
    field('absences',(fields.absences??[]).map((row,i)=>i===index?{...row,...value}:row));
  }
  async function save(review:boolean){
    if(!draft)return;
    await run(review?'Checking required fields':'Saving choices',async()=>{
      const next=draft.kind==='wage'?{...fields,budget_cents:parseCents(amount)}:fields;
      const edits=Object.fromEntries(Object.entries(next).filter(([k,v])=>JSON.stringify(v)!==JSON.stringify(draft.fields[k as keyof Fields])));
      const saved=await api<Draft>(path+'/'+draft.id,{...json({revision:draft.revision,changes:edits,separate_scope:separate}),method:'PATCH'});
      open(saved);
      if(review){
        if(saved.pending.length)throw Error('Complete the highlighted fields and resolve the original wording before review.');
        open(await api<Draft>(path+'/'+saved.id+'/review',json({revision:saved.revision})));
      }
    })
  }
  function siteSelect(value:string|null|undefined,update:(site:string|null)=>void){
    return <select value={value??''} onChange={event=>update(event.target.value||null)}>
      <option value="">Choose a site</option>{draft?.source.locations.map(site=><option key={site}>{site}</option>)}
      <option value="*">All approved sites</option>
    </select>
  }
  return <section className="review-box" aria-label="Guided decision studio">
    <div className="fields"><h3>{names[starting.kind]}</h3><button type="button" className="text-btn" onClick={onClose}>Close guided review</button></div>
    {error&&<p role="alert">{error}</p>}{busy&&<p role="status">{busy}…</p>}
    {!draft&&<>
      <p>Start from the selected approved source, or reopen a saved review.</p>
      <button type="button" disabled={!!busy} onClick={start}>Start guided review</button>
      {!!drafts.length&&<ul>{drafts.map(item=><li key={item.id}><button type="button" onClick={()=>open(item)}>
        {item.handoff?'Open submitted review':'Resume draft'} · {item.statement||names[item.kind]} · revision {item.revision}</button></li>)}</ul>}
      </>}
    {draft&&<p>Approved period {draft.source.start_date} to {draft.source.end_date} · {draft.source.timezone} · revision {draft.revision}.</p>}
    {draft?.statement&&<details open={draft.source_requires_review&&!draft.handoff}><summary>Original request</summary><blockquote>{draft.statement}</blockquote></details>}
    {draft&&!draft.handoff&&<form onSubmit={event=>{event.preventDefault();void save(true)}}>
      <fieldset disabled={!!busy}><legend>Required choices</legend>
        {draft.kind==='absence'?<>
          {draft.source.approved_wage_cap_cents!=null&&<p>Approved roster cap {dollars(draft.source.approved_wage_cap_cents)}.</p>}
          {(fields.absences??[]).map((row,i)=><fieldset key={row.row_id}><legend>Absence {i+1}</legend>
            <div className="fields">
              <label>Employee <select value={row.worker_id??''} onChange={event=>absence(i,{worker_id:event.target.value||null})}>
                <option value="">Choose employee ID</option>{draft.source.employees?.map(item=><option key={item.worker_id} value={item.worker_id}>{item.display_name} · {item.worker_id}</option>)}</select></label>
              <label>Site {siteSelect(row.location,value=>absence(i,{location:value}))}</label>
              <label>Unavailable from <input type="datetime-local" value={row.start??''} onChange={event=>absence(i,{start:event.target.value||null})}/></label>
              <label>Available again <input type="datetime-local" value={row.end??''} onChange={event=>absence(i,{end:event.target.value||null})}/></label>
            </div>
            <button type="button" onClick={()=>field('absences',(fields.absences??[]).filter((_,index)=>index!==i))}>Remove absence</button>
          </fieldset>)}
          <button type="button" disabled={(fields.absences?.length??0)>=20} onClick={()=>field('absences',[...(fields.absences??[]),emptyAbsence()])}>Add absence</button>
        </>:<div className="fields">
          <label>First operating date <input type="date" min={draft.source.start_date} max={draft.source.end_date} value={fields.start_date??''} onChange={event=>field('start_date',event.target.value||null)}/></label>
          <label>Last operating date <input type="date" min={draft.source.start_date} max={draft.source.end_date} value={fields.end_date??''} onChange={event=>field('end_date',event.target.value||null)}/></label>
          <label>Site {siteSelect(fields.location,value=>field('location',value))}</label>
          {draft.kind==='wage'?<>
            <label>Hard budget in USD <input inputMode="decimal" value={amount} onChange={event=>setAmount(event.target.value)}/></label>
            <label>Coverage <select value={fields.coverage_policy??''} onChange={event=>field('coverage_policy',event.target.value||null)}>
              <option value="">Choose a coverage rule</option><option value="require_full_coverage">Require full coverage</option><option value="allow_shortages">Allow shortages</option></select></label>
          </>:<label>Role <select value={fields.role??''} onChange={event=>field('role',event.target.value||null)}>
            <option value="">Choose a role scope</option><option value="*">No role filter</option>{draft.source.roles?.map(role=><option key={role}>{role}</option>)}</select></label>}
        </div>}
        {draft.source_requires_review&&<label className="check"><input type="checkbox" checked={separate} onChange={event=>setSeparate(event.target.checked)}/>
          Review only the choices above as a separate request. Keep the original wording for reference.</label>}
        {!!draft.pending.length&&<p>Still needed · {draft.pending.map(key=>key.split('.').at(-1)?.replaceAll('_',' ')).join(', ')}</p>}
        <div className="fields"><button type="button" onClick={()=>void save(false)}>Save choices</button>
          <button>{draft.kind==='wage'?'Calculate guided budget':draft.kind==='forecast'?'Verify forecast scope':'Prepare availability review'}</button></div>
      </fieldset>
    </form>}
    {draft?.handoff?.type==='wage'&&<WageResult jobId={draft.handoff.job_id} onOpenRun={onOpenRun}/>}
    {draft?.handoff?.type==='absence'&&<AvailabilityReview workspace={workspace} action={{mode:'availability',parent_schedule_id:draft.source_id,review_id:draft.handoff.review_id}} onRoster={onRoster}/>}
    {draft?.handoff?.type==='forecast'&&<p>{draft.handoff.reply}</p>}
    {draft?.handoff&&<div className="fields">
      <button type="button" disabled={!!busy} onClick={()=>void run('Copying confirmed choices',async()=>{
        const revised=await api<Draft>(path+'/'+draft.id+'/revision',json({revision:draft.revision}));
        setDrafts(items=>[draft,...items.filter(item=>item.id!==draft.id)]);
        open(revised);
      })}>Revise these choices</button>
      <button type="button" disabled={!!busy} onClick={()=>{setDraft(null);setDrafts(items=>[draft,...items.filter(item=>item.id!==draft.id)])}}>Back to guided reviews</button>
    </div>}
  </section>;
}

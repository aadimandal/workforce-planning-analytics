import React,{useEffect,useState} from 'react';
import {api,base,json} from './studio-api';
import {Icon} from './studio-icons';

export type Columns = Partial<Record<'timestamp_column'|'time_column'|'location_column'|'quantity_column',string>>;
export type Profile = {id:string;filename:string;sha256:string;sheet:string|null;worksheets:string[];rows:number;
  columns:{name:string;kind:string;missing:number;zeros:number|null;sensitive:boolean;negative?:number|null;outliers?:number|null;non_numeric?:number|null;earliest?:string|null;latest?:string|null;temporal_resolution?:string|null;observed_days?:number|null}[];suggested_mapping:Columns;
  duplicate_rows:number;preview:Record<string,unknown>[];notes:string[];mapping_revision:number;confirmed_mapping:Columns};
type Requirement = {field:string;label:string;subject:string;value:string|number;unit:string;support:string;status:string};
export type Business = {revision:number;requirements:Requirement[];questions:string[]};
export type Proposal = {id:string;base_revision:number;changes:Requirement[];issues:string[];questions:string[];summary:string};
type FileProps={workspace:string;profile:Profile;setProfile:(profile:Profile)=>void;onMap:(file:File,sheet:string|null,columns:Columns)=>void};
const root=(workspace:string)=>'/api/workspaces/'+encodeURIComponent(workspace);
export function FileReview({workspace,profile,setProfile,onMap}:FileProps){
  const [message,setMessage]=useState(''),[working,setWorking]=useState(''),[error,setError]=useState('');
  const path=root(workspace)+'/files/'+encodeURIComponent(profile.id);
  async function execute(name:string,work:()=>Promise<void>){
    if(working)return;setWorking(name);setError('');
    try{await work()}catch(e){setError((e as Error).message)}finally{setWorking('')}
  }
  function load(sheet=profile.sheet){return api<Profile>(path+(sheet?'?sheet='+encodeURIComponent(sheet):''))}
  return <section className="review-box" aria-label="Spreadsheet profile">
    <header><span className="review-icon"><Icon name="file"/></span><div><small>Spreadsheet profile</small><h3>{profile.filename}</h3></div></header>
    <p>{profile.rows.toLocaleString()} rows · {profile.columns.length} columns · {profile.duplicate_rows} duplicate rows</p>
    {profile.worksheets.length>0&&<label>Worksheet<select value={profile.sheet??''} disabled={!!working} onChange={e=>{const sheet=e.target.value;void execute('Reading worksheet',async()=>setProfile(await load(sheet)))}}>{profile.worksheets.map(s=><option key={s}>{s}</option>)}</select></label>}
    <details><summary>Column checks and preview</summary><div className="table"><table><thead><tr>{['Column','Type','Missing','Zeros','Sensitivity'].map(s=><th key={s}>{s}</th>)}</tr></thead>
      <tbody>{profile.columns.map(c=><tr key={c.name}><td>{c.name}</td><td>{c.kind}</td><td>{c.missing}</td><td>{c.zeros??'—'}</td><td>{c.sensitive?'Potentially sensitive':'—'}</td></tr>)}</tbody></table></div>
      {profile.preview.length>0&&<div className="table"><table><thead><tr>{Object.keys(profile.preview[0]).map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{profile.preview.map((r,i)=><tr key={i}>{Object.keys(profile.preview[0]).map(k=><td key={k}>{String(r[k]??'')}</td>)}</tr>)}</tbody></table></div>}
      {profile.columns.filter(c=>c.earliest||c.outliers||c.negative||c.non_numeric).map(c=><p key={c.name}><b>{c.name}</b> · {c.earliest?c.earliest+' to '+c.latest+' · '+(c.observed_days??0)+' observed days · '+(c.temporal_resolution??'Granularity unknown'):[c.outliers?c.outliers+' potential outliers':'',c.negative?c.negative+' negative values':'',c.non_numeric?c.non_numeric+' nonnumeric values':''].filter(Boolean).join(' · ')}</p>)}
      {profile.notes.map((n,i)=><p key={i}>{n}</p>)}<small>Source fingerprint <code>{profile.sha256}</code></small></details>
    <details><summary>Review column mapping</summary>
      <dl className="mapping-list">{Object.entries({...profile.suggested_mapping,...profile.confirmed_mapping}).map(([key,v])=><React.Fragment key={key}><dt>{key.replace('_column','')}</dt><dd>{v} · {profile.confirmed_mapping?.[key as keyof Columns]?'confirmed':'suggested'}</dd></React.Fragment>)}</dl>
      <form onSubmit={e=>{e.preventDefault();void execute('Saving column mapping',async()=>{await api(path+'/mapping',json({message:message.trim(),sheet:profile.sheet,revision:profile.mapping_revision}));setProfile(await load());setMessage('')})}}>
        <label>Describe a column<input disabled={!!working} value={message} onChange={e=>setMessage(e.target.value)} placeholder="For example, quantity is units sold"/></label>
        <button disabled={!message.trim()||!!working}>Confirm mapping</button></form></details>
    <div className="review-actions"><button disabled={!!working} onClick={()=>void execute('Opening the import',async()=>{
      const response=await fetch(base+path+'/original',{credentials:'include'});if(!response.ok)throw Error('Cannot reopen this source file.');
      onMap(new File([await response.blob()],profile.filename),profile.sheet,{...profile.suggested_mapping,...profile.confirmed_mapping});
    })}><Icon name="data" size={15}/>Prepare demand data</button></div>
    {working&&<p role="status">{working}…</p>}{error&&<p role="alert" className="error">{error}</p>}
  </section>;
}
export function FileLibrary({workspace,onMap}:{workspace:string;onMap:FileProps['onMap']}){
  const [files,setFiles]=useState<{id:string;filename:string}[]>([]),[profile,setProfile]=useState<Profile|null>(null),[error,setError]=useState(''),[selected,setSelected]=useState('');
  useEffect(()=>{const abort=new AbortController();api<{files:typeof files}>(root(workspace)+'/files',{signal:abort.signal}).then(r=>setFiles(r.files)).catch(e=>{if(!abort.signal.aborted)setError(e.message)});return ()=>abort.abort()},[workspace]);
  useEffect(()=>{if(!selected)return;const abort=new AbortController();setProfile(null);setError('');
    api<Profile>(root(workspace)+'/files/'+encodeURIComponent(selected),{signal:abort.signal}).then(setProfile).catch(e=>{if(!abort.signal.aborted)setError(e.message)});return ()=>abort.abort()},[workspace,selected]);
  if(!files.length&&!error)return null;
  return <section className="file-library"><h2>Saved spreadsheets</h2><div className="actions">{files.map(f=><button key={f.id} onClick={()=>setSelected(f.id)}><Icon name="file" size={15}/>{f.filename}</button>)}</div>
    {profile&&<FileReview workspace={workspace} profile={profile} setProfile={setProfile} onMap={onMap}/>}
    {error&&<p role="alert" className="error">{error}</p>}</section>;
}
function Requirements({rows}:{rows:Requirement[]}){
  if(!rows.length)return null;
  return <div className="table"><table><thead><tr><th>Requirement</th><th>Value</th><th>Planning support</th></tr></thead><tbody>
    {rows.map((r,i)=><tr key={i}><td>{r.label||r.field}{r.subject?' · '+r.subject:''}</td><td>{String(r.value)} {r.unit}</td><td>{r.support}</td></tr>)}
  </tbody></table></div>;
}
export function BusinessReview({workspace,proposal,onConfirmed}:{workspace:string;proposal:Proposal;onConfirmed:()=>void}){
  const [saved,setSaved]=useState<Business|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
  async function confirm(){
    setBusy(true);setError('');
    try{setSaved(await api<Business>(root(workspace)+'/business/proposals/'+proposal.id+'/confirm',{method:'POST'}));onConfirmed()}catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  return <section className="review-box"><header><span className="review-icon"><Icon name="building"/></span><div><small>Business setup</small><h3>{saved?'Confirmed requirements':'Review proposed requirements'}</h3></div></header>
    <p>{saved?'Saved to the business record at revision '+saved.revision+'.':proposal.summary}</p><Requirements rows={saved?saved.requirements:proposal.changes}/>
    {proposal.issues.map((i,j)=><p key={j} role="alert">{i}</p>)}
    {(saved?.questions??proposal.questions).map((q,i)=><p key={i}>{q}</p>)}
    {!saved&&proposal.changes.length>0&&!proposal.issues.length&&<button className="primary" disabled={busy} onClick={confirm}>Confirm business requirements</button>}
    {error&&<p role="alert" className="error">{error}</p>}</section>;
}
export function BusinessRecord<T>({workspace,config,onApply}:{workspace:string;config:T;onApply:(value:T)=>void}){
  const [projection,setProjection]=useState<{config:T;applied:string[];excluded:string[]}|null>(null),[busy,setBusy]=useState(false);
  useEffect(()=>setProjection(null),[config]);
  async function preview(){
    if(!business||busy)return;
    setError('');setBusy(true);
    try{setProjection(await api(root(workspace)+'/business/planning-config',json({revision:business.revision,config})))}catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  const [business,setBusiness]=useState<Business|null>(null),[error,setError]=useState('');
  useEffect(()=>{const abort=new AbortController();api<Business>(root(workspace)+'/business',{signal:abort.signal}).then(setBusiness).catch(e=>{if(!abort.signal.aborted)setError(e.message)});return ()=>abort.abort()},[workspace]);
  if(error&&!business)return <p className="error" role="alert">{error}</p>;
  return business?.requirements.length?<section className="file-library"><h2>Confirmed business record</h2><p>Revision {business.revision}. Review the planning settings below before generating a schedule.</p><Requirements rows={business.requirements}/>
    <button disabled={busy} onClick={preview}>Preview planning changes</button>
    {projection&&<div className="review-box"><h3>Planning configuration preview</h3>{projection.applied.length>0&&<><p>Supported changes</p><ul>{projection.applied.map(t=><li key={t}>{t}</li>)}</ul></>}
      {projection.excluded.length>0&&<><p>Requires separate review</p><ul>{projection.excluded.map(t=><li key={t}>{t}</li>)}</ul></>}
      {projection.applied.length>0&&<button onClick={()=>{onApply(projection.config);setProjection(null)}}>Apply changes to draft</button>}</div>}
    {error&&<p className="error" role="alert">{error}</p>}</section>:null;
}

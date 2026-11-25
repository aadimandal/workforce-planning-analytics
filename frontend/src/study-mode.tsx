import React, {useEffect,useState} from 'react';
import {api} from './studio-api';
import {discard,prepare,type ReadyTask} from './study-tasks';
import {taskOrder,type Task} from './study-allocation';
import {StudyTrial,type Measurement} from './study-trial';
import './study.css';

type Manifest = {mode:'rehearsal'|'approved';release_commit:string|null;source_fingerprint:string;protocol:string};
type Allocation = {participant:string;slot:number;events:boolean;exportAllowed:boolean;tasks:Task[]};

function download(manifest:Manifest,allocation:Allocation,attempts:Measurement[]) {
  const {participant,slot} = allocation;
  const data = {schema_version:1,evidence:manifest.mode==='rehearsal'?'automated_or_local_engineering':'approved_study',
    release_commit:manifest.release_commit,source_fingerprint:manifest.source_fingerprint,protocol:manifest.protocol,
    participant,allocation_slot:slot,attempts:attempts};
  const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+'\n'],{type:'application/json'}));
  const a = document.createElement('a');
  a.href = url;
  a.download = 'workforce-study-'+participant+'.json';
  a.click();
  window.setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export function StudyMode() {
  const [manifest,setManifest] = useState<Manifest|null>(null);
  const [allocation,setAllocation] = useState<Allocation|null>(null);
  const [attempts,setAttempts] = useState<Measurement[]>([]);
  const [ready,setReady] = useState<ReadyTask|null>(null);
  const [cleanup,setCleanup] = useState<{measurement:Measurement;workspace:string}|null>(null);
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const [withdrawn,setWithdrawn] = useState(false);
  const task = allocation?.tasks[attempts.length];
  useEffect(()=>{
    const abort = new AbortController();
    api<Manifest>('/api/research/study',{signal:abort.signal}).then(setManifest).catch(reason=>{
      if (!abort.signal.aborted) setError(reason instanceof Error?reason.message:'The study is unavailable.');
    });
    return ()=>abort.abort();
  },[]);

  function allocate(event:React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!manifest) return;
    const form = new FormData(event.currentTarget);
    const participant = String(form.get('code')).toUpperCase().trim();
    const expected = manifest.mode==='rehearsal'?/^E\d{3}$/:/^P\d{3}$/;
    if (!expected.test(participant)) {setError('Enter a study code with three digits.');return}
    try {
      const slot = Number(form.get('slot'));
      const exportAllowed = form.get('export') === 'on';
      setAllocation({participant,slot,events:exportAllowed&&form.get('events')==='on',exportAllowed,tasks:taskOrder(slot)});
      setError('');
    } catch (reason) {setError(reason instanceof Error?reason.message:'Invalid allocation.')}
  }
  async function startTask() {
    if (!task||busy) return;
    setBusy(true);setError('');
    try {setReady(await prepare(task))}
    catch (reason) {setError(reason instanceof Error?reason.message:'Synthetic fixture setup failed.')}
    finally {setBusy(false)}
  }
  async function finishTask(measurement:Measurement) {
    if (!ready) return;
    await removeAndRecord(measurement,ready.workspace);
  }
  async function removeAndRecord(measurement:Measurement,workspace:string) {
    setBusy(true);setError('');
    try {
      await discard(workspace);
      setReady(null);setCleanup(null);
      setAttempts(previous=>[...previous,measurement]);
      if(measurement.outcome==='withdrawn') setWithdrawn(true);
    } catch (reason) {
      setCleanup({measurement,workspace});
      setError(reason instanceof Error?reason.message:'The synthetic workspace could not be removed.');
    }
    finally {setBusy(false)}
  }
  function reset() {
    setAllocation(null);setAttempts([]);setError('');setWithdrawn(false);
  }

  return <main className="study-mode">
    <header>
      <h1>Workforce AI comparative study</h1>
      <p><a href="/">Return to the planner</a></p>
    </header>
    {manifest&&<p>{manifest.mode==='rehearsal'?'Engineering rehearsal only':'Authorized study configuration'} · {manifest.release_commit?.slice(0,12)??'Local source'} · {manifest.protocol}</p>}
    {error&&<p className="error" role="alert">{error}</p>}
    {!manifest&&!error&&<p role="status">Checking local study configuration…</p>}
    {manifest&&!allocation&&<form onSubmit={allocate}>
      <h2>Set up the session</h2>
      <p>Use a pseudonymous code issued by the facilitator. Enter only fictional business requirements. During conversation tasks, the local planner temporarily stores chat in an isolated synthetic workspace. The workspace is deleted when you finish an attempt or use the facilitator’s end controls.</p>
      <div className="fields">
        <label>{manifest.mode==='rehearsal'?'Engineering code':'Participant code'} <input name="code" required maxLength={4}
          placeholder={manifest.mode==='rehearsal'?'E001':'P001'}/></label>
        <label>Allocation slot <input name="slot" required type="number" min="1" max="12" step="1"/></label>
      </div>
      <label className="study-choice"><input type="checkbox" name="export"/> Allow download of the local session summary</label>
      <label className="study-choice"><input type="checkbox" name="events"/> Include timestamped action types in the optional download</label>
      <p>The download includes the study code, outcomes and timings. It does not contain names, chat text, workbooks or source data.</p>
      <label className="study-choice"><input type="checkbox" required/>
        {manifest.mode==='rehearsal'?'I confirm this session is an engineering rehearsal without a research participant.':
          'I confirm university approval requirements were met and the participant gave consent before starting.'}</label>
      <button>Set session allocation</button>
    </form>}
    {allocation&&!ready&&<section aria-label="Study progress">
      <h2>{withdrawn?'Participation ended':task?`Attempt ${attempts.length+1} of 6`:'All six attempts recorded'}</h2>
      {task&&!withdrawn&&<p>The timer starts when the task is visible. Setup and instructions outside the task are untimed.</p>}
      {task&&!withdrawn&&<button disabled={busy} onClick={()=>void startTask()}>{busy?'Preparing the synthetic workspace…':'Open next task'}</button>}
      {!!attempts.length&&<ul>{attempts.map(attempt=><li key={attempt.task}>{attempt.task} · {attempt.arm} · {attempt.outcome.replaceAll('_',' ')}</li>)}</ul>}
      {allocation.exportAllowed&&!!attempts.length&&(!withdrawn||manifest?.mode==='rehearsal')&&
        <button disabled={busy} onClick={()=>download(manifest!,allocation,attempts)}>Download session JSON</button>}
      <button disabled={busy} onClick={reset}>Clear session and start again</button>
    </section>}
    {allocation&&ready&&task&&<StudyTrial key={task.id} ready={ready} task={task}
      logEvents={allocation.events} onFinish={finishTask}/>}
    {cleanup&&!busy&&<button onClick={()=>void removeAndRecord(cleanup.measurement,cleanup.workspace)}>Retry closing synthetic workspace</button>}
  </main>;
}

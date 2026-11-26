import {useState} from 'react';
import {api,json} from './studio-api';

export type CancellableJob={id:string;status:string;stage:string;cancellation_supported?:boolean};

export function JobCancellation({job,onChange}:{job:CancellableJob;onChange?:(job:CancellableJob)=>void}){
  const [error,setError]=useState(''),[sending,setSending]=useState(false);
  if(!['queued','running','cancel_requested'].includes(job.status))return null;
  if(job.cancellation_supported===false&&job.status!=='queued')return <p>This comparison is running with bounded solver stages.</p>;
  return <div>
    <button type="button" disabled={sending||job.status==='cancel_requested'} onClick={async()=>{
      setSending(true);setError('');
      try{onChange?.(await api<CancellableJob>('/api/jobs/'+job.id+'/cancel',json({})))}
      catch(reason){setError(reason instanceof Error?reason.message:'Cancellation could not be requested.')}
      finally{setSending(false)}
    }}>{job.status==='cancel_requested'?'Cancel requested':'Cancel calculation'}</button>
    {error&&<p role="alert">{error}</p>}
  </div>;
}

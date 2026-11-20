import React, {useEffect, useId, useState} from 'react';
import type {Transfer} from './upload-file';

export type Operation = {
  filename:string; fileBytes?:number; operation:string; message:string;
  state:'working'|'success'|'failure'; started:number; finished?:number; transfer?:Transfer;
};

export function OperationStatus({title, value}:{title:string; value:Operation}) {
  const heading = useId();
  const [now,setNow] = useState(Date.now);
  useEffect(()=>{
    if (value.finished !== undefined) return;
    setNow(Date.now());
    const timer = window.setInterval(()=>setNow(Date.now()),1000);
    return ()=>window.clearInterval(timer);
  },[value.started,value.finished]);
  const elapsed = Math.max(0,Math.floor(((value.finished ?? now)-value.started)/1000));
  const transfer = value.transfer;
  const percent = transfer?.total ? Math.floor(100*transfer.loaded/transfer.total) : undefined;
  return <aside className="operation-window" aria-labelledby={heading}>
    <div className="operation-title" id={heading}>{title}</div>
    <div className="operation-body">
      <span className="file-icon" aria-hidden="true"/>
      <div className="operation-content">
        <strong className="operation-file">{value.filename}</strong>
        {value.fileBytes !== undefined && <small>File size · {value.fileBytes.toLocaleString()} bytes</small>}
        <div role={value.state==='failure'?'alert':'status'} aria-live={value.state==='failure'?'assertive':'polite'} aria-atomic="true" className={'operation-message '+value.state}>
          <strong>{value.operation}</strong><span>{value.message}</span>
        </div>
        {value.state==='working' && <div className="operation-track" role="progressbar"
          aria-label={value.operation} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
          <div className={percent===undefined?'scanning':'measured'} style={percent===undefined?undefined:{width:percent+'%'}}/>
        </div>}
        <div className="operation-metrics">
          {transfer && <span>{transfer.loaded.toLocaleString()}{transfer.total ? ' / '+transfer.total.toLocaleString() : ''} request bytes{percent!==undefined && ' · '+percent+'%'}</span>}
          <span>Elapsed {Math.floor(elapsed/60)}m {elapsed%60}s</span>
        </div>
      </div>
    </div>
  </aside>;
}

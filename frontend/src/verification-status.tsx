import {useEffect,useState} from 'react';
import {api} from './studio-api';
export type Verification = {outcome:string;eligible_for_approval:boolean};
const labels:Record<string,string>={
  verified_feasible:'Assignment coverage and modeled costs independently verified.',
  verified_feasible_with_authorized_shortages:'Modeled costs and explicitly authorized shortages independently verified. Full coverage is not achieved.',
  unverified_shortages_require_explicit_policy:'Approval blocked: review an adaptive proposal with an explicit shortage policy.',
  unverified_role_projection:'Approval blocked: this view covers only part of the approved staffing requirement.',
  unverified_input_context:'Approval blocked: this exploratory result has no retained approved source. Review and approve canonical input before planning.',
};
export function VerificationStatus({value}:{value:Verification|undefined}){
  if(!value)return <p aria-live="polite" aria-label="Independent decision verification">Independent verification is unavailable. A new approval is blocked pending verification.</p>;
  return <p aria-live="polite" aria-label="Independent decision verification">{labels[value.outcome]??'This result has no supported independent verification outcome.'} {value.eligible_for_approval?'Manager approval and current-input checks are still required.':'Consequential approval is blocked.'} Estimates are separate from actual payroll and employment-law review.</p>;
}

export function RunVerificationStatus({workspace,runId}:{workspace:string;runId:string}){
  const [value,setValue]=useState<Verification>();
  useEffect(()=>{
    const abort=new AbortController();setValue(undefined);
    void api<{verification_status:string;verification_binding_valid:boolean;verification_eligible:boolean}>(
      '/api/workspaces/'+workspace+'/adaptive/runs/'+runId+'/approval',{signal:abort.signal}).then(status=>{
      if(!abort.signal.aborted)setValue(status.verification_binding_valid?{outcome:status.verification_status,eligible_for_approval:status.verification_eligible}:undefined);
    }).catch(()=>{if(!abort.signal.aborted)setValue(undefined)});
    return()=>abort.abort();
  },[workspace,runId]);
  return <VerificationStatus value={value}/>;
}

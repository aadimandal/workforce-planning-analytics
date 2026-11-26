import {useEffect,useState} from 'react';
import {api,json} from './studio-api';

type Status={enabled:boolean;active:boolean;required_confirmations:string[];attestation:{valid_until:string}|null};
const labels:Record<string,string>={
  partner_authorization:'The partner has authorized this limited shadow pilot.',
  data_use_permission:'The permitted fields and uses are recorded in the data-use agreement.',
  institutional_requirements:'The applicable faculty and institutional requirements have been reviewed.',
  protected_device:'The designated device is protected and restricted to its authorized operator.',
  disk_encryption_verified:'The operator has verified disk encryption on this device.',
  private_account_and_browser:'A private OS account and browser profile are in use.',
  pseudonymous_employee_ids:'Employee scheduling codes replace names; the mapping stays with the business.',
  irrelevant_personal_fields_excluded:'Medical reasons, contact details and irrelevant personal characteristics are excluded.',
  unsupported_work_rules_reviewed:'The manager has reviewed unsupported break, overtime and employment requirements.',
  retention_and_deletion:'A custodian and deletion deadline cover application records and retained copies.',
  export_handling:'Workbook handling and authorized recipients are agreed.',
  backup_protection:'Backups have protected storage, a custodian and a tested recovery procedure.',
  incident_response:'The operator knows the incident contact and stop-use procedure.',
  shadow_only_no_publication:'This is advisory shadow testing; publishing and employee communication stay with the business.',
};

export function PilotPanel({workspace,onProfile}:{workspace:string;onProfile:(enabled:boolean)=>void}){
  const [status,setStatus]=useState<Status|null>(null),[error,setError]=useState(''),[editing,setEditing]=useState(false);
  const [profileLoaded,setProfileLoaded]=useState(false);
  const [agreement,setAgreement]=useState(''),[device,setDevice]=useState(''),[custodian,setCustodian]=useState('');
  const [days,setDays]=useState(7),[confirmed,setConfirmed]=useState<string[]>([]),[saving,setSaving]=useState(false);
  const path='/api/workspaces/'+workspace+'/pilot-attestation';
  useEffect(()=>{
    const abort=new AbortController();
    void api<{business_pilot:boolean}>('/api/security/profile',{signal:abort.signal}).then(async profile=>{
      if(abort.signal.aborted)return;
      onProfile(profile.business_pilot);
      setProfileLoaded(true);
      if(profile.business_pilot){const value=await api<Status>(path,{signal:abort.signal});if(!abort.signal.aborted)setStatus(value)}
    }).catch(reason=>{if(!abort.signal.aborted)setError(reason instanceof Error?reason.message:'Cannot verify the operating profile.')});
    return()=>abort.abort();
  },[path,onProfile]);
  if(!status)return error?<p role="alert">{error}</p>:profileLoaded?<p className="aside-note" aria-label="Operating profile">Synthetic testing mode. Keep partner records out of this workspace; use the protected shadow-pilot launch for authorized data.</p>:null;
  return <section className="sheet" aria-label="Protected shadow pilot">
    <div className="sheet-head"><h2>Protected local shadow pilot</h2><p>Models are disabled. Use canonical demand and pseudonymous roster templates. Advanced research tools, generic attachments and shared access are unavailable in this profile.</p></div>
    <div className="sheet-body">
      <p>These statements record the operator's checks. The application cannot verify consent, institutional authorization or device security.</p>
      <p>Actual payroll, schedule publication and employee notifications stay outside this application. Required breaks, overtime and other unsupported rules need separate manager review.</p>
      {status.active&&!editing?<p role="status">Pilot conditions recorded until {new Date(status.attestation!.valid_until).toLocaleDateString()}. <button type="button" onClick={()=>setEditing(true)}>Review or renew conditions</button></p>:<form onSubmit={async event=>{
        event.preventDefault();setSaving(true);setError('');
        try{await api(path,json({agreement_ref:agreement,device_ref:device,custodian_ref:custodian,retention_days:days,confirmations:confirmed}));location.reload()}
        catch(reason){setError(reason instanceof Error?reason.message:'The pilot conditions could not be recorded.')}
        finally{setSaving(false)}
      }}>
        <p>Business-data operations remain blocked until every condition is recorded. Keep the agreement itself outside the application; enter reference codes below.</p>
        <div className="fields">
          <label>Agreement reference code <input required pattern="[A-Za-z0-9][A-Za-z0-9._/-]{2,79}" value={agreement} onChange={e=>setAgreement(e.target.value)}/></label>
          <label>Device reference code <input required pattern="[A-Za-z0-9][A-Za-z0-9._/-]{2,79}" value={device} onChange={e=>setDevice(e.target.value)}/></label>
          <label>Custodian reference code <input required pattern="[A-Za-z0-9][A-Za-z0-9._/-]{2,79}" value={custodian} onChange={e=>setCustodian(e.target.value)}/></label>
          <label>Retention review in days <input required type="number" min="1" max="30" value={days} onChange={e=>setDays(Number(e.target.value))}/></label>
        </div>
        <fieldset><legend>Required operator confirmations</legend>{status.required_confirmations.map(key=><label key={key} style={{display:'block',marginBlock:'.5rem'}}><input type="checkbox" checked={confirmed.includes(key)} onChange={e=>setConfirmed(old=>e.target.checked?[...old,key]:old.filter(value=>value!==key))}/>{labels[key]??key}</label>)}</fieldset>
        <button disabled={saving||confirmed.length!==status.required_confirmations.length}>Record pilot conditions</button>
      </form>}
      {error&&<p role="alert">{error}</p>}
    </div>
  </section>;
}

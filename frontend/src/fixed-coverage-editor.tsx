import React from 'react';

type Window = {name:string; start:string; end:string; minimum_headcount:number; eligible_roles:string[]; weekdays?:number[]; [key:string]:unknown};
type CoverageConfig = {roles:Array<{role_id:string}>; fixed_coverage_windows?:Window[]};
const weekdays = ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'];

export function FixedCoverageEditor<T extends CoverageConfig>({config,onChange}:{config:T;onChange:(config:T)=>void}) {
  const windows = config.fixed_coverage_windows ?? [];
  const update = (index:number, changes:Partial<Window>) =>
    onChange({...config,fixed_coverage_windows:windows.map((window,i)=>i===index?{...window,...changes}:window)});
  return <details><summary>Fixed coverage windows</summary>
    <p>Require a minimum number of eligible roles during specific times. A scheduled worker can also cover regular role requirements.</p>
    {windows.map((window,index)=><fieldset key={index}><legend>Coverage window {index+1}</legend>
      <label>Name <input value={window.name ?? ''} onChange={event=>update(index,{name:event.target.value})}/></label>
      <label>Start (HH:MM) <input value={window.start ?? ''} onChange={event=>update(index,{start:event.target.value})}/></label>
      <label>End (HH:MM) <input value={window.end ?? ''} onChange={event=>update(index,{end:event.target.value})}/></label>
      <label>Minimum staff <input type="number" min="0" step="1" value={window.minimum_headcount ?? 0} onChange={event=>update(index,{minimum_headcount:Number(event.target.value)})}/></label>
      <p>Eligible roles</p>
      {config.roles.map(role=><label key={role.role_id}><input type="checkbox" checked={(window.eligible_roles ?? []).includes(role.role_id)} onChange={event=>update(index,{eligible_roles:event.target.checked?[...(window.eligible_roles??[]),role.role_id]:(window.eligible_roles??[]).filter(value=>value!==role.role_id)})}/>{role.role_id}</label>)}
      <p>Days covered</p>
      {weekdays.map((day,dayIndex)=><label key={day}><input type="checkbox" checked={(window.weekdays ?? [0,1,2,3,4,5,6]).includes(dayIndex)} onChange={event=>{const selected=window.weekdays??[0,1,2,3,4,5,6];update(index,{weekdays:event.target.checked?[...selected,dayIndex]:selected.filter(value=>value!==dayIndex)})}}/>{day}</label>)}
      <button type="button" onClick={()=>onChange({...config,fixed_coverage_windows:windows.filter((_,i)=>i!==index)})}>Remove coverage window</button>
    </fieldset>)}
    <button type="button" disabled={!config.roles.length} onClick={()=>onChange({...config,fixed_coverage_windows:[...windows,{name:'',start:'09:00',end:'17:00',minimum_headcount:1,eligible_roles:[config.roles[0].role_id]}]})}>Add coverage window</button>
  </details>;
}

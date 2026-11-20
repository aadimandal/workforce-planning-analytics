import React, {useState} from 'react';
import {DateExceptionsEditor, type CalendarConfig} from './calendar-editor';

type Rule = {role_id:string; type:string; minimum_headcount?:number; demand_units_per_worker?:number; threshold?:number; [key:string]:unknown};
type LocalExceptions = Pick<CalendarConfig, 'closed_dates' | 'closed_date_ranges' | 'special_operating_hours'>;
type Override = LocalExceptions & {operating_hours?:Record<string,string>; closed_weekdays?:number[]; coverage_rules?:Rule[]; [key:string]:unknown};
type LocationConfig = LocalExceptions & {operating_hours:Record<string,string>; closed_weekdays?:number[]; roles:Array<{role_id:string}>;
  coverage_rules:Rule[]; location_overrides?:Record<string,Override>};
const days = ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'];

export function LocationOverridesEditor<T extends LocationConfig>({config,locations,onChange}:{config:T;locations:string[];onChange:(value:T)=>void}) {
  const [newLocation,setNewLocation] = useState('');
  const overrides = config.location_overrides ?? {};
  const setOverride = (location:string, override:Override) => onChange({...config,location_overrides:{...overrides,[location]:override}});
  const removeField = (location:string, field:keyof Override) => {const next={...overrides[location]}; delete next[field]; setOverride(location,next)};
  return <details><summary>Location-specific settings</summary>
    <p>A location uses shared settings unless its own hours or coverage rules are enabled. Location rules replace the shared rules for that location.</p>
    <label>Location ID <input list="available-locations" value={newLocation} onChange={event=>setNewLocation(event.target.value)}/></label>
    <datalist id="available-locations">{locations.map(location=><option key={location} value={location}/>)}</datalist>
    <button type="button" disabled={!newLocation.trim() || Object.hasOwn(overrides,newLocation.trim())} onClick={()=>{setOverride(newLocation.trim(),{});setNewLocation('')}}>Add location</button>
    {Object.entries(overrides).map(([location,override])=><fieldset key={location}><legend>{location}</legend>
      <label><input type="checkbox" checked={!!override.operating_hours} onChange={event=>{
        if (event.target.checked) setOverride(location,{...override,operating_hours:{...config.operating_hours}});
        else removeField(location,'operating_hours');
      }}/> Use different operating hours</label>
      {override.operating_hours && days.map((day,index)=><label key={day}>{day} hours <input value={override.operating_hours?.[String(index)] ?? ''} onChange={event=>setOverride(location,{...override,operating_hours:{...override.operating_hours,[String(index)]:event.target.value}})}/></label>)}
      <label><input type="checkbox" checked={override.closed_weekdays !== undefined} onChange={event=>{
        if (event.target.checked) setOverride(location,{...override,closed_weekdays:[...(config.closed_weekdays??[])]});
        else removeField(location,'closed_weekdays');
      }}/> Use different recurring closures</label>
      {override.closed_weekdays && days.map((day,index)=><label key={day}><input type="checkbox" checked={override.closed_weekdays?.includes(index)} onChange={event=>{const selected=override.closed_weekdays??[];setOverride(location,{...override,closed_weekdays:event.target.checked?[...selected,index]:selected.filter(value=>value!==index)})}}/>Closed every {day}</label>)}
      <details><summary>Location calendar exceptions</summary>
        <DateExceptionsEditor config={override} shared={config} onChange={next=>setOverride(location,next)}/>
      </details>
      <label><input type="checkbox" checked={override.coverage_rules !== undefined} onChange={event=>{
        if (event.target.checked) setOverride(location,{...override,coverage_rules:config.coverage_rules.map(rule=>({...rule}))});
        else removeField(location,'coverage_rules');
      }}/> Use different coverage rules</label>
      {override.coverage_rules && <>
        {override.coverage_rules.map((rule,index)=>{
          const rules=override.coverage_rules!;
          const update=(change:Partial<Rule>)=>setOverride(location,{...override,coverage_rules:rules.map((item,i)=>i===index?{...item,...change}:item)});
          return <fieldset key={index}><legend>Rule {index+1}</legend>
            <label>Role <select value={rule.role_id} onChange={event=>update({role_id:event.target.value})}>{config.roles.map(role=><option key={role.role_id}>{role.role_id}</option>)}</select></label>
            <label>Rule <select value={rule.type} onChange={event=>update({type:event.target.value})}><option value="static">Minimum staff</option><option value="ratio">Demand per worker</option><option value="threshold">Demand threshold</option></select></label>
            {(rule.type==='static'||rule.type==='threshold')&&<label>Minimum staff <input type="number" min="0" step="1" value={rule.minimum_headcount??0} onChange={event=>update({minimum_headcount:Number(event.target.value)})}/></label>}
            {rule.type==='ratio'&&<label>Demand units per worker <input type="number" min="0.01" step="any" value={rule.demand_units_per_worker??''} onChange={event=>update({demand_units_per_worker:Number(event.target.value)})}/></label>}
            {rule.type==='threshold'&&<label>Threshold <input type="number" min="0" step="any" value={rule.threshold??0} onChange={event=>update({threshold:Number(event.target.value)})}/></label>}
            <button type="button" disabled={rules.length<=1} onClick={()=>setOverride(location,{...override,coverage_rules:rules.filter((_,i)=>i!==index)})}>Remove rule</button>
          </fieldset>;
        })}
        <button type="button" disabled={!config.roles.length} onClick={()=>setOverride(location,{...override,coverage_rules:[...override.coverage_rules!,{role_id:config.roles[0].role_id,type:'static',minimum_headcount:0}]})}>Add location rule</button>
      </>}
      <button type="button" onClick={()=>{const next={...overrides};delete next[location];onChange({...config,location_overrides:next})}}>Remove location settings</button>
    </fieldset>)}
  </details>;
}

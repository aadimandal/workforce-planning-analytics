import React, {useState} from 'react';

export type CalendarConfig = {
  bucket_minutes:number;
  operating_hours:Record<string, string>;
  closed_weekdays?:number[];
  closed_dates?:string[];
  closed_date_ranges?:Array<{start:string; end:string; [key:string]:unknown}>;
  special_operating_hours?:Record<string, string>;
};

const weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

export function CalendarEditor<T extends CalendarConfig>({config, onChange}:{config:T; onChange:(config:T)=>void}) {
  const closed = config.closed_weekdays ?? [];
  return <>
    <h2>Operating hours</h2>
    <label>Planning interval <select value={config.bucket_minutes} onChange={event=>onChange({...config, bucket_minutes:Number(event.target.value)})}>
      {![15,30,60].includes(config.bucket_minutes) && <option value={config.bucket_minutes}>{config.bucket_minutes} minutes</option>}
      {[15,30,60].map(minutes=><option key={minutes} value={minutes}>{minutes} minutes</option>)}
    </select></label>
    <p>Changing the interval may require importing the demand data again.</p>
    {weekdays.map((day, index)=><div key={day}>
      <label>{day} hours <input aria-label={`${day} hours`} value={config.operating_hours[String(index)] ?? ''} onChange={event=>onChange({...config, operating_hours:{...config.operating_hours, [String(index)]:event.target.value}})} placeholder="09:00-17:00" /></label>
      <label><input type="checkbox" checked={closed.includes(index)} onChange={event=>onChange({...config, closed_weekdays:event.target.checked?[...closed,index]:closed.filter(value=>value!==index)})}/> Closed every {day}</label>
    </div>)}
    <details><summary>Closures and special hours</summary>
      <DateExceptionsEditor config={config} onChange={onChange}/>
    </details>
  </>;
}

type Exceptions = Pick<CalendarConfig, 'closed_dates' | 'closed_date_ranges' | 'special_operating_hours'>;
const exceptionFields = {
  closed_dates: 'Use different closed dates',
  closed_date_ranges: 'Use different closed date ranges',
  special_operating_hours: 'Use different special hours'
} as const;

export function DateExceptionsEditor<T extends Exceptions>({config, onChange, shared}:{
  config:T; onChange:(value:T)=>void; shared?:Exceptions;
}) {
  const [closedDate, setClosedDate] = useState('');
  const [rangeStart, setRangeStart] = useState('');
  const [rangeEnd, setRangeEnd] = useState('');
  const [specialDate, setSpecialDate] = useState('');
  const [specialOpen, setSpecialOpen] = useState('09:00');
  const [specialClose, setSpecialClose] = useState('17:00');
  const dates = config.closed_dates ?? [];
  const ranges = config.closed_date_ranges ?? [];
  const special = config.special_operating_hours ?? {};

  const visible = (key:keyof Exceptions) => !shared || config[key] !== undefined;
  function toggle(key:keyof Exceptions, enabled:boolean) {
    const next = {...config};
    if (enabled) Object.assign(next, {[key]: shared?.[key] ?? (key === 'special_operating_hours' ? {} : [])});
    else delete next[key];
    onChange(next);
  }
  return <>
    {shared && (Object.keys(exceptionFields) as Array<keyof Exceptions>).map(key=>
      <label key={key}><input type="checkbox" checked={visible(key)}
        onChange={event=>toggle(key,event.target.checked)}/>{exceptionFields[key]}</label>)}
      <p>Special hours take precedence over closures on the same date.</p>
      {visible("closed_dates") && <section><h3>Single closed dates</h3>
      {dates.map((date,index)=><div key={`${date}-${index}`}>{date} <button type="button" aria-label={`Remove closed date ${date}`} onClick={()=>onChange({...config,closed_dates:dates.filter((_,i)=>i!==index)})}>Remove</button></div>)}
      <label>Closed date <input type="date" value={closedDate} onChange={event=>setClosedDate(event.target.value)}/></label>
      <button type="button" disabled={!closedDate || dates.includes(closedDate)} onClick={()=>{onChange({...config,closed_dates:[...dates,closedDate]});setClosedDate('')}}>Add closed date</button>
      </section>}
      {visible("closed_date_ranges") && <section><h3>Closed date ranges</h3>
      {ranges.map((range,index)=><div key={index}>{range.start} to {range.end} <button type="button" aria-label={`Remove closed range ${range.start} to ${range.end}`} onClick={()=>onChange({...config,closed_date_ranges:ranges.filter((_,i)=>i!==index)})}>Remove</button></div>)}
      <label>First closed date <input type="date" value={rangeStart} onChange={event=>setRangeStart(event.target.value)}/></label>
      <label>Last closed date <input type="date" value={rangeEnd} onChange={event=>setRangeEnd(event.target.value)}/></label>
      <button type="button" disabled={!rangeStart || !rangeEnd || rangeEnd<rangeStart} onClick={()=>{onChange({...config,closed_date_ranges:[...ranges,{start:rangeStart,end:rangeEnd}]});setRangeStart('');setRangeEnd('')}}>Add closed range</button>
      </section>}
      {visible("special_operating_hours") && <section><h3>Special operating hours</h3>
      {Object.entries(special).map(([date,hours])=><div key={date}>{date}: {hours} <button type="button" aria-label={`Remove special hours for ${date}`} onClick={()=>{const remaining={...special};delete remaining[date];onChange({...config,special_operating_hours:remaining})}}>Remove</button></div>)}
      <label>Special date <input type="date" value={specialDate} onChange={event=>setSpecialDate(event.target.value)}/></label>
      <label>Open <input type="time" value={specialOpen} onChange={event=>setSpecialOpen(event.target.value)}/></label>
      <label>Close <input type="time" disabled={specialClose==='24:00'} value={specialClose==='24:00'?'':specialClose} onChange={event=>setSpecialClose(event.target.value)}/></label>
      <label><input type="checkbox" checked={specialClose==='24:00'} onChange={event=>setSpecialClose(event.target.checked?'24:00':'17:00')}/> Close at midnight</label>
      <button type="button" disabled={!specialDate || !specialOpen || !specialClose || specialClose<=specialOpen} onClick={()=>{onChange({...config,special_operating_hours:{...special,[specialDate]:`${specialOpen}-${specialClose}`}});setSpecialDate('')}}>Save special hours</button>
      </section>}
  </>;
}

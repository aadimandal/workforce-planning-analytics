import React, {useState} from 'react';
import {coverageGrid, type CoverageRow} from './schedule-model';

export function ScheduleView({coverage}:{coverage:CoverageRow[]}) {
  const [location,setLocation]=useState(''),[date,setDate]=useState(''),[role,setRole]=useState('');
  const locations=[...new Set(coverage.map(row=>row.location_id))].sort();
  const dates=[...new Set(coverage.map(row=>row.bucket_start.slice(0,10)))].sort();
  const roles=[...new Set(coverage.map(row=>row.role_id))].sort();
  const grid=coverageGrid(coverage,location,date,role);
  return <section aria-label="Role-level staffing schedule"><h2>Role-level staffing schedule</h2>
    <p>Each cell shows scheduled / required staff. Shortages are shown separately. These are role capacities, not named employee assignments.</p>
    <label>Location <select value={location} onChange={event=>setLocation(event.target.value)}><option value="">All locations</option>{locations.map(value=><option key={value}>{value}</option>)}</select></label>
    <label>Date <select value={date} onChange={event=>setDate(event.target.value)}><option value="">All dates</option>{dates.map(value=><option key={value}>{value}</option>)}</select></label>
    <label>Role <select value={role} onChange={event=>setRole(event.target.value)}><option value="">All roles</option>{roles.map(value=><option key={value}>{value}</option>)}</select></label>
    {!grid.lines.length?<p>No coverage matches these filters.</p>:<div className="table"><table><thead><tr><th scope="col">Location</th><th scope="col">Date and time</th>{grid.roles.map(value=><th key={value} scope="col">{value}</th>)}</tr></thead>
      <tbody>{grid.lines.map(line=><tr key={JSON.stringify([line.location,line.time])}><td>{line.location}</td><td>{line.time.replace('T',' ')}</td>{grid.roles.map(value=>{const cell=line.cells[value];return <td key={value}>{cell?`${cell.scheduled} / ${cell.required}${cell.shortage?` — shortage ${cell.shortage}`:''}`:'—'}</td>})}</tr>)}</tbody></table></div>}
  </section>;
}

export type CoverageRow = {location_id:string; bucket_start:string; role_id:string;
  required_headcount:number; scheduled_headcount:number; shortage_headcount:number; [key:string]:string|number|null};
export type CoverageCell = {required:number; scheduled:number; shortage:number};
export type CoverageLine = {location:string; time:string; cells:Record<string,CoverageCell>};

/** Group the optimizer's coverage rows without calculating or changing the plan. */
export function coverageGrid(rows:CoverageRow[], location:string, date:string, role:string) {
  const filtered=rows.filter(row=>(!location||row.location_id===location) &&
    (!date||row.bucket_start.slice(0,10)===date) && (!role||row.role_id===role));
  const roles=[...new Set(filtered.map(row=>row.role_id))].sort();
  const groups=new Map<string,CoverageLine>();
  for (const row of filtered) {
    const key=JSON.stringify([row.location_id,row.bucket_start]);
    let line=groups.get(key);
    if (!line) {line={location:row.location_id,time:row.bucket_start,cells:{}};groups.set(key,line)}
    line.cells[row.role_id]={required:row.required_headcount,scheduled:row.scheduled_headcount,shortage:row.shortage_headcount};
  }
  return {roles,lines:[...groups.values()].sort((a,b)=>a.time.localeCompare(b.time)||a.location.localeCompare(b.location))};
}

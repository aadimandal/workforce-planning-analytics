import {test} from 'node:test';
import assert from 'node:assert/strict';
import {coverageGrid} from '../src/schedule-model.ts';

test('schedule grid uses the engine values and filters by date, location and role',()=>{
  const rows=[{location_id:'north',bucket_start:'2026-02-02T09:00:00',role_id:'trainer',required_headcount:3,scheduled_headcount:2,shortage_headcount:1},
    {location_id:'north',bucket_start:'2026-02-02T09:00:00',role_id:'lead',required_headcount:1,scheduled_headcount:1,shortage_headcount:0},
    {location_id:'south',bucket_start:'2026-02-03T09:00:00',role_id:'trainer',required_headcount:2,scheduled_headcount:2,shortage_headcount:0}];
  const all=coverageGrid(rows,'','','');
  assert.deepEqual(all.roles,['lead','trainer']);
  assert.deepEqual(all.lines[0].cells.trainer,{required:3,scheduled:2,shortage:1});
  const filtered=coverageGrid(rows,'south','2026-02-03','trainer');
  assert.equal(filtered.lines.length,1);
  assert.deepEqual(filtered.lines[0].cells.trainer,{required:2,scheduled:2,shortage:0});
  assert.equal(coverageGrid(rows,'south','2026-02-02','').lines.length,0);
});

import {test} from 'node:test';
import assert from 'node:assert/strict';
import {addRole, addRule, editRole, editRule, forecastSettings, preparationSettings, removeRole, removeRule, shiftValue} from '../src/config-model.ts';

test('legacy edits preserve precedence and unknown settings', () => {
  const source = {roles:[{role_id:'trainer', hourly_cost:16, maximum_headcount:4}],
    coverage_rules:[{role_id:'trainer', type:'ratio', demand_units_per_worker:4}],
    role_definitions:{first:{name:'trainer', hourly_cost:16, maximum_headcount:4,
      rule_type:'ratio', demand_units_per_worker:4, custom:'retained'}},
    future_setting:{unchanged:true}};
  const renamed = editRole(source, 0, 'role_id', 'coach');
  const adjusted = editRule(renamed, 0, 'demand_units_per_worker', 5);
  assert.equal(adjusted.role_definitions.first.name, 'coach');
  assert.equal(adjusted.role_definitions.first.demand_units_per_worker, 5);
  assert.equal(adjusted.role_definitions.first.custom, 'retained');
  assert.deepEqual(adjusted.future_setting, {unchanged:true});
  assert.equal(source.role_definitions.first.name, 'trainer');
  assert.throws(() => editRule(adjusted, 0, 'role_id', 'other'));
});

test('current schema edits retain extra role and rule fields', () => {
  const source = {roles:[{role_id:'lead', hourly_cost:20, maximum_headcount:null, custom:'keep'}],
    coverage_rules:[{role_id:'lead', type:'static', minimum_headcount:1, note:'keep'}]};
  const result = editRole(source, 0, 'hourly_cost', 25);
  assert.equal(result.roles[0].custom, 'keep');
  assert.equal(result.coverage_rules[0].note, 'keep');
});

test('legacy role names use the same whitespace normalization as the engine', () => {
  const source = {roles:[{role_id:'trainer', hourly_cost:16, maximum_headcount:null}],
    coverage_rules:[{role_id:'trainer', type:'static', minimum_headcount:1}],
    role_definitions:{a:{name:' trainer ', hourly_cost:16, rule_type:'static', minimum_headcount:1}}};
  const result = editRole(source, 0, 'hourly_cost', 22);
  assert.equal(result.role_definitions.a.hourly_cost, 22);
  assert.equal(result.role_definitions.a.name, ' trainer ');
});

test('every calendar change invalidates prepared raw data', () => {
  const base = {bucket_minutes:30, operating_hours:{0:'09:00-17:00'}};
  const original = preparationSettings(base);
  for (const change of [{closed_weekdays:[0]}, {closed_dates:['2026-01-01']},
    {closed_date_ranges:[{start:'2026-01-01',end:'2026-01-02'}]},
    {special_operating_hours:{'2026-01-01':'10:00-12:00'}},
    {location_overrides:{site_a:{closed_weekdays:[1]}}}]) {
    assert.notEqual(preparationSettings({...base, ...change}), original);
  }
  assert.equal(preparationSettings({...base, unrelated_setting:123}), original);
});

test('renaming a role updates location rules and fixed windows without losing extra fields', () => {
  const source = {roles:[{role_id:'trainer',hourly_cost:20,maximum_headcount:null},
      {role_id:'manager',hourly_cost:30,maximum_headcount:1}],
    coverage_rules:[{role_id:'trainer',type:'static',minimum_headcount:1}],
    fixed_coverage_windows:[{name:'Opening',eligible_roles:['trainer','manager'],extra:true}],
    location_overrides:{site_a:{extra:'keep',coverage_rules:[{role_id:'trainer',type:'static',minimum_headcount:2,note:'keep'}]}}};
  const updated = editRole(source,0,'role_id','coach');
  assert.deepEqual(updated.fixed_coverage_windows[0].eligible_roles,['coach','manager']);
  assert.equal(updated.fixed_coverage_windows[0].extra,true);
  assert.equal(updated.location_overrides.site_a.coverage_rules[0].role_id,'coach');
  assert.equal(updated.location_overrides.site_a.coverage_rules[0].note,'keep');
  assert.equal(source.location_overrides.site_a.coverage_rules[0].role_id,'trainer');
  assert.throws(()=>editRole(source,0,'role_id','manager'), /unique/);
});

test('roles can be added and removed while legacy definitions remain authoritative', () => {
  const source={roles:[{role_id:'trainer',hourly_cost:20,maximum_headcount:null}],
    coverage_rules:[{role_id:'trainer',type:'static',minimum_headcount:1}],
    role_definitions:{staff:{name:'trainer',hourly_cost:20,rule_type:'static',minimum_headcount:1,extra:'keep'}}};
  const added=addRole(source);
  assert.equal(added.roles[1].role_id,'New role 1');
  assert.equal(added.role_definitions.new_role_1.name,'New role 1');
  const removed=removeRole(added,1);
  assert.deepEqual(removed,source);
  assert.throws(()=>removeRole(source,0),/At least one/);
  const referenced={...added,fixed_coverage_windows:[{eligible_roles:['New role 1']}]};
  assert.throws(()=>removeRole(referenced,1),/fixed windows/);
});

test('multiple shared coverage rules can be added and removed', () => {
  const source={roles:[{role_id:'trainer',hourly_cost:20,maximum_headcount:null}],
    coverage_rules:[{role_id:'trainer',type:'static',minimum_headcount:1,extra:'keep'}]};
  const added=addRule(source);
  assert.equal(added.coverage_rules.length,2);
  assert.deepEqual(removeRule(added,1),source);
  assert.throws(()=>removeRule(source,0),/At least one/);
  assert.throws(()=>addRule({...source,role_definitions:{}}),/one rule per role/);
});

test('partial forecast and shift settings show existing workflow defaults and retain extras', () => {
  const forecast=forecastSettings({forecast_days:3,custom:'keep'}, ['holt_winters']);
  assert.equal(forecast.forecast_days,3);
  assert.equal(forecast.training_days,112);
  assert.ok(forecast.models.includes('holt_winters'));
  assert.equal(forecast.custom,'keep');
  assert.equal(shiftValue({},'minimum_hours',30),2);
  assert.equal(shiftValue({},'maximum_hours',30),8);
  assert.equal(shiftValue({},'start_increment_minutes',15),15);
  assert.equal(shiftValue({minimum_hours:4},'minimum_hours',30),4);
});

import {test} from 'node:test';
import assert from 'node:assert/strict';
import {editRole, editRule} from '../src/config-model.ts';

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

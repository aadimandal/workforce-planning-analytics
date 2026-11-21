import test from 'node:test';
import assert from 'node:assert/strict';
import { editedDraft, visiblePeriods, initialFilters, paired, traces } from '../src/analysis/model.ts';

const slot = { id: 'service', period_type: 'open', start: '11:00', end: '14:00' };
const p = {
  id: 'west/2026-02-01/service',
  location: 'west',
  day: '2026-02-01',
  slot,
  policy: { stations: { till: { assumptions: { service_seconds: 100 } } } },
  provenance: { 'stations.till': 'scheduled_period' },
};
const configuration = {
  locations: {
    west: {
      schedule: [
        { ...slot, weekdays: [0], policy: { stations: { till: { name: 'Monday' } } } },
        {
          ...slot,
          weekdays: [6],
          policy: { stations: { till: { name: 'Sunday', assumptions: { service_seconds: 100 } } } },
        },
      ],
    },
  },
  measures: {},
  period_types: { open: {} },
};
const saved = { result: { resolved: { periods: [p] } }, configuration };
const edit = {
  periodId: p.id,
  collection: 'stations',
  id: 'till',
  path: ['assumptions', 'service_seconds'],
  value: 70,
};
test('revision-bound edits preserve baseline, unrelated fields and matching weekday', () => {
  const d = editedDraft(saved, null, edit);
  assert.equal(d.configuration.locations.west.schedule[0].policy.stations.till.name, 'Monday');
  assert.deepEqual(d.configuration.locations.west.schedule[1].policy.stations.till, {
    name: 'Sunday',
    assumptions: { service_seconds: 70, service_provenance: 'manager_estimate' },
  });
  assert.equal(
    configuration.locations.west.schedule[1].policy.stations.till.assumptions.service_seconds,
    100,
  );
  const next = editedDraft(
    saved,
    { ...d, impact: {}, preview: {}, proposal: 'old' },
    { ...edit, value: 60 },
  );
  assert.equal(next.preview, undefined);
  assert.equal(next.proposal, undefined);
  assert.equal(next.impact, undefined);
});
test('edits honor dated exceptions and inherited business scope', () => {
  const s = structuredClone(saved);
  s.configuration.locations.west.exceptions = {
    [p.day]: [{ ...slot, policy: { stations: { till: { assumptions: { service_seconds: 50 } } } } }],
  };
  const exception = editedDraft(s, null, edit).configuration.locations.west;
  assert.equal(exception.exceptions[p.day][0].policy.stations.till.assumptions.service_seconds, 70);
  assert.equal(exception.schedule[1].policy.stations.till.assumptions.service_seconds, 100);
  s.result.resolved.periods[0].provenance['stations.till'] = 'business';
  s.configuration.defaults = {
    stations: { till: { name: 'Shared', assumptions: { service_seconds: 44 } } },
  };
  assert.equal(editedDraft(s, null, edit).configuration.defaults.stations.till.name, 'Shared');
});
test('filters and joins keep time, location, roles and missing shifts distinct', () => {
  assert.equal(visiblePeriods(saved.result, { ...initialFilters, end: '2026-01-31' }).length, 0);
  assert.equal(
    visiblePeriods(saved.result, { ...initialFilters, type: 'open', location: 'west' }).length,
    1,
  );
  assert.deepEqual(paired([{ role: 'a', n: 2 }], [{ role: 'b', n: 1 }], ['role'], ['n']), [
    { role: 'a', baseline_n: 2, proposal_n: null },
    { role: 'b', baseline_n: null, proposal_n: 1 },
  ]);
  const plan = {
    trace: [
      { role_id: 'a', period_id: p.id, buckets: ['2026-02-01T11:00:00'] },
      { role_id: 'b', period_id: p.id },
    ],
  };
  assert.equal(traces(plan, p.id, 'a', '2026-02-01T11:00:00.000').length, 1);
  assert.equal(traces(plan, p.id, 'a', '2026-02-01T12:00:00').length, 0);
});

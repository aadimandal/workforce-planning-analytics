import React, { useState } from 'react';
import { Disclosure, Evidence, fieldNames, Facts, type ViewProps } from './evidence';
import {
  object,
  paired,
  policyOwner,
  rows,
  staffingScope,
  type EditTarget,
  type Period,
  type Row,
} from './model';
import type { Analysis } from './workspace';

export function EditPanel({ a, initial }: { a: Analysis; initial?: EditTarget }) {
  const baseline = a.saved!,
    periods = baseline.result.resolved.periods;
  const [pid, setPid] = useState(initial?.periodId ?? periods[0]?.id ?? '');
  const p = periods.find((r) => r.id === pid);
  if (!p) return <p>No scheduled periods in this run.</p>;
  return (
    <div className="edit-pane">
      <label>
        Assumption period{' '}
        <select value={p.id} onChange={(e) => setPid(e.target.value)}>
          {periods.map((r) => (
            <option key={r.id}>{r.id}</option>
          ))}
        </select>
      </label>
      <PolicyEditor key={p.id} a={a} p={p} initial={initial} />
    </div>
  );
}
function PolicyEditor({ a, p, initial }: { a: Analysis; p: Period; initial?: EditTarget }) {
  const options: EditTarget[] = [];
  for (const collection of ['stations', 'mixes', 'roles'] as const) {
    const ids =
      collection === 'roles'
        ? [
            ...new Set(
              a
                .saved!.result.plan.coverage.filter((r) => r.period_id === p.id)
                .map((r) => String(r.role_id)),
            ),
          ]
        : Object.keys(p.policy[collection] ?? {});
    ids.forEach((id) => options.push({ periodId: p.id, collection, id }));
  }
  const index = initial
    ? options.findIndex((t) => initial.collection === t.collection && initial.id === t.id)
    : -1;
  const [choice, select] = useState(Math.max(0, index));
  const target = options[choice];
  if (!target) return <p>No editable assumptions for this period.</p>;
  const record = p.policy[target.collection]?.[target.id] ?? {};
  return (
    <>
      <label>
        Assumption{' '}
        <select value={choice} onChange={(e) => select(Number(e.target.value))}>
          {options.map((t, i) => (
            <option key={i} value={i}>
              {t.collection} / {t.id}
            </option>
          ))}
        </select>
      </label>
      <p>
        Edits apply to the{' '}
        <b>
          {(p.provenance[target.collection + '.' + target.id] ?? 'location_type').replaceAll('_', ' ')}
        </b>{' '}
        policy. Validation lists affected periods in this run.
      </p>
      <Fields
        key={target.collection + '/' + target.id + '/' + (a.draft?.changes.length ?? 0)}
        a={a}
        target={target}
        record={record}
        p={p}
      />
    </>
  );
}
function Fields({ a, target, record, p }: { a: Analysis; target: EditTarget; record: Row; p: Period }) {
  const service =
    object(record.assumptions).service === 'uniform'
      ? ['uniform_min_seconds', 'uniform_max_seconds']
      : ['service_seconds'];
  const settings =
    target.collection === 'stations'
      ? [
          ...service,
          'active_servers',
          'server_candidates',
          'wait_target_seconds',
          'max_wait_exceedance',
          'observation',
        ]
      : target.collection === 'mixes'
        ? ['strength', 'method', 'prior_source']
        : ['core', 'continuity'];
  const [name, setName] = useState(settings[0]);
  return (
    <>
      <label>
        Parameter{' '}
        <select value={name} onChange={(e) => setName(e.target.value)}>
          {settings.map((s) => (
            <option value={s} key={s}>
              {s.replaceAll('_', ' ')}
            </option>
          ))}
        </select>
      </label>
      <FieldValue key={name} {...{ a, target, record, p, name }} />
    </>
  );
}
function FieldValue({
  a,
  target,
  record,
  p,
  name,
}: {
  a: Analysis;
  target: EditTarget;
  record: Row;
  p: Period;
  name: string;
}) {
  const path =
    name === 'observation'
      ? ['observations']
      : name === 'prior_source'
        ? ['prior']
        : name === 'strength'
          ? ['prior', 'strength']
          : target.collection === 'stations'
            ? ['assumptions', name]
            : [name];
  // Resolved policy carries schema defaults. Overlay edits through their actual configuration owner.
  const policy = a.draft ? policyOwner(a.draft.configuration, p, target) : undefined;
  const resolve = (r: Row) => path.reduce<unknown>((v, k) => object(v)[k], r);
  const value = resolve(policy?.[target.collection]?.[target.id] ?? {}) ?? resolve(record);
  const prior = { ...object(record.prior), ...object(value) };
  const [input, setInput] = useState(
    name === 'observation'
      ? '1'
      : name === 'prior_source'
        ? String(prior.source)
        : Array.isArray(value)
          ? value.join(', ')
          : String(value ?? (name === 'core' ? 0 : '')),
  );
  const [at, setAt] = useState(''),
    [provenance, setProvenance] = useState('staffing_record'),
    [known, setKnown] = useState(String(prior.known_on ?? ''));
  const [weights, setWeights] = useState<Record<string, number>>(
    object(prior.weights) as Record<string, number>,
  );
  const choices =
    name === 'method'
      ? a.caps?.product_mix.estimators
      : name === 'continuity'
        ? a.caps?.continuity
        : name === 'prior_source'
          ? ['historical', 'explicit', 'comparable', 'group_uniform']
          : null;
  const numeric = name !== 'server_candidates' && !choices;
  function save() {
    let next: unknown = numeric ? Number(input) : input;
    if (name === 'server_candidates') next = input.split(',').map((v) => Number(v.trim()));
    if (name === 'observation')
      next = [
        ...rows(value),
        { location: p.location, kind: 'servers', at, provenance, reliability: 1, value: Number(input) },
      ];
    if (name === 'prior_source')
      next = {
        ...prior,
        source: input,
        weights: input === 'explicit' ? weights : {},
        known_on: input === 'explicit' ? known : null,
      };
    a.edit({ ...target, path, value: next });
  }
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      {name === 'server_candidates' && (
        <p>
          Enter the server counts to simulate, separated by commas. The backend checks each count against
          the service target.
        </p>
      )}
      {name === 'active_servers' && (
        <p>
          This count provides a comparison with current staffing. Edit server candidates to change the
          counts considered for the staffing floor.
        </p>
      )}
      {['service_seconds', 'uniform_min_seconds', 'uniform_max_seconds'].includes(name) && (
        <p>A manual service-time change is recorded as a manager estimate.</p>
      )}
      {choices ? (
        <label>
          Draft value{' '}
          <select value={input} onChange={(e) => setInput(e.target.value)}>
            {choices.map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
      ) : (
        <label>
          {name === 'observation' ? 'Observed server count' : 'Draft value'}{' '}
          <input
            required
            type={numeric ? 'number' : 'text'}
            step="any"
            value={input}
            onChange={(e) => setInput(e.target.value)}
          />
        </label>
      )}
      {name === 'prior_source' && input === 'explicit' && (
        <>
          <label>
            Weights known on{' '}
            <input type="date" required value={known} onChange={(e) => setKnown(e.target.value)} />
          </label>
          {Object.keys(object(record.products)).map((id) => (
            <label key={id}>
              {id} prior weight{' '}
              <input
                type="number"
                min="0"
                max="1"
                step="any"
                value={weights[id] ?? 0}
                onChange={(e) => setWeights({ ...weights, [id]: Number(e.target.value) })}
              />
            </label>
          ))}
        </>
      )}
      {name === 'observation' && (
        <>
          <label>
            Observation time{' '}
            <input type="datetime-local" required value={at} onChange={(e) => setAt(e.target.value)} />
          </label>
          <label>
            Observation source{' '}
            <select value={provenance} onChange={(e) => setProvenance(e.target.value)}>
              {['staffing_record', 'direct_measurement', 'manager_estimate'].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
        </>
      )}
      <button type="submit">Save to draft</button>
    </form>
  );
}
export function Review({
  a,
  editor,
  onEditor,
}: {
  a: Analysis;
  editor: EditTarget | 'open' | null;
  onEditor: (v: EditTarget | 'open' | null) => void;
}) {
  const draft = a.draft;
  return (
    <section className="review">
      <h2>Policy review</h2>
      <button disabled={a.approved !== null} onClick={() => onEditor(editor ? null : 'open')}>
        {editor ? 'Close editor' : 'Edit draft'}
      </button>
      {editor && (
        <EditPanel key={JSON.stringify(editor)} a={a} initial={editor === 'open' ? undefined : editor} />
      )}
      {draft && (
        <>
          <h3>Proposed changes</h3>
          <Evidence
            title="Draft edits"
            data={draft.changes.map((c) => ({
              period: c.periodId,
              policy: c.collection + '/' + c.id,
              field: c.path.join('.'),
              value: c.value,
            }))}
            columns={['period', 'policy', 'field', 'value']}
          />
          <button onClick={a.validate}>Validate draft</button>{' '}
          <button disabled={!draft.impact} onClick={a.preview}>
            Preview proposed plan
          </button>{' '}
          <button
            onClick={() => {
              a.discard();
              onEditor(null);
            }}
          >
            Discard draft
          </button>
          {draft.impact && (
            <details open>
              <summary>Validation impact</summary>
              <Facts
                data={{
                  affected_dates: draft.impact.affected_dates,
                  affected_roles: draft.impact.affected_roles,
                  affected_periods: draft.impact.affected_periods,
                  warnings: draft.impact.warnings,
                }}
              />
            </details>
          )}
        </>
      )}
    </section>
  );
}
export function Comparison({ a, periods }: Pick<ViewProps, 'a' | 'periods'>) {
  const b = a.saved!.result,
    d = a.draft?.preview;
  if (!d) return null;
  const ids = new Set(periods.map((p) => p.id)),
    scope = (r: Row) => ids.has(String(r.period_id));
  const m = a.filters.measure,
    measure = (r: Row) => !m || r.measure_id === m;
  const table = (title: string, before: Row[], after: Row[], keys: string[], fields: string[]) => {
    return (
      <Disclosure title={title}>
        {() => (
          <Evidence
            title={title}
            data={paired(before, after, keys, fields)}
            columns={[...keys, ...fields.flatMap((k) => ['baseline_' + k, 'proposal_' + k])]}
          />
        )}
      </Disclosure>
    );
  };
  const baselineRole = staffingScope(b, b.plan, ids, m).includes;
  const proposedRole = staffingScope(d, d.plan, ids, m).includes;
  function services(run: typeof b) {
    return Object.entries(run.plan.queue_validation)
      .filter(
        ([key]) =>
          run.queue_recommendations[key].period_ids.some((id) => ids.has(id)) &&
          (!m || run.queue_recommendations[key].measure === m),
      )
      .map(([station, r]) => ({ station, ...r }));
  }
  const leaves = (run: typeof b) =>
    run.product_mix.flatMap((mix) =>
      mix.forecast
        .filter(
          (r) =>
            scope(r) &&
            (!m ||
              mix.output_products[m]?.includes(r.product!) ||
              run.resolved.periods.some(
                (p) => p.id === r.period_id && p.policy.mixes?.[mix.id]?.parent === m,
              )),
        )
        .map((r) => ({ ...r, hierarchy: mix.id })),
    );
  return (
    <section aria-label="Policy comparison">
      <h2>Baseline and proposed plan</h2>
      <Evidence
        title="Whole-run outcomes"
        data={[
          { policy: 'Baseline', ...b.plan },
          { policy: 'Proposal', ...d.plan },
        ]}
        columns={fieldNames(
          'policy paid_hours labor_cost weighted_shortage status service_target_status',
        )}
      />
      {table(
        'Compare demand forecasts',
        b.demand.filter((r) => scope(r) && measure(r)),
        d.demand.filter((r) => scope(r) && measure(r)),
        fieldNames('period_id bucket_start measure_id'),
        ['prediction'],
      )}
      {table(
        'Compare product allocations',
        leaves(b),
        leaves(d),
        fieldNames('hierarchy period_id bucket_start product'),
        ['point', 'share'],
      )}
      {table(
        'Compare staffing requirements',
        b.plan.coverage.filter(baselineRole),
        d.plan.coverage.filter(proposedRole),
        fieldNames('period_id bucket_start role_id'),
        ['required_headcount', 'scheduled_headcount', 'shortage_headcount'],
      )}
      {table(
        'Compare optimized shifts',
        b.plan.shifts.filter(baselineRole),
        d.plan.shifts.filter(proposedRole),
        fieldNames('period_id shift_start shift_end role_id'),
        ['headcount', 'estimated_labor_cost'],
      )}
      {table(
        'Compare service levels',
        services(b),
        services(d),
        ['station'],
        ['mean_wait_started_seconds', 'target_met'],
      )}
      <p>Approval updates the active workspace configuration from revision {b.revision}.</p>
      <button onClick={a.approve}>Approve and apply proposal</button>
    </section>
  );
}

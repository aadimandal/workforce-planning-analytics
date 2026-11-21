import React, { useState } from 'react';
import {
  format,
  rows,
  type Period,
  type Plan,
  type Row,
  type Selection,
  type Run,
  traces,
} from './model';
import type { Analysis } from './workspace';

export const caption = (key: string) => key.replaceAll('_', ' ');
export const fieldNames = (s: string) => s.split(' ');
function NestedFacts({ value }: { value: object }) {
  const [open, setOpen] = useState(false),
    [page, setPage] = useState(0);
  const entries = Object.entries(value),
    size = 20;
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{entries.length} fields or entries</summary>
      {open && (
        <>
          <Facts data={Object.fromEntries(entries.slice(page * size, (page + 1) * size))} />
          {entries.length > size && (
            <div className="pager">
              <button disabled={!page} onClick={() => setPage(page - 1)}>
                Previous entries
              </button>
              <span>
                {page + 1} / {Math.ceil(entries.length / size)}
              </span>
              <button disabled={(page + 1) * size >= entries.length} onClick={() => setPage(page + 1)}>
                Next entries
              </button>
            </div>
          )}
        </>
      )}
    </details>
  );
}
export function Facts({ data }: { data: Row }) {
  return (
    <dl className="analysis-facts">
      {Object.entries(data).map(([k, v]) => (
        <React.Fragment key={k}>
          <dt>{caption(k)}</dt>
          <dd>{typeof v === 'object' && v !== null ? <NestedFacts value={v} /> : format(v)}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}
type TableProps = {
  title: string;
  data: Row[];
  columns: string[];
  onSelect?: (row: Row) => void;
  series?: string[];
};
export function Disclosure({ title, children }: { title: string; children: () => React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{title}</summary>
      {open && children()}
    </details>
  );
}
export function Evidence({ title, data, columns, onSelect, series = [] }: TableProps) {
  const [page, setPage] = useState(0);
  const size = 12,
    last = Math.max(0, Math.ceil(data.length / size) - 1),
    current = Math.min(page, last);
  const slice = data.slice(current * size, (current + 1) * size);
  const scale = Math.max(1, ...slice.flatMap((r) => series.map((k) => Math.abs(Number(r[k]) || 0))));
  const shown = columns.filter((k) => slice.some((r) => r[k] !== undefined));
  return (
    <div className="evidence">
      <h3>{title}</h3>
      {!data.length ? (
        <p>No matching records.</p>
      ) : (
        <>
          {series.length > 0 && (
            <div className="series">
              <small>
                {series.map((key, i) => (
                  <span key={key} className={'legend series-' + i}>
                    {caption(key)}
                  </span>
                ))}{' '}
                · {current * size + 1}–{current * size + slice.length}
              </small>
              <div className="bars">
                {slice.map((r, i) => {
                  const label =
                    format(
                      r.bucket_start ?? r.start ?? r.date ?? r.time ?? r.product ?? r.rate ?? i + 1,
                    ) +
                    ' · ' +
                    series.map((k) => caption(k) + ' ' + format(r[k])).join(', ');
                  const bars = series.map((k, j) => (
                    <i
                      key={k}
                      className={'series-' + j}
                      style={{ height: Math.max(2, (70 * Math.abs(Number(r[k]) || 0)) / scale) }}
                    />
                  ));
                  return onSelect ? (
                    <button
                      key={i}
                      type="button"
                      title={label}
                      aria-label={title + ' chart ' + label}
                      onClick={() => onSelect(r)}
                    >
                      {bars}
                    </button>
                  ) : (
                    <span key={i} title={label}>
                      {bars}
                    </span>
                  );
                })}
              </div>
            </div>
          )}
          <div className="table">
            <table aria-label={title}>
              <thead>
                <tr>
                  {onSelect && <th>Details</th>}
                  {shown.map((k) => (
                    <th key={k}>{caption(k)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {slice.map((r, i) => (
                  <tr key={i}>
                    {onSelect && (
                      <td>
                        <button
                          onClick={() => onSelect(r)}
                          aria-label={'Inspect ' + title + ' row ' + (current * size + i + 1)}
                        >
                          Inspect
                        </button>
                      </td>
                    )}
                    {shown.map((k) => (
                      <td key={k}>{format(r[k])}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="pager">
            <span>{data.length} records</span>
            {last > 0 && (
              <>
                <button
                  aria-label={'Previous ' + title + ' page'}
                  disabled={!current}
                  onClick={() => setPage(current - 1)}
                >
                  Previous
                </button>
                <span>
                  {current + 1} / {last + 1}
                </span>
                <button
                  aria-label={'Next ' + title + ' page'}
                  disabled={current === last}
                  onClick={() => setPage(current + 1)}
                >
                  Next
                </button>
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}
export function related(plan: Plan, r: Row) {
  return traces(plan, String(r.period_id), r.role_id ? String(r.role_id) : undefined, r.bucket_start);
}
export type ViewProps = { a: Analysis; run: Run; plan: Plan; periods: Period[] };
export function inspect(a: Analysis, kind: string, row: Row, extra: Partial<Selection> = {}) {
  a.select({
    kind,
    label: String(
      row.product ??
        row.station ??
        row.rule_id ??
        row.role_id ??
        row.measure_id ??
        row.date ??
        row.start ??
        row.period_id ??
        kind,
    ),
    periodId: typeof row.period_id === 'string' ? row.period_id : undefined,
    row,
    ...extra,
  });
}
export function Inspector({
  a,
  run,
  plan,
  onEdit,
}: {
  a: Analysis;
  run: Run;
  plan: Plan;
  onEdit: (s: Selection) => void;
}) {
  const s = a.selection;
  if (!s) return null;
  const p = run.resolved.periods.find((p) => p.id === s.periodId);
  const evidence = s.evidence ?? (p ? related(plan, s.row) : []);
  const inputs = evidence.flatMap((t) => rows(t.inputs));
  const queues = Object.values(run.queue_recommendations).filter(
    (q) => p && q.period_ids.includes(p.id) && (q.role === s.row.role_id || q.station === s.row.station),
  );
  const allocations = run.product_mix.filter(
    (m) =>
      p &&
      p.id in m.provenance &&
      (String(s.row.measure_id) in m.output_products ||
        m.trace.some((t) => t.period_id === p.id && t.parent === s.row.measure_id)),
  );
  const chooseSource = (r: Row) => {
    const source = String(r.source_period);
    a.filter('location', '');
    a.filter('type', '');
    a.filter('start', '');
    a.filter('end', '');
    a.filter('period', source);
    a.filter('measure', String(r.measure));
    a.navigate('Demand Forecasts');
  };
  return (
    <aside className="inspector" aria-label="Result inspector">
      <div className="inspector-title">
        <b>Result inspector</b>
        <button onClick={() => a.select(null)} aria-label="Close result inspector">
          ×
        </button>
      </div>
      <h3>
        {s.kind} · {s.label}
      </h3>
      <p>
        {p
          ? p.location + ' · ' + p.day + ' · ' + p.slot.start + '–' + p.slot.end
          : (s.periodId ?? 'Scope shown in the evidence below')}
      </p>
      <p>
        {a.filters.scenario === 'proposal' ? 'Proposal' : 'Run'} {run.id.slice(0, 8)} · configuration
        revision {run.revision} · {run.origin} · {plan.status}
      </p>
      {s.limitations?.map((w) => (
        <p className="analysis-warning" key={w}>
          {w}
        </p>
      ))}
      <Facts data={s.row} />
      {p && (
        <details>
          <summary>Effective assumptions and configuration sources</summary>
          <Facts data={{ provenance: p.provenance, policy: p.policy }} />
        </details>
      )}
      {evidence.length > 0 && (
        <details open>
          <summary>Calculation evidence ({evidence.length})</summary>
          {evidence.map((r, i) => (
            <Facts key={i} data={r} />
          ))}
        </details>
      )}
      {inputs.map((r, i) => (
        <button key={i} onClick={() => chooseSource(r)}>
          Inspect {String(r.measure)} demand · {String(r.source_period)}
        </button>
      ))}
      {queues.map((q) => (
        <button
          key={q.station}
          onClick={() => {
            a.filter('period', p!.id);
            a.filter('measure', q.measure);
            a.navigate('Queue Analysis', q.station);
          }}
        >
          Review {q.station} queue evidence
        </button>
      ))}
      {allocations.map((m) => (
        <button
          key={m.id}
          onClick={() => {
            a.filter('period', p!.id);
            a.filter('measure', String(s.row.measure_id));
            a.navigate('Product Mix', m.id);
          }}
        >
          Review {m.id} product allocation
        </button>
      ))}
      {s.target && (
        <button disabled={a.approved !== null} onClick={() => onEdit(s)}>
          Edit this assumption
        </button>
      )}
    </aside>
  );
}

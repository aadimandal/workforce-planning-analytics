import React, { useEffect, useRef, useState } from 'react';
import {
  sections,
  format,
  planFor,
  staffingScope,
  visiblePeriods,
  type EditTarget,
  type Row,
} from './model';
import { useAnalysis, type Analysis } from './workspace';
import { Evidence, fieldNames, inspect, Inspector, related, type ViewProps } from './evidence';
import { ProductView } from './product';
import { QueueView } from './queue';
import { Comparison, Review } from './draft';
import { ReviewContext, reviewContext } from './context';
import './explorer.css';

export function ResultsExplorer({ base, workspace, onAsk }: {
  base: string; workspace: string; onAsk: (workspaceId: string, runId: string) => void;
}) {
  const params = new URLSearchParams(location.search),
    linked = params.get('workspace') ?? '';
  const [input, setInput] = useState(linked || workspace),
    [editor, setEditor] = useState<EditTarget | 'open' | null>(null);
  const a = useAnalysis(base),
    started = useRef(false),
    review = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!started.current && (linked || workspace)) {
      started.current = true;
      setInput(linked || workspace);
      void a.open(linked || workspace, linked ? (params.get('preview') ?? undefined) : undefined);
    }
  }, [workspace, linked]);
  useEffect(() => {
    setEditor(null);
  }, [a.saved]);
  const baseline = a.saved?.result,
    run = a.filters.scenario === 'proposal' && a.draft?.preview ? a.draft.preview : baseline;
  const periods = run ? visiblePeriods(run, a.filters) : [];
  const open = (w: string, id?: string) => {
    void a.open(w, id);
  };
  return (
    <ReviewContext.Provider value={reviewContext(a)}>
      <div className="analysis">
        <fieldset disabled={!!a.busy} className="analysis-controls">
          <section>
            <div className="run-picker">
              <label>
                Operational workspace{' '}
                <input
                  value={input}
                  placeholder="Workspace ID"
                  onChange={(e) => setInput(e.target.value)}
                />
              </label>
              <button disabled={!input.trim() || !!a.draft} onClick={() => open(input.trim())}>
                Open completed runs
              </button>
              {a.list.length > 0 && (
                <label>
                  Completed run{' '}
                  <select
                    disabled={!!a.draft}
                    value={baseline?.id ?? ''}
                    onChange={(e) => open(a.workspace, e.target.value)}
                  >
                    {a.list.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.start} – {r.end} · {r.origin} · rev {r.revision} · {r.id.slice(0, 8)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
            {!baseline && (
              <p>
                Enter the workspace ID from an operational planning run. Single-measure plans are
                available under Results.
              </p>
            )}
            {baseline && (
              <p>
                Workspace {a.workspace} ·{' '}
                <a href={'?' + new URLSearchParams({ workspace: a.workspace, preview: baseline.id })}>
                  Link to this baseline run
                </a>{' '}
                ·{' '}
                <a
                  href={
                    base +
                    '/api/operations/v1' +
                    a.path +
                    '/previews/' +
                    run!.id +
                    '/workbook' +
                    (a.filters.scenario in run!.comparisons
                      ? '?scenario=' + encodeURIComponent(a.filters.scenario)
                      : '')
                  }
                >
                  Download selected workbook
                </a>{' · '}
                <button className="link" onClick={() => onAsk(a.workspace, planFor(run!, a.filters.scenario).run_id ?? run!.id)}>
                  Ask about this run
                </button>
              </p>
            )}
          </section>
          {a.error && (
            <div role="alert" className="error">
              {a.error}
              {a.saved && a.error.startsWith('Revision conflict.') && (
                <p>
                  <button onClick={a.recover}>Reload active policy and discard old edits</button>
                </p>
              )}
            </div>
          )}
          {(a.busy || a.notice) && <p role="status">{a.busy ? a.busy + '…' : a.notice}</p>}
          {a.approved !== null && (
            <p role="status">
              Revision {a.approved} was approved.{' '}
              <button onClick={a.retryRefresh}>Refresh approved plan</button>
            </p>
          )}
          {run && baseline && (
            <>
              <div className="analysis-sections" aria-label="Analysis views">
                {sections.map((s) => (
                  <button aria-pressed={a.section === s} key={s} onClick={() => a.navigate(s)}>
                    {s}
                  </button>
                ))}
              </div>
              <Filters a={a} />
              <div className={a.selection ? 'analysis-body with-inspector' : 'analysis-body'}>
                <section className="analysis-view">
                  <h2>{a.section}</h2>
                  <View
                    key={a.section + a.focus + run.id + JSON.stringify(a.filters)}
                    a={a}
                    run={run}
                    periods={periods}
                    plan={planFor(run, a.filters.scenario)}
                  />
                </section>
                <Inspector
                  a={a}
                  run={run}
                  plan={planFor(run, a.filters.scenario)}
                  onEdit={(s) => {
                    setEditor(s.target!);
                    review.current?.scrollIntoView({ block: 'start', behavior: 'instant' });
                  }}
                />
              </div>
              <div ref={review}>
                <Review a={a} editor={editor} onEditor={setEditor} />
              </div>
              <Comparison a={a} periods={periods} />
            </>
          )}
        </fieldset>
      </div>
    </ReviewContext.Provider>
  );
}
function Filters({ a }: { a: Analysis }) {
  const run = a.saved!.result,
    f = a.filters,
    ps = run.resolved.periods;
  const select = (label: string, key: 'location' | 'period' | 'type' | 'measure', options: string[]) => (
    <label>
      {label}
      <select value={f[key]} onChange={(e) => a.filter(key, e.target.value)}>
        <option value="">All</option>
        {[...new Set(options)].map((v) => (
          <option key={v}>{v}</option>
        ))}
      </select>
    </label>
  );
  return (
    <div className="filter-strip">
      {select(
        'Location',
        'location',
        ps.map((p) => p.location),
      )}
      <label>
        From date
        <input
          type="date"
          value={f.start}
          max={f.end || undefined}
          onChange={(e) => a.filter('start', e.target.value)}
        />
      </label>
      <label>
        Through date
        <input
          type="date"
          min={f.start || undefined}
          value={f.end}
          onChange={(e) => a.filter('end', e.target.value)}
        />
      </label>
      {select(
        'Period type',
        'type',
        ps.map((p) => p.slot.period_type),
      )}
      {select(
        'Operating period',
        'period',
        visiblePeriods(run, { ...f, period: '' }).map((p) => p.id),
      )}
      {select('Demand measure', 'measure', Object.keys(a.saved!.configuration.measures))}
      <label>
        Scenario
        <select value={f.scenario} onChange={(e) => a.filter('scenario', e.target.value)}>
          <option value="baseline">Baseline</option>
          {Object.keys(run.comparisons).map((k) => (
            <option key={k} value={k}>
              {k.replaceAll('_', ' ')}
            </option>
          ))}
          {a.draft?.preview && <option value="proposal">Proposed plan</option>}
        </select>
      </label>
    </div>
  );
}
function View(props: ViewProps) {
  const { a, run, plan, periods } = props,
    ids = new Set(periods.map((p) => p.id)),
    m = a.filters.measure;
  const scope = (r: Row) => ids.has(String(r.period_id)),
    demand = run.demand.filter((r) => scope(r) && (!m || r.measure_id === m));
  const { traces, includes: roleScope } = staffingScope(run, plan, ids, m);
  const coverage = plan.coverage.filter(roleScope),
    shifts = plan.shifts.filter(roleScope);
  const service = Object.entries(plan.queue_validation)
    .filter(([k]) => {
      const q = run.queue_recommendations[k];
      return q?.period_ids.some((id) => ids.has(id)) && (!m || q.measure === m);
    })
    .map(([key, r]) => ({
      ...r,
      period_id: run.queue_recommendations[key].period_ids.find((id) => ids.has(id)),
      station: run.queue_recommendations[key].station,
    }));
  const inspectRole = (kind: string, r: Row) =>
    inspect(a, kind, r, {
      evidence: related(plan, r),
      target: { periodId: String(r.period_id), collection: 'roles', id: String(r.role_id) },
    });
  const serviceTable = (
    <Evidence
      title="Post-optimization service levels"
      data={service}
      columns={fieldNames(
        'period_id station servers mean_wait_started_seconds wait_exceedance_upper congestion_minutes target_met',
      )}
      onSelect={(r) =>
        inspect(a, 'Scheduled service-level check', r, {
          target: { periodId: String(r.period_id), collection: 'stations', id: String(r.station) },
        })
      }
    />
  );
  const score = run.scorecard.filter(
    (r) =>
      (!m || r.measure_id === m) &&
      (!a.filters.type || r.partition === 'pooled' || r.partition === a.filters.type),
  );
  switch (a.section) {
    case 'Overview':
      return (
        <>
          <p>
            {run.origin} demand · revision {run.revision} · {periods.length} matching periods
          </p>
          <div className="analysis-kpis">
            {[
              ['Paid hours', format(plan.paid_hours)],
              ['Labor cost', '$' + format(plan.labor_cost)],
              ['Weighted shortage', format(plan.weighted_shortage)],
              ['Service target', format(plan.service_target_status)],
            ].map(([label, value]) => (
              <div key={label}>
                <small>{label}</small>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
          <p>Totals cover the whole selected scenario.</p>
          <Evidence
            title="Operating periods"
            data={periods.map((p) => ({
              period_id: p.id,
              period_type: p.slot.period_type,
              start: p.slot.start,
              end: p.slot.end,
              policy_sources: p.provenance,
            }))}
            columns={fieldNames('period_id period_type start end')}
            onSelect={(r) => inspect(a, 'Operating period', r)}
          />
        </>
      );
    case 'Product Mix':
      return <ProductView {...props} />;
    case 'Queue Analysis':
      return <QueueView {...props} />;
    case 'Demand Forecasts':
      return (
        <>
          <Evidence
            title="Demand by planning bucket"
            data={demand}
            series={['prediction']}
            columns={fieldNames(
              'period_id bucket_start measure_id prediction point_prediction model_name confidence_label',
            )}
            onSelect={(r) =>
              inspect(a, 'Demand estimate', r, {
                evidence: [
                  a.saved!.configuration.measures[String(r.measure_id)],
                  ...score.filter((s) => s.measure_id === r.measure_id && s.selected),
                ].filter(Boolean),
              })
            }
          />
        </>
      );
    case 'Staffing Requirements':
      return (
        <>
          <Evidence
            title="Required and scheduled slots"
            data={coverage}
            series={['required_headcount', 'scheduled_headcount']}
            columns={fieldNames(
              'period_id bucket_start role_id core variable required_headcount scheduled_headcount shortage_headcount',
            )}
            onSelect={(r) => inspectRole('Role requirement', r)}
          />
          <Evidence
            title="Direct and cross-period calculations"
            data={traces}
            columns={fieldNames(
              'period_id role_id rule_id origin policy_source source_workload minimum risk_basis',
            )}
            onSelect={(r) => inspect(a, 'Requirement calculation', r, { evidence: [r] })}
          />
          <Evidence
            title="Full-period commitments"
            data={plan.continuity.filter(roleScope)}
            columns={fieldNames('period_id role_id policy full_slots required shortage')}
            onSelect={(r) => inspectRole('Continuity', r)}
          />
          <Evidence
            title="Fixed coverage windows"
            data={plan.fixed_coverage.filter(scope)}
            columns={fieldNames(
              'period_id bucket_start required_headcount scheduled_headcount shortage_headcount',
            )}
            onSelect={(r) => inspect(a, 'Fixed coverage', r)}
          />
        </>
      );
    case 'Optimized Shifts':
      return (
        <>
          <p>Each slot is an anonymous role assignment. Paid hours on a shift row are per slot.</p>
          <Evidence
            title="Optimized role shifts"
            data={shifts}
            series={['headcount']}
            columns={fieldNames(
              'period_id role_id shift_start shift_end headcount paid_hours estimated_labor_cost',
            )}
            onSelect={(r) => inspectRole('Optimized shift', r)}
          />
        </>
      );
    case 'Costs and Service Levels':
      return (
        <>
          <p>
            Whole scenario · labor cost ${format(plan.labor_cost)} · {format(plan.paid_hours)} paid hours
            · weighted shortage {format(plan.weighted_shortage)}
          </p>
          {serviceTable}
          <Evidence
            title="Coverage shortages"
            data={coverage.filter((r) => Number(r.shortage_headcount) > 0)}
            columns={fieldNames(
              'period_id bucket_start role_id required_headcount scheduled_headcount shortage_headcount',
            )}
            onSelect={(r) => inspectRole('Coverage shortage', r)}
          />
        </>
      );
    case 'Validation and Model Diagnostics':
      return (
        <>
          <Evidence
            title="Model scorecard"
            data={score}
            columns={fieldNames('measure_id partition model_name selected observations mae wape')}
            onSelect={(r) => inspect(a, 'Forecast model evaluation', r)}
          />
          <Evidence
            title="Run warnings"
            data={[
              ...run.warnings,
              ...plan.warnings,
              ...run.product_mix.flatMap((mix) =>
                mix.warnings.map((code) => ({ code, hierarchy: mix.id })),
              ),
            ]}
            columns={fieldNames('code hierarchy period role measure model reason station_scope')}
            onSelect={(r) => inspect(a, 'Validation warning', r)}
          />
          {serviceTable}
        </>
      );
  }
}

import React, { useEffect, useState } from 'react';
import { Evidence, Facts, fieldNames, inspect, type ViewProps } from './evidence';
import { format, type Capacity, type Period, type Row, type Station, type Timing } from './model';
import { request } from './workspace';

function CompletionTimeline({ events, onSelect }: { events: Row[]; onSelect: (r: Row) => void }) {
  if (!events.length) return null;
  const start = Date.parse(String(events[0].time)),
    end = Date.parse(String(events.at(-1)!.time));
  const count = Math.min(64, events.length);
  const samples = Array.from(
    { length: count },
    (_, i) => events[Math.round((i * (events.length - 1)) / Math.max(1, count - 1))],
  );
  return (
    <figure className="completion-plot">
      <figcaption>
        Completion times · {count} of {events.length} marks
      </figcaption>
      <div>
        {samples.map((r, i) => (
          <button
            key={i}
            type="button"
            style={{
              left: (100 * (Date.parse(String(r.time)) - start)) / Math.max(1, end - start) + '%',
            }}
            title={String(r.time)}
            aria-label={'Inspect completion at ' + r.time}
            onClick={() => onSelect(r)}
          />
        ))}
      </div>
      <small>
        {String(events[0].time).slice(11)}
        <span>{String(events.at(-1)!.time).slice(11)}</span>
      </small>
    </figure>
  );
}
export function QueueView(props: ViewProps) {
  const { a, run, periods, plan } = props,
    [chosen, choose] = useState('');
  const stations = Object.entries(run.queue_recommendations).filter(
    ([, q]) =>
      q.period_ids.some((id) => periods.some((p) => p.id === id)) &&
      (!a.filters.measure || q.measure === a.filters.measure),
  );
  const entry =
    stations.find(([id]) => id === chosen) ??
    stations.find(([, q]) => q.station === a.focus) ??
    stations[0];
  if (!entry) return <p>No service stations for these filters.</p>;
  const [key, q] = entry,
    p = periods.find((p) => q.period_ids.includes(p.id))!;
  const target = { periodId: p.id, collection: 'stations' as const, id: q.station };
  const chooseResult = (kind: string, r: Row) =>
    inspect(
      a,
      kind,
      { period_id: p.id, station: q.station, ...r },
      {
        target,
        evidence: [
          { assumptions: q.assumptions, provenance: q.provenance, arrival_basis: q.arrival_basis },
        ],
      },
    );
  return (
    <>
      <label>
        Service station{' '}
        <select
          value={key}
          onChange={(e) => {
            choose(e.target.value);
            a.select(null);
          }}
        >
          {stations.map(([id]) => (
            <option key={id}>{id}</option>
          ))}
        </select>
      </label>
      <p className="analysis-warning">
        Receipts record completions. Historical arrivals, waits and staffing need separate evidence.
      </p>
      <h3>Forward simulation</h3>
      <p>
        {String(q.interpretation)}. Compiled floor {format(q.compiled_capacity)} · candidate target{' '}
        {q.candidate_target_met ? 'met' : 'missed'}.
      </p>
      <button onClick={() => chooseResult('Station assumptions', q.assumptions)}>
        Inspect station assumptions
      </button>
      <Evidence
        title="Candidate server counts"
        data={Object.entries(q.capacities).map(([servers, r]) => ({ servers, ...r }))}
        columns={fieldNames(
          'servers mean_wait_started_seconds mean_queue utilization congestion_minutes target_met',
        )}
        series={['mean_wait_started_seconds']}
        onSelect={(r) => chooseResult('Capacity simulation', r)}
      />
      <Evidence
        title="Optimized schedule service check"
        data={plan.queue_validation[key] ? [plan.queue_validation[key]] : []}
        columns={fieldNames(
          'servers served mean_wait_started_seconds wait_exceedance_upper remaining_waiting target_met',
        )}
        onSelect={(r) => chooseResult('Scheduled service level', r)}
      />
      <HistoricalTiming
        key={[run.id, key, p.location, p.slot.period_type].join('/')}
        {...props}
        station={q}
        period={p}
      />
    </>
  );
}
function HistoricalTiming({
  a,
  run,
  station,
  period,
}: ViewProps & { station: Station; period: Period }) {
  const source = a.saved!.source,
    observations = source?.observations.filter((o) => o.location === period.location) ?? [];
  const [start, setStart] = useState(observations.map((o) => o.start).sort()[0] ?? ''),
    [end, setEnd] = useState(
      observations
        .map((o) => o.end)
        .sort()
        .at(-1) ?? '',
    );
  const [range, setRange] = useState({ start, end }),
    [timing, setTiming] = useState<Timing | null>(null),
    [error, setError] = useState('');
  const [chosenDay, setDay] = useState('');
  useEffect(() => {
    setTiming(null);
    setError('');
    setDay('');
    if (!source || !range.start || !range.end) return;
    const ctrl = new AbortController();
    const query = new URLSearchParams({ station_id: station.station, ...range });
    request<Timing>(a.base, a.path + '/previews/' + run.id + '/timing?' + query, undefined, ctrl.signal)
      .then((t) => {
        if (!ctrl.signal.aborted) setTiming(t);
      })
      .catch((e) => {
        if (!ctrl.signal.aborted) setError(e.message);
      });
    return () => ctrl.abort();
  }, [source, range, run.id, a.base, a.path, station.station]);
  if (!observations.length)
    return <p>This preview has no prepared transaction source for this location.</p>;
  const days =
    timing?.observed.periods.filter(
      (d) =>
        d.location === period.location &&
        d.period_type === period.slot.period_type &&
        d.period_id.split('/').at(-1) === period.slot.id,
    ) ?? [];
  const obs =
    days.find((d) => d.period_id === chosenDay) ?? days.find((d) => d.bursts.length) ?? days[0];
  const capacities =
    timing?.derived_capacity.filter(
      (c) => c.location === period.location && c.period_type === period.slot.period_type,
    ) ?? [];
  const limits = timing?.warnings ?? [];
  function evidence(kind: string, r: Row, c?: Capacity) {
    inspect(a, kind, r, {
      periodId: c ? undefined : obs?.period_id,
      limitations: c ? [String(c.identification), ...limits] : limits,
      evidence: c
        ? [
            {
              location: c.location,
              period_type: c.period_type,
              context: c.mix_context,
              competing_explanations: c.competing_explanations,
            },
          ]
        : obs
          ? [
              {
                historical_period: obs.period_id,
                provenance: obs.provenance,
                coverage: obs.coverage,
                detector: obs.parameters,
              },
            ]
          : [],
    });
  }
  return (
    <>
      <h3>Historical transaction evidence</h3>
      <div className="filter-strip">
        <label>
          Evidence from <input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
        </label>
        <label>
          Evidence through <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
        </label>
        <button
          disabled={!start || !end || start > end}
          onClick={() => {
            setRange({ start, end });
            a.select(null);
          }}
        >
          Load evidence range
        </button>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : !timing ? (
        <p role="status">Loading transaction evidence…</p>
      ) : (
        <>
          <p>
            File-wide timestamp checks · {timing.observed.missing_timestamps} missing ·{' '}
            {timing.observed.invalid_timestamps} invalid
          </p>
          {limits.map((w) => (
            <p className="analysis-warning" key={w}>
              {w.replaceAll('_', ' ')}
            </p>
          ))}
          {obs && (
            <>
              <label>
                Observed day{' '}
                <select
                  value={obs.period_id}
                  onChange={(e) => {
                    setDay(e.target.value);
                    a.select(null);
                  }}
                >
                  {days.map((d) => (
                    <option key={d.period_id} value={d.period_id}>
                      {d.period_id} · {d.bursts.length} bursts
                    </option>
                  ))}
                </select>
              </label>
              <p>
                {format(obs.counts)} completions · {format(obs.duplicate_times)} tied timestamps ·{' '}
                {format(obs.coverage)}
              </p>
              <Evidence
                title="Throughput bursts"
                data={obs.bursts}
                columns={fieldNames('start end count rate_per_hour baseline_rate')}
                series={['rate_per_hour']}
                onSelect={(r) => evidence('Observed burst', r)}
              />
              <details>
                <summary>Completion timeline and gaps</summary>
                <CompletionTimeline events={obs.timeline} onSelect={(r) => evidence('Completion', r)} />
                <Evidence
                  title="Transaction completions"
                  data={obs.timeline}
                  columns={fieldNames('time lines types groups full_sequence_gap_seconds')}
                  series={['full_sequence_gap_seconds']}
                  onSelect={(r) => evidence('Completion', r)}
                />
                <Evidence
                  title="Inter-completion gaps"
                  data={obs.station_gaps.histogram ?? []}
                  columns={fieldNames('from_seconds to_seconds count')}
                  series={['count']}
                  onSelect={(r) => evidence('Observed gap interval', r)}
                />
              </details>
            </>
          )}
          {!days.length && <p>No observed days match the selected operating period.</p>}
          {capacities.map((c, i) => (
            <div key={i}>
              <h3>Capacity evidence · {format(c.mix_context)}</h3>
              <p className="analysis-warning">{String(c.identification)}</p>
              <Evidence
                title="Candidate throughput plateaus"
                data={c.plateaus}
                columns={fieldNames('rate days dates')}
                series={['rate']}
                onSelect={(r) =>
                  inspect(a, 'Candidate plateau', r, {
                    limitations: [String(c.identification)],
                    evidence: c.daily.filter((d) => (r.dates as string[]).includes(String(d.date))),
                  })
                }
              />
              <Evidence
                title="Daily sustained throughput"
                data={c.daily}
                series={['rate']}
                columns={fieldNames('date rate windows')}
                onSelect={(r) => {
                  const day = days.find((d) => d.period_id.split('/')[1] === r.date);
                  if (day) setDay(day.period_id);
                  evidence('Observed daily throughput', r, c);
                }}
              />
              <Evidence
                title="Conditional service-time estimates"
                data={c.conditional_capacity_hypotheses}
                columns={fieldNames(
                  'per_server_rate conditional_service_seconds candidate_servers penalized_loss',
                )}
                onSelect={(r) => evidence('Conditional capacity hypothesis', r, c)}
              />
              <details>
                <summary>Staffing observations and competing explanations</summary>
                <Facts
                  data={{
                    observations: c.observations,
                    competing_explanations: c.competing_explanations,
                    warnings: c.warnings,
                  }}
                />
              </details>
            </div>
          ))}
        </>
      )}
    </>
  );
}

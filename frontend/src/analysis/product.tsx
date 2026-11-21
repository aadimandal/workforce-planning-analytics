import React, { useState } from 'react';
import { Disclosure, Evidence, fieldNames, inspect, type ViewProps } from './evidence';
import { object, rows, type Mix, type Row } from './model';

export function ProductView(props: ViewProps) {
  const { run, periods, a } = props,
    [chosen, choose] = useState('');
  const visible = new Set(periods.map((p) => p.id));
  const reports = run.product_mix
    .map((mix, index) => ({ mix, index }))
    .filter(({ mix }) =>
      mix.trace.some(
        (t) =>
          visible.has(String(t.period_id)) &&
          (!a.filters.measure ||
            t.parent === a.filters.measure ||
            (
              (periods.find((p) => p.id === t.period_id)?.policy.mixes?.[mix.id]?.outputs as
                | string[]
                | undefined) ?? []
            ).includes(a.filters.measure)),
      ),
    );
  const current =
    reports.find((r) => String(r.index) === chosen) ??
    reports.find((r) => r.mix.id === a.focus) ??
    reports[0];
  if (!current) return <p>No product allocation for the selected periods and measure.</p>;
  return (
    <>
      <label>
        Product hierarchy{' '}
        <select
          value={current.index}
          onChange={(e) => {
            choose(e.target.value);
            a.select(null);
          }}
        >
          {reports.map(({ mix, index }) => (
            <option value={index} key={index}>
              {mix.id} · {mix.partition} · {Object.keys(mix.provenance)[0]}
            </option>
          ))}
        </select>
      </label>
      <Hierarchy {...props} key={run.id + '/' + current.index} mix={current.mix} />
    </>
  );
}
function Hierarchy({ mix, periods, a, plan }: ViewProps & { mix: Mix }) {
  const [group, setGroup] = useState(''),
    [product, setProduct] = useState('');
  const [sampleBucket, setSampleBucket] = useState('');
  const ids = new Set(periods.map((p) => p.id)),
    locations = new Set(periods.map((p) => p.location)),
    types = new Set(periods.map((p) => p.slot.period_type));
  const members = mix.output_products[a.filters.measure];
  const leaves = mix.forecast.filter(
      (r) => ids.has(r.period_id) && (!members || members.includes(r.product!)),
    ),
    groups = [...new Set(leaves.map((r) => r.group))];
  const g = groups.includes(group) ? group : groups[0],
    products = [...new Set(leaves.filter((r) => r.group === g).map((r) => r.product!))];
  const sku = products.includes(product) ? product : '',
    idx = mix.products.indexOf(sku);
  const forecast = (sku ? leaves : mix.groups).filter(
    (r) => ids.has(r.period_id) && r.group === g && (!sku || r.product === sku),
  );
  const samples = mix.joint_scenarios.filter((r) => ids.has(String(r.period_id)));
  const sampleId = (r: Row) => r.period_id + ' / ' + r.bucket_start;
  const selectedSample = samples.find((r) => sampleId(r) === sampleBucket) ?? samples[0];
  const traceByTime = new Map(mix.trace.map((r) => [r.period_id + ' / ' + r.bucket_start, r]));
  const details = (r: Row) => traceByTime.get(r.period_id + ' / ' + r.bucket_start) ?? {};
  const shareRows = forecast.map((r) => {
    const t = details(r);
    return { ...r, estimated_share: r.share, method: t.method, prior_source: t.prior_source };
  });
  const selection = (r: Row) =>
    inspect(a, sku ? 'Product forecast' : 'Product group forecast', r, {
      target: { periodId: String(r.period_id), collection: 'mixes', id: mix.id },
      evidence: [details(r)],
      limitations: mix.warnings,
    });
  const tests = mix.backtest
    .filter(
      (r) =>
        locations.has(r.location_id) &&
        types.has(String(r.period_type)) &&
        (!a.filters.period ||
          String(r.period_id).split('/').at(-1) === a.filters.period.split('/').at(-1)),
    )
    .map((r) => {
      const values = sku
        ? {
            actual: r.actual_by_product[idx],
            predicted: r.forecast_by_product[idx],
            error: (r.error_by_product as number[])[idx],
            observed_share: (r.observed_shares as number[] | null)?.[idx] ?? null,
            estimated_share: (r.estimated_shares as number[])[idx],
          }
        : object(object(r.by_group)[g]);
      return { ...r, ...values };
    });
  const frequencies = new Map<number, number>();
  for (const r of tests) {
    const e = Number((r as Row).error);
    frequencies.set(e, (frequencies.get(e) ?? 0) + 1);
  }
  const metrics = mix.metrics.filter(
    (r) =>
      locations.has(String(r.location)) &&
      r.level === (sku ? 'product' : 'group') &&
      r.id === (sku || g),
  );
  const outputMeasures = new Set(
    Object.entries(mix.output_products)
      .filter(([, skus]) => skus.some((s) => (sku ? s === sku : products.includes(s))))
      .map(([measure]) => measure),
  );
  const downstream = plan.trace.filter((t) =>
    rows(t.inputs).some(
      (i) => ids.has(String(i.source_period)) && outputMeasures.has(String(i.measure)),
    ),
  );
  return (
    <>
      <div className="filter-strip">
        <label>
          Product group{' '}
          <select
            value={g}
            onChange={(e) => {
              setGroup(e.target.value);
              setProduct('');
              a.select(null);
            }}
          >
            {groups.map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </label>
        <label>
          Product{' '}
          <select
            value={sku}
            onChange={(e) => {
              setProduct(e.target.value);
              a.select(null);
            }}
          >
            <option value="">Group total</option>
            {products.map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </label>
      </div>
      <Evidence
        title="Product shares"
        data={shareRows}
        series={['historical_share', 'estimated_share', 'prior_share']}
        columns={fieldNames(
          'bucket_start group product historical_share estimated_share prior_share method prior_source',
        )}
        onSelect={selection}
      />
      <Evidence
        title="Forecast uncertainty"
        data={forecast}
        series={['p50', 'p80', 'p90']}
        columns={fieldNames('bucket_start point protected_allocation p50 p80 p90')}
        onSelect={selection}
      />
      <details open>
        <summary>Backtests and error distribution</summary>
        <p>Historical evaluation buckets · {mix.calibration_days} calibration days</p>
        <Disclosure title="Historical shares by observation date">
          {() => (
            <Evidence
              title="Observed and estimated shares"
              data={tests}
              series={['observed_share', 'estimated_share']}
              columns={fieldNames('bucket_start observed_share estimated_share aggregate_actual')}
              onSelect={(r) => inspect(a, 'Historical product share', r)}
            />
          )}
        </Disclosure>
        <Evidence
          title="Actual versus predicted"
          data={tests}
          series={['actual', 'predicted']}
          columns={fieldNames(
            'bucket_start actual predicted error origin horizon split reconciliation_error',
          )}
          onSelect={(r) => inspect(a, 'Historical forecast error', r)}
        />
        <Evidence
          title="Error distribution"
          data={[...frequencies]
            .sort((x, y) => x[0] - y[0])
            .map(([error, buckets]) => ({ error, buckets }))}
          series={['buckets']}
          columns={['error', 'buckets']}
          onSelect={(r) => inspect(a, 'Prediction minus actual', r)}
        />
        <Evidence
          title="Product backtest metrics"
          data={metrics}
          columns={fieldNames(
            'location split horizon observations mae bias wape interval_coverage interval_width',
          )}
          onSelect={(r) => inspect(a, 'Product evaluation', r)}
        />
      </details>
      <Disclosure title="Aggregate reconciliation and joint scenarios">
        {() => (
          <>
            <p>Each draw uses product order {mix.products.join(', ')}.</p>
            <Evidence
              title="Parent forecast and prior"
              data={mix.trace.filter((r) => ids.has(String(r.period_id)))}
              columns={fieldNames(
                'bucket_start parent unit parent_point parent_planning confidence aggregate_model prior_source prior_strength prior_start prior_end',
              )}
              onSelect={selection}
            />
            {selectedSample && (
              <>
                <label>
                  Joint scenario bucket{' '}
                  <select
                    value={sampleId(selectedSample)}
                    onChange={(e) => setSampleBucket(e.target.value)}
                  >
                    {samples.map((r) => (
                      <option key={sampleId(r)}>{sampleId(r)}</option>
                    ))}
                  </select>
                </label>
                <Evidence
                  title="Joint draws"
                  data={(selectedSample.totals as number[]).map((total, i) => ({
                    period_id: selectedSample.period_id,
                    bucket_start: selectedSample.bucket_start,
                    draw: i + 1,
                    total,
                    products: (selectedSample.units as number[][])[i],
                  }))}
                  columns={fieldNames('bucket_start draw total products')}
                  onSelect={(r) => inspect(a, 'Joint allocation', r)}
                />
              </>
            )}
          </>
        )}
      </Disclosure>
      {Object.keys(mix.strategy_comparison).length > 0 && (
        <Disclosure title="Share-model comparisons">
          {() => (
            <Evidence
              title="Strategy comparison folds"
              data={Object.entries(mix.strategy_comparison).flatMap(([method, metrics]) =>
                metrics
                  .filter(
                    (r) =>
                      locations.has(String(r.location)) &&
                      r.level === (sku ? 'product' : 'group') &&
                      r.id === (sku || g),
                  )
                  .map((r) => ({ ...r, method })),
              )}
              columns={fieldNames('method location horizon mae bias wape')}
              onSelect={(r) => inspect(a, 'Share strategy comparison', r)}
            />
          )}
        </Disclosure>
      )}
      <Evidence
        title="Staffing rules using allocation"
        data={downstream}
        columns={fieldNames('period_id role_id rule_id risk_basis source_workload')}
        onSelect={(r) => inspect(a, 'Staffing rule', r, { evidence: [r] })}
      />
      {mix.warnings.map((w) => (
        <p key={w} className="analysis-warning">
          {w.replaceAll('_', ' ')}
        </p>
      ))}
    </>
  );
}

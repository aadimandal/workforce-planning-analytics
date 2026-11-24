/** Operational results v1. Extensible evidence columns pass through to the inspector. */
export type Row = Record<string, unknown>;
export type Section = (typeof sections)[number];
export const sections = [
  'Overview',
  'Demand Forecasts',
  'Product Mix',
  'Queue Analysis',
  'Staffing Requirements',
  'Optimized Shifts',
  'Costs and Service Levels',
  'Validation and Model Diagnostics',
] as const;
export type Collection = 'stations' | 'mixes' | 'roles';
export type Policy = Partial<Record<Collection, Record<string, Row | null>>> & Row;
type Slot = {
  id: string;
  period_type: string;
  start: string;
  end: string;
  policy?: Policy;
  weekdays?: number[];
};
export type Configuration = {
  locations: Record<
    string,
    { schedule: Slot[]; exceptions?: Record<string, Slot[]>; overrides?: Record<string, Policy> }
  >;
  defaults?: Policy;
  period_types: Record<string, { policy?: Policy }>;
  measures: Record<string, Row>;
} & Row;
export type Period = {
  id: string;
  location: string;
  day: string;
  slot: Slot;
  provenance: Record<string, string>;
  policy: Policy;
};
export type Plan = {
  status: string;
  service_target_status: string | null;
  paid_hours: number;
  labor_cost: number;
  weighted_shortage: number;
  coverage: Row[];
  shifts: Row[];
  run_id?: string;
  fixed_coverage: Row[];
  trace: Row[];
  continuity: Row[];
  warnings: Row[];
  queue_validation: Record<string, Row>;
};
export type Forecast = Row & {
  period_id: string;
  bucket_start: string;
  group: string;
  product?: string;
  point: number;
  share: number;
};
export type Backtest = Row & {
  location_id: string;
  bucket_start: string;
  forecast_by_product: number[];
  actual_by_product: number[];
};
export type Mix = {
  id: string;
  partition: string;
  products: string[];
  output_products: Record<string, string[]>;
  provenance: Record<string, string>;
  forecast: Forecast[];
  groups: Forecast[];
  trace: Row[];
  backtest: Backtest[];
  metrics: Row[];
  warnings: string[];
  joint_scenarios: Row[];
  calibration_days: number;
  strategy_comparison: Record<string, Row[]>;
};
export type Station = Row & {
  station: string;
  period_ids: string[];
  measure: string;
  role: string;
  assumptions: Row;
  capacities: Record<string, Row>;
};
export type Run = {
  id: string;
  revision: number;
  origin: string;
  dataset_revision: number | null;
  resolved: { periods: Period[]; dependencies: Row[] };
  plan: Plan;
  comparisons: Record<string, Plan>;
  product_mix: Mix[];
  demand: Row[];
  scorecard: Row[];
  warnings: Row[];
  queue_recommendations: Record<string, Station>;
};
export type Source = {
  raw_id: string;
  candidate_revision: number;
  columns: Row;
  observations: { location: string; start: string; end: string }[];
};
export type Saved = {
  result: Run;
  configuration: Configuration;
  request: { revision: number; start: string; end: string; proposal_id?: string } & Row;
  source: Source | null;
  created_at: string;
};
export type Listed = {
  id: string;
  created_at: string;
  origin: string;
  revision: number;
  start: string;
  end: string;
};
export type Capabilities = {
  version: number;
  configuration_schema: Row;
  unsupported: string[];
  scope: string[];
  product_mix: { estimators: string[]; uncertainty: string };
  continuity: string[];
  queue: { historical_queue_observed: boolean; discipline: string; boundaries: string[] };
};
export type Observed = Row & {
  period_id: string;
  location: string;
  period_type: string;
  timeline: Row[];
  bursts: Row[];
  station_gaps: { histogram: Row[] };
};
export type Capacity = Row & {
  location: string;
  period_type: string;
  daily: Row[];
  plateaus: Row[];
  conditional_capacity_hypotheses: Row[];
  observations: Row[];
};
export type Timing = {
  observed: { periods: Observed[]; missing_timestamps: number; invalid_timestamps: number };
  derived_capacity: Capacity[];
  warnings: string[];
};
export type Filters = {
  location: string;
  start: string;
  end: string;
  period: string;
  type: string;
  measure: string;
  scenario: string;
};
export const initialFilters: Filters = {
  location: '',
  start: '',
  end: '',
  period: '',
  type: '',
  measure: '',
  scenario: 'baseline',
};
export function visiblePeriods(run: Run, f: Filters) {
  return run.resolved.periods.filter(
    (p) =>
      (!f.location || p.location === f.location) &&
      (!f.start || p.day >= f.start) &&
      (!f.end || p.day <= f.end) &&
      (!f.period || p.id === f.period) &&
      (!f.type || p.slot.period_type === f.type),
  );
}
export function rows(value: unknown): Row[] {
  return Array.isArray(value)
    ? value.filter((x): x is Row => x !== null && typeof x === 'object' && !Array.isArray(x))
    : [];
}
export function object(value: unknown): Row {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Row) : {};
}
export function format(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'number') return value.toLocaleString(undefined, { maximumFractionDigits: 4 });
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.map(format).join(', ');
  if (typeof value === 'object')
    return Object.entries(object(value))
      .map(([k, v]) => k.replaceAll('_', ' ') + ' = ' + format(v))
      .join(' · ');
  return String(value);
}
export type EditTarget = { periodId: string; collection: Collection; id: string };
export type Change = EditTarget & { path: string[]; value: unknown };
export type Selection = {
  kind: string;
  label: string;
  row: Row;
  periodId?: string;
  role?: string;
  evidence?: Row[];
  limitations?: string[];
  target?: EditTarget;
};
export type Impact = {
  id?: string;
  changes: Row[];
  warnings: Row[];
  affected_dates: string[];
  affected_roles: string[];
  affected_periods: string[];
};
export type Draft = {
  configuration: Configuration;
  changes: Change[];
  impact?: Impact;
  proposal?: string;
  preview?: Run;
};
export function policyOwner(
  cfg: Configuration,
  period: Period,
  change: EditTarget,
  create = false,
): Policy {
  const loc = cfg.locations[period.location],
    type = period.slot.period_type;
  const scope = period.provenance[change.collection + '.' + change.id];
  let policy: Policy;
  if (scope === 'business') policy = cfg.defaults!;
  else if (scope === 'period_type') policy = cfg.period_types[type].policy!;
  else if (scope === 'scheduled_period') {
    const weekday = (new Date(period.day + 'T00:00:00Z').getUTCDay() + 6) % 7;
    const slot = (
      loc.exceptions?.[period.day] ?? loc.schedule.filter((s) => s.weekdays?.includes(weekday))
    ).find((s) => s.id === period.slot.id);
    if (!slot) throw Error('Scheduled policy is unavailable.');
    policy = slot.policy!;
  } else if (scope === 'location_type' || (!scope && change.collection === 'roles')) {
    policy = create ? ((loc.overrides ??= {})[type] ??= {}) : (loc.overrides?.[type] ?? {});
  } else throw Error('Unknown configuration scope.');
  return policy;
}
export function editedDraft(saved: Saved, draft: Draft | null, change: Change): Draft {
  const period = saved.result.resolved.periods.find((p) => p.id === change.periodId);
  if (!period) throw Error('Select a period from the baseline.');
  const fields = {
    stations: [
      'assumptions.service_seconds',
      'assumptions.uniform_min_seconds',
      'assumptions.uniform_max_seconds',
      'assumptions.active_servers',
      'assumptions.server_candidates',
      'assumptions.wait_target_seconds',
      'assumptions.max_wait_exceedance',
      'observations',
    ],
    mixes: ['method', 'prior', 'prior.strength'],
    roles: ['core', 'continuity'],
  };
  if (!fields[change.collection].includes(change.path.join('.')))
    throw Error('Unsupported assumption field.');
  const cfg = structuredClone(draft?.configuration ?? saved.configuration);
  const policy = policyOwner(cfg, period, change, true);
  const items = (policy[change.collection] ??= {});
  const record = (items[change.id] ??= structuredClone(
    period.policy[change.collection]?.[change.id] ?? {},
  ));
  let field = record;
  for (const key of change.path.slice(0, -1)) field = field[key] = { ...object(field[key]) };
  field[change.path[change.path.length - 1]] = structuredClone(change.value);
  const changes = [...(draft?.changes ?? []), change];
  if (
    change.collection === 'stations' &&
    ['service_seconds', 'uniform_min_seconds', 'uniform_max_seconds'].includes(change.path.at(-1)!)
  ) {
    field.service_provenance = 'manager_estimate';
    changes.push({ ...change, path: ['assumptions', 'service_provenance'], value: 'manager_estimate' });
  }
  return { configuration: cfg, changes };
}
export function staffingScope(run: Run, plan: Plan, periods: Set<string>, measure: string) {
  const stations = Object.values(run.queue_recommendations).filter((q) => q.measure === measure);
  const traces = plan.trace.filter(
    (t) =>
      periods.has(String(t.period_id)) &&
      (!measure ||
        rows(t.inputs).some((i) => i.measure === measure) ||
        stations.some((q) => q.station === t.station && q.period_ids.includes(String(t.period_id)))),
  );
  const roles = new Set(traces.map((t) => t.period_id + '/' + t.role_id));
  return {
    traces,
    includes: (r: Row) =>
      periods.has(String(r.period_id)) && (!measure || roles.has(r.period_id + '/' + r.role_id)),
  };
}
export function planFor(run: Run, scenario: string) {
  return run.comparisons[scenario] ?? run.plan;
}
export function traces(plan: Plan, period: string, role?: string, bucket?: unknown) {
  return plan.trace.filter(
    (t) =>
      t.period_id === period &&
      (!role || t.role_id === role) &&
      (!bucket ||
        !Array.isArray(t.buckets) ||
        t.buckets.some((b) => String(b).slice(0, 19) === String(bucket).slice(0, 19))),
  );
}
export function paired(before: Row[], after: Row[], keys: string[], fields: string[]): Row[] {
  const key = (r: Row) => JSON.stringify(keys.map((k) => r[k] ?? null));
  const left = new Map(before.map((r) => [key(r), r])),
    right = new Map(after.map((r) => [key(r), r]));
  return [...new Set([...left.keys(), ...right.keys()])].map((k) => {
    const a = left.get(k),
      b = right.get(k),
      r: Row = {};
    for (const id of keys) r[id] = (a ?? b)?.[id];
    for (const id of fields) {
      r['baseline_' + id] = a?.[id] ?? null;
      r['proposal_' + id] = b?.[id] ?? null;
    }
    return r;
  });
}

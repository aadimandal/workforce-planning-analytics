"""Version 1 operational planning contracts. Keys in configuration dictionaries are stable IDs."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal

import pandas as pd
from pydantic import Field, field_validator
from pydantic_core import PydanticCustomError

from forecast_candidates import MODELS, default_models, validate_parameters
from staffing_optimizer import ShiftConstraints
from .inference_contract import Contract, Id, Mix, Positive, Station


class Problem(ValueError):
    def __init__(self, code, message, **context):
        super().__init__(message)
        self.detail = dict(code=code, message=message, **context)


def require(ok, code, message, **context):
    if not ok:
        raise Problem(code, message, **context)


Clock = Annotated[str, Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
Count = Annotated[int, Field(ge=0)]
Weekday = Annotated[int, Field(ge=0, le=6)]
Mode = Literal["flexible", "core_full_period", "everyone_full_period"]


class ForecastSettings(Contract):
    candidates: list[str] = Field(default_factory=default_models, min_length=1)
    parameters: dict[str, dict[str, float]] = {}
    confidence: Literal["Typical", "Cautious", "Conservative"] = "Typical"
    metric: Literal["mae", "wape"] = "mae"
    partition: Literal["pooled", "period_type"] = "pooled"
    horizon_days: int = Field(7, ge=1)
    folds: int = Field(3, ge=1)
    min_training_days: int = Field(28, ge=1)


class Measure(Contract):
    unit: Id
    operation: Literal["count_rows", "count_distinct", "sum"]
    column: str | None = None
    include_groups: list[Id] = []
    exclude_groups: list[Id] = []
    forecast: ForecastSettings = Field(default_factory=ForecastSettings)


class Group(Contract):
    column: str
    values: list[str] = Field(min_length=1)


class Role(Contract):
    hourly_cost: Positive
    shortage_weight: Positive = 1
    maximum_headcount: Count | None = None


class RolePolicy(Contract):
    continuity: Mode = "flexible"
    core: Count = 0


class Window(Contract):
    start: Clock
    end: Clock


class SharedMinimum(Window):
    roles: list[Id] = Field(min_length=1)
    headcount: Count


class Source(Contract):
    period_type: Id
    day_offset: int = Field(default=0, ge=-31, le=31)
    selector: Literal["date_offset", "same_date"] = "same_date"
    cardinality: Literal["one", "all"] = "one"
    order: Literal["any", "before_destination", "after_destination"] = "any"

    @field_validator("selector", mode="before")
    @classmethod
    def supported(cls, value):
        if value not in ("same_date", "date_offset"):
            raise PydanticCustomError("unsupported_selector", "Choose same_date or date_offset.")
        return value


class Input(Contract):
    measure: Id
    coefficient: Positive = 1
    source: Source | None = None


class Rule(Contract):
    role: Id
    kind: Literal["fixed", "ratio", "threshold", "weighted_ratio"]
    combination: Literal["max_with_core", "core_plus_variable", "dedicated"]
    inputs: list[Input] = []
    units_per_worker: Positive | None = None
    headcount: Count | None = None
    threshold: Annotated[float, Field(ge=0)] | None = None
    aggregation: Literal["sum", "maximum"] = "sum"
    workload_unit: Id | None = None
    allow_overlapping_measures: bool = False
    window: Window | None = None
    weekdays: list[Weekday] | None = None
    dates: list[date] | None = None


class Policy(Contract):
    mixes: dict[Id, Mix | None] = {}
    stations: dict[Id, Station | None] = {}
    measures: list[Id] | None = None
    exclude_groups: list[Id] | None = None
    roles: dict[Id, RolePolicy] = {}
    rules: dict[Id, Rule | None] = {}
    fixed_windows: dict[Id, SharedMinimum | None] = {}
    shift: dict[Literal["minimum_hours", "maximum_hours", "start_increment_minutes",
                        "pre_shift_buffer_minutes", "post_shift_buffer_minutes"], float] = {}


class PeriodType(Contract):
    name: str = Field(min_length=1)
    description: str = ""
    enabled: bool = True
    policy: Policy = Field(default_factory=Policy)


class Slot(Window):
    id: Id
    period_type: Id
    policy: Policy = Field(default_factory=Policy)


class Recurring(Slot):
    weekdays: list[Weekday] = Field(min_length=1)


class ClosedRange(Contract):
    start: date
    end: date


class Location(Contract):
    schedule: list[Recurring]
    overrides: dict[Id, Policy] = {}
    closed: list[ClosedRange] = []
    exceptions: dict[date, list[Slot]] = {}


class Configuration(Contract):
    version: Literal[1]
    bucket_minutes: int = Field(30, gt=0)
    roles: dict[Id, Role] = Field(min_length=1)
    measures: dict[Id, Measure] = Field(min_length=1)
    product_groups: dict[Id, Group] = {}
    defaults: Policy = Field(default_factory=Policy)
    period_types: dict[Id, PeriodType] = Field(min_length=1)
    locations: dict[Id, Location] = Field(min_length=1)


class DeadlineWorkV1(Contract):
    """Reserved schema only. An executable Configuration cannot contain this object."""
    version: Literal[1]
    kind: Literal["work_completion"]
    source: Source
    measure: Id
    minutes_per_unit: Positive
    execution_period_types: list[Id] = Field(min_length=1)
    earliest_start: Clock
    earliest_day_offset: int = 0
    deadline: Clock
    deadline_day_offset: int = 0
    eligible_roles: list[Id] = Field(min_length=1)
    productive_minutes_per_paid_hour: Annotated[float, Field(gt=0, le=60)]
    resource_pool: Id
    predecessors: list[Id] = []


class WorkCompletionResultV1(Contract):
    version: Literal[1]
    workload_id: Id
    resource_pool: Id
    required_minutes: Annotated[float, Field(ge=0)]
    completed_by_deadline_minutes: Annotated[float, Field(ge=0)]
    unfinished_minutes: Annotated[float, Field(ge=0)]


def minutes(clock):
    h, m = map(int, clock.split(":"))
    return h * 60 + m


def aligned(window, bucket):
    start, end = minutes(window.start), minutes(window.end)
    require(start < end, "period_order", "End must follow start on the same local date.")
    require(start % bucket == end % bucket == 0, "bucket_alignment", "Window must align to the planning grid.")


def effective(cfg, location, slot):
    kind = cfg.period_types[slot.period_type]
    layers = [("business", cfg.defaults), ("period_type", kind.policy),
              ("location_type", cfg.locations[location].overrides.get(slot.period_type, Policy())),
              ("scheduled_period", slot.policy)]
    values = dict(measures=list(cfg.measures), exclude_groups=[], rules={}, roles={}, fixed_windows={}, shift={}, mixes={}, stations={})
    provenance = {}
    for scope, policy in layers:
        for key, value in policy.model_dump(exclude_unset=True).items():
            if key in ("measures", "exclude_groups"):
                if value is not None:
                    values[key] = value
                    provenance[key] = scope
                continue
            for identifier, item in value.items():
                if item is None:
                    values[key].pop(identifier, None)
                else:
                    values[key][identifier] = item
                provenance[f"{key}.{identifier}"] = scope
    return Policy.model_validate(values), provenance


def constraints(cfg, policy):
    options = {"start_increment_minutes": cfg.bucket_minutes, **policy.shift}
    for key in ("start_increment_minutes", "pre_shift_buffer_minutes", "post_shift_buffer_minutes"):
        if key in options:
            require(float(options[key]).is_integer(), "shift_constraints", "Shift increments and buffers use whole minutes.")
            options[key] = int(options[key])
    result = ShiftConstraints(bucket_minutes=cfg.bucket_minutes, **options)
    try:
        result.validate()
    except ValueError as exc:
        raise Problem("shift_constraints", str(exc)) from exc
    return result


def validate_policy(cfg, policy, slot=None):
    allocated, parents, station_roles = set(), set(), set()
    for mix in filter(None, policy.mixes.values()):
        require(mix.parent in cfg.measures and set(mix.outputs) <= cfg.measures.keys(), "mix_measure", "Unknown allocation measure.")
        parent = cfg.measures[mix.parent]
        require(mix.units_per_parent is not None or (parent.unit == mix.unit and parent.operation == "sum"
                and parent.column == mix.quantity_column), "mix_units", "Use matching quantity units or an explicit conversion.")
        require(not allocated.intersection(mix.outputs), "mix_overlap", "Only one allocation may supply an output.")
        for mid in mix.outputs:
            m = cfg.measures[mid]
            require(m.operation == "sum" and m.unit == mix.unit and m.column == mix.quantity_column,
                    "mix_units", "Allocated outputs must use the product quantity and unit.")
            require(all(cfg.product_groups[g].column == mix.sku_column for g in m.include_groups)
                    and all(cfg.product_groups[g].column == mix.sku_column or g in parent.exclude_groups for g in m.exclude_groups),
                    "mix_filter", "Output filters must classify catalog codes or inherit a parent exclusion.")
        allocated.update(mix.outputs)
        parents.add(mix.parent)
        if slot:
            require({mix.parent, *mix.outputs} <= set(policy.measures), "mix_scope", "Enable the parent and outputs in this period.")
    require(not allocated.intersection(parents), "mix_cycle", "An allocated product cannot supply an aggregate model.")
    for station in filter(None, policy.stations.values()):
        require(station.measure in cfg.measures and station.role in cfg.roles, "station_reference", "Unknown station measure or role.")
        require(station.role not in station_roles, "station_capacity", "Simultaneous stations need distinct staffing roles.")
        station_roles.add(station.role)
        require(set(station.assumptions.service_group_seconds) <= cfg.product_groups.keys(), "station_group", "Unknown service group.")
        if slot:
            require(station.measure in policy.measures, "station_scope", "Enable the station arrival measure in its period.")
    available = set(cfg.measures if policy.measures is None else policy.measures)
    require(available <= cfg.measures.keys(), "unknown_measure", "Policy references an undefined measure.")
    require(set(policy.exclude_groups or []) <= cfg.product_groups.keys(), "unknown_group", "Unknown period exclusion.")
    require(policy.roles.keys() <= cfg.roles.keys(), "unknown_role", "Unknown role policy.")
    if slot:
        constraints(cfg, policy)
    dedicated, shared = set(), set()
    for rid, rule in policy.rules.items():
        if rule is None:
            continue
        require(rule.role in cfg.roles, "unknown_role", "Rule references an undefined role.", rule=rid)
        (dedicated if rule.combination == "dedicated" else shared).add(rule.role)
        fixed = rule.kind == "fixed"
        require(bool(rule.inputs) or fixed, "rule_inputs", "Demand-driven rules need at least one input.", rule=rid)
        require(not fixed or all(t.source for t in rule.inputs), "rule_inputs",
                "A fixed minimum may reference a scheduled source or stand alone.", rule=rid)
        require(rule.kind == "weighted_ratio" or len(rule.inputs) <= 1, "rule_inputs", "Multiple terms require weighted_ratio.")
        require((rule.units_per_worker is not None) == (rule.kind in ("ratio", "weighted_ratio"))
                and (rule.threshold is not None) == (rule.kind == "threshold")
                and (rule.headcount is not None) == (fixed or rule.kind == "threshold"),
                "rule_parameters", "Specify only the parameters used by this rule.", rule=rid)
        require(len({term.source is None for term in rule.inputs}) <= 1, "mixed_scope", "Separate bucket and period calculations.")
        units = set()
        for term in rule.inputs:
            require(term.measure in cfg.measures, "unknown_measure", "Undefined workload measure.", measure=term.measure)
            units.add(cfg.measures[term.measure].unit)
            if term.source:
                require(term.source.period_type in cfg.period_types, "unknown_type", "Undefined source period type.")
                require(term.source.selector != "same_date" or not term.source.day_offset,
                        "selector_offset", "same_date requires a zero offset.")
            elif slot:
                require(term.measure in available, "unavailable_measure", "Local measure is disabled in this period.")
        require(len(units) <= 1 or rule.workload_unit, "incompatible_units", "Mixed units require explicit conversion to one workload unit.")
        if len(units) > 1:
            require(all("coefficient" in t.model_fields_set for t in rule.inputs), "missing_conversion",
                    "Specify a conversion coefficient for every input when mixing units.")
        for index, term in enumerate(rule.inputs):
            for previous in rule.inputs[:index]:
                if previous.source != term.source:
                    continue
                require(previous.measure != term.measure, "duplicate_source", "A rule repeats the same measure and source.", rule=rid)
                validate_addition(cfg, rid, rule, previous.measure, term.measure)
        if rule.window:
            validate_window(cfg, rule.window, slot)
    require(not dedicated & shared, "dedicated_role_conflict", "A dedicated role cannot also satisfy shared workload rules.")
    for window in policy.fixed_windows.values():
        if window:
            require(set(window.roles) <= cfg.roles.keys(), "unknown_role", "Unknown eligible role.")
            validate_window(cfg, window, slot)


def validate_addition(cfg, rid, rule, left_id, right_id):
    if rule.allow_overlapping_measures:
        return
    left, right = cfg.measures[left_id], cfg.measures[right_id]
    disjoint = (left.include_groups and right.include_groups and all(
        cfg.product_groups[a].column == cfg.product_groups[b].column and
        set(cfg.product_groups[a].values).isdisjoint(cfg.product_groups[b].values)
        for a in left.include_groups for b in right.include_groups))
    require(disjoint, "overlapping_measures", "Use disjoint groups or explicitly confirm additive workload.", rule=rid)


def validate_window(cfg, window, slot):
    aligned(window, cfg.bucket_minutes)
    if slot:
        require(slot.start <= window.start < window.end <= slot.end, "outside_period", "Coverage window extends outside the period.")


def validate_config(cfg):
    require(60 % cfg.bucket_minutes == 0, "bucket_alignment", "Bucket size must divide 60.")
    for mid, measure in cfg.measures.items():
        require(bool(measure.column) == (measure.operation != "count_rows"), "measure_column", "Specify a column for sum or distinct.", measure=mid)
        require(set(measure.include_groups + measure.exclude_groups) <= cfg.product_groups.keys(), "unknown_group", "Unknown product group.")
        models = measure.forecast.candidates
        require(len(set(models)) == len(models) and set(models) <= MODELS.keys(), "unknown_model", "Forecast models must be registered and unique.")
        try:
            validate_parameters(measure.forecast.parameters)
        except ValueError as exc:
            raise Problem("forecast_parameter", str(exc)) from exc
    validate_policy(cfg, cfg.defaults)
    for kind in cfg.period_types.values():
        validate_policy(cfg, kind.policy)
    for loc, location in cfg.locations.items():
        require(location.overrides.keys() <= cfg.period_types.keys(), "unknown_type", "Undefined location override.")
        for override in location.overrides.values():
            validate_policy(cfg, override)
        for block in location.closed:
            require(block.start <= block.end, "date_range", "Closure ends before it starts.")
        for slots in [[s for s in location.schedule if day in s.weekdays] for day in range(7)] + list(location.exceptions.values()):
            require(len({s.id for s in slots}) == len(slots), "duplicate_slot", "Period IDs must be unique per location and day.")
            previous = None
            for slot in sorted(slots, key=lambda s: s.start):
                require(slot.period_type in cfg.period_types, "unknown_type", "Undefined scheduled period type.")
                aligned(slot, cfg.bucket_minutes)
                require(previous is None or previous <= slot.start, "period_overlap", "Scheduled periods overlap.", location=loc)
                previous = slot.end
                policy, _ = effective(cfg, loc, slot)
                validate_policy(cfg, policy, slot)
    return cfg


class Instance(Contract):
    id: str
    location: Id
    day: date
    slot: Slot
    policy: Policy
    provenance: dict[str, str]

    def buckets(self, cfg):
        return pd.date_range(f"{self.day} {self.slot.start}", f"{self.day} {self.slot.end}",
                             freq=f"{cfg.bucket_minutes}min", inclusive="left")


def calendar(cfg, start, end):
    require(start <= end and (end - start).days <= 730, "date_range", "Select a range of at most 731 days.")
    periods = []
    for day in (start + timedelta(days=n) for n in range((end - start).days + 1)):
        for loc, location in sorted(cfg.locations.items()):
            closed = any(r.start <= day <= r.end for r in location.closed)
            slots = location.exceptions.get(day, [] if closed else [s for s in location.schedule if day.weekday() in s.weekdays])
            for slot in sorted(slots, key=lambda s: s.start):
                if cfg.period_types[slot.period_type].enabled:
                    policy, provenance = effective(cfg, loc, slot)
                    periods.append(Instance(id=f"{loc}/{day}/{slot.id}", location=loc, day=day, slot=slot,
                                            policy=policy, provenance=provenance))
    return periods

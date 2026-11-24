"""Versioned settings shared by policy inheritance and analytical previews."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$", max_length=100)]
Positive = Annotated[float, Field(gt=0)]
Probability = Annotated[float, Field(ge=0, le=1)]
Method = Literal["historical", "rolling", "exponential", "bayesian"]


class Availability(Contract):
    known_on: date
    start: date
    end: date | None = None
    locations: list[Id] = []
    available: bool = False

    @model_validator(mode="after")
    def ordered(self):
        if self.end and self.end < self.start:
            raise ValueError("Availability ends before it starts.")
        return self


class Product(Contract):
    group: Id
    codes: list[str] = Field(min_length=1)
    label: str | None = None
    available_months: list[Annotated[int, Field(ge=1, le=12)]] = []
    locations: list[Id] = []
    introduced: date | None = None
    catalog_known_on: date | None = None
    availability: list[Availability] = []
    comparable: Id | None = None
    error_weight: Positive = 1


class Prior(Contract):
    version: Literal[1] = 1
    source: Literal["historical", "explicit", "comparable", "group_uniform"] = "historical"
    strength: Annotated[float, Field(ge=0)] = 10
    weights: dict[Id, Probability] = {}
    known_on: date | None = None


class Mix(Contract):
    version: Literal[1] = 1
    parent: Id
    sku_column: str
    quantity_column: str
    unit: Id
    units_per_parent: Positive | None = None
    products: dict[Id, Product] = Field(min_length=1, max_length=2000)
    outputs: list[Id] = Field(min_length=1)
    method: Method = "bayesian"
    prior: Prior = Field(default_factory=Prior)
    context: list[Literal["location", "weekday", "period_type", "month", "clock"]] = ["location", "period_type"]
    min_context_units: Positive = 20
    window_days: int = Field(28, ge=1)
    half_life_days: Positive = 14
    folds: int = Field(4, ge=2, le=20)
    comparison_folds: int = Field(1, ge=1)
    integer: bool = True
    draws: int = Field(40, ge=2, le=256)
    seed: int = Field(7, ge=0, le=2**32 - 1)

    @model_validator(mode="after")
    def coherent(self):
        if self.comparison_folds >= self.folds:
            raise ValueError("Reserve at least one later fold for product uncertainty calibration.")
        codes = [c for product in self.products.values() for c in product.codes]
        if len(codes) != len(set(codes)) or any(not c.strip() for c in codes):
            raise ValueError("Each nonblank product code must map to exactly one leaf.")
        if self.parent in self.outputs or len(set(self.outputs)) != len(self.outputs):
            raise ValueError("Allocated output measures must be unique and distinct from the parent.")
        if len(set(self.context)) != len(self.context):
            raise ValueError("Context dimensions must be unique.")
        if any(p.comparable and p.comparable not in self.products for p in self.products.values()):
            raise ValueError("Choose a catalog product as the comparable.")
        if self.prior.source == "explicit":
            if (
                not self.prior.known_on
                or set(self.prior.weights) - self.products.keys()
                or abs(sum(self.prior.weights.values()) - 1) > 1e-8
            ):
                raise ValueError("Supply known_on and catalog weights summing to one for an explicit prior.")
        return self


class Timing(Contract):
    window_minutes: Literal[5, 10, 15, 30, 60] = 15
    minimum_events: int = Field(4, ge=3)
    minimum_duration_minutes: Positive = 5
    minimum_rate_per_hour: Positive = 10
    baseline_multiple: Positive = 1
    large_gap_seconds: Positive = 900
    summary_max_gap_seconds: Positive | None = None
    plateau_tolerance: Annotated[float, Field(gt=0, le=0.5)] = 0.15
    min_days: int = Field(2, ge=2)
    capacity_context: Literal["period", "dominant_product_group", "dominant_transaction_type"] = "period"
    rate_candidates: list[Positive] = Field(default=[10, 20, 30, 40, 60], min_length=1, max_length=50)


class Anchor(Contract):
    at: datetime
    location: Id
    kind: Literal["servers", "waiting", "wait_seconds", "service_seconds", "busy"]
    value: Annotated[float, Field(ge=0)]
    reliability: Annotated[float, Field(gt=0, le=1)] = 1
    provenance: Literal["manager_estimate", "direct_measurement", "staffing_record"]

    @model_validator(mode="after")
    def valid_observation(self):
        if self.at.tzinfo is not None or (self.kind in ("servers", "waiting") and not self.value.is_integer()):
            raise ValueError("Use a local wall time and integer headcounts.")
        if self.kind == "busy" and self.value not in (0, 1):
            raise ValueError("Busy observations must be zero or one.")
        return self


class Queue(Contract):
    version: Literal[1] = 1
    discipline: Literal["shared_fcfs"] = "shared_fcfs"
    arrivals: Literal["poisson", "even", "scheduled_batch", "overdispersed"] = "poisson"
    arrival_dispersion: Positive = 2
    customers_per_unit: Positive = 1
    attempted_demand_multiplier: Positive = 1
    service: Literal["constant", "exponential", "lognormal", "uniform"] = "constant"
    service_seconds: Positive
    service_cv: Positive = 0.5
    uniform_min_seconds: Positive | None = None
    uniform_max_seconds: Positive | None = None
    service_provenance: Literal["manager_estimate", "direct_measurement", "conditional_throughput_estimate"] = (
        "manager_estimate"
    )
    service_group_seconds: dict[Id, Positive] = {}
    service_group_weights: dict[Id, Probability] = {}
    active_servers: int = Field(1, ge=0, le=64)
    server_candidates: list[Annotated[int, Field(ge=0, le=64)]] = Field(
        default=[0, 1, 2, 3], min_length=1, max_length=16
    )
    initial_queue: int = Field(0, ge=0, le=1000)
    boundary: Literal["stop_at_close", "carry_adjacent"] = "stop_at_close"
    replications: int = Field(24, ge=1, le=256)
    max_events: int = Field(300000, ge=1, le=500000)
    runtime_seconds: Positive = Field(30, le=120)
    seed: int = Field(19, ge=0, le=2**32 - 1)
    wait_target_seconds: Positive = 120
    max_wait_exceedance: Probability = 0.1
    max_mean_wait_seconds: Positive | None = None
    max_queue: int = Field(5, ge=0)
    max_queue_risk: Probability = 1
    max_congestion_minutes: Positive | None = None

    @model_validator(mode="after")
    def valid_distribution(self):
        if self.service == "uniform" and (
            not self.uniform_min_seconds
            or not self.uniform_max_seconds
            or self.uniform_min_seconds > self.uniform_max_seconds
        ):
            raise ValueError("Supply an ordered positive uniform service range.")
        if (
            self.service_group_weights.keys() != self.service_group_seconds.keys()
            or sum(self.service_group_weights.values()) > 1
        ):
            raise ValueError("Service mix weights must match the service groups and total at most one.")
        if self.service == "uniform" and self.service_group_seconds:
            raise ValueError("Group-specific means require a mean-parameterized service distribution.")
        return self


class Station(Contract):
    version: Literal[1] = 1
    name: str = Field(min_length=1)
    measure: Id
    role: Id
    transaction_id: str | None = None
    timestamp_semantics: Literal["transaction_completion"] = "transaction_completion"
    transaction_type_column: str | None = None
    delayed_types: list[str] = []
    timing: Timing = Field(default_factory=Timing)
    assumptions: Queue
    observations: list[Anchor] = []

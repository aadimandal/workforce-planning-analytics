"""Public evidence contracts and calibration against completions or separately supplied observations."""

from datetime import date, datetime
from typing import Literal
import numpy as np
import pandas as pd
from pydantic import ConfigDict

from planning_engine.inference_contract import Contract, Id, Method
from planning_engine.period_config import calendar
from planning_engine.period_config import require
from planning_engine.period_demand import Columns
from planning_engine.service_queue import simulate


class TimingRequest(Contract):
    revision: int
    proposal_id: str | None = None
    raw_id: str
    candidate_revision: int
    columns: Columns
    station_id: Id
    start: date
    end: date
    compare_simulation: bool = False


class EvidenceRow(Contract):
    """Core machine-readable fields with extensible diagnostics."""

    model_config = ConfigDict(extra="allow", allow_inf_nan=False)


class Completion(EvidenceRow):
    time: datetime
    groups: list[str]
    types: list[str]
    lines: int
    full_sequence_gap_seconds: float | None


class ObservedPeriod(EvidenceRow):
    period_id: str
    location: Id
    timeline: list[Completion]
    counts: int
    measured_volume: list[float]
    duplicate_times: int
    coverage: str
    bursts: list[dict]


class ObservedTiming(EvidenceRow):
    missing_timestamps: int
    invalid_timestamps: int
    periods: list[ObservedPeriod]


class CapacityHypothesis(EvidenceRow):
    per_server_rate: float
    conditional_service_seconds: float
    candidate_servers: list[int]
    rate_residuals: list[float]
    penalized_loss: float


class CapacityEvidence(EvidenceRow):
    period_type: Id
    location: Id
    evidence_days: int
    plateaus: list[dict]
    conditional_capacity_hypotheses: list[CapacityHypothesis]
    identification: str


class QueueMetrics(EvidenceRow):
    mean_queue: float
    utilization: float
    congestion_minutes: float
    served: float
    remaining_waiting: float
    in_service_at_close: float
    queue_quantiles: dict[str, int]
    wait_quantiles_seconds: dict[str, float | None]
    mean_wait_started_seconds: float | None
    wait_exceedance_lower: float
    wait_exceedance_upper: float
    target_met: bool


class QueueRecommendation(EvidenceRow):
    station: Id
    role: Id
    measure: Id
    period_ids: list[str]
    recommended_capacity: int | None
    compiled_capacity: int
    capacities: dict[int, QueueMetrics]
    candidate_target_met: bool


class TimingResult(Contract):
    version: Literal[1]
    observed: ObservedTiming
    derived_capacity: list[CapacityEvidence]
    warnings: list[str]
    conditional_comparison: list[dict]


class GroupPrediction(Contract):
    period_id: str
    bucket_start: datetime
    group: Id
    point: float
    share: float
    historical_share: float
    prior_share: float
    protected_allocation: float
    p50: float
    p80: float
    p90: float


class LeafPrediction(GroupPrediction):
    product: Id


class JointScenarios(Contract):
    period_id: str
    bucket_start: datetime
    units: list[list[float]]
    totals: list[float]


class BacktestMetric(EvidenceRow):
    level: Literal["group", "product"]
    id: Id
    location: Id
    horizon: int
    observations: int
    mae: float
    bias: float
    wape: float | None
    interval_samples: int
    interval_coverage: float | None
    interval_width: float | None


class MixReport(Contract):
    id: Id
    partition: str
    provenance: dict[str, str]
    products: list[Id]
    output_products: dict[Id, list[Id]] = {}
    forecast: list[LeafPrediction]
    groups: list[GroupPrediction]
    trace: list[dict]
    backtest: list[dict]
    metrics: list[BacktestMetric]
    calibration_samples: int
    calibration_days: int
    warnings: list[str]
    strategy_comparison: dict[Method, list[BacktestMetric]]
    joint_scenarios: list[JointScenarios]


def calibrate_timing(cfg, request, evidence):
    ps = {p.id: p for p in calendar(cfg, request.start, request.end)}
    reports = []
    budget = 0
    for obs in evidence["observed"]["periods"]:
        p = ps[obs["period_id"]]
        s = p.policy.stations[request.station_id]
        q = s.assumptions
        start = pd.Timestamp(f"{p.day} {p.slot.start}")
        end = pd.Timestamp(f"{p.day} {p.slot.end}")
        width = cfg.bucket_minutes * 60
        n = len(p.buckets(cfg))
        counts = np.zeros(n)
        for e in obs["timeline"]:
            counts[int((pd.Timestamp(e["time"]) - start).total_seconds() // width)] += 1
        anchors = [a for a in s.observations if a.location == p.location and start <= a.at < end]
        offsets = [(pd.Timestamp(a.at) - start).total_seconds() for a in anchors]
        budget += (
            sum(obs["measured_volume"]) * q.customers_per_unit * q.attempted_demand_multiplier + q.initial_queue
        ) * q.replications
        require(
            budget <= 2_000_000 and len(ps) * q.replications <= 25000,
            "queue_limit",
            "Reduce dates or replications for historical comparison.",
        )
        model = simulate(obs["measured_volume"], [q.active_servers] * n, width, q, offsets, s.timing)
        comparable = q.customers_per_unit == 1 and np.array_equal(obs["measured_volume"], counts)
        comparisons = []
        for a, t in zip(anchors, offsets):
            service_mean = (
                (q.uniform_min_seconds + q.uniform_max_seconds) / 2
                if q.service == "uniform"
                else (
                    q.service_seconds * (1 - sum(q.service_group_weights.values()))
                    + sum(q.service_group_seconds[g] * w for g, w in q.service_group_weights.items())
                )
            )
            estimate = {
                "waiting": model["queue_at_observations"].get(str(t)),
                "wait_seconds": model["wait_at_observations"].get(str(t)),
                "servers": q.active_servers,
                "service_seconds": service_mean,
                "busy": model["all_servers_busy_at_observations"].get(str(t)),
            }[a.kind]
            comparisons.append(
                dict(
                    observation=a.model_dump(mode="json"),
                    assumption_conditioned_estimate=estimate,
                    difference=None if estimate is None else estimate - a.value,
                )
            )
        reports.append(
            dict(
                period_id=p.id,
                assumptions=q.model_dump(),
                observed_counts=counts.tolist(),
                simulated=model,
                observed_period_total=int(counts.sum()),
                observed_bursts=len(obs["bursts"]),
                comparable_completion_units=comparable,
                completion_count_mae=float(np.mean(abs(np.array(model["completions_per_bucket"]) - counts)))
                if comparable
                else None,
                observations=comparisons,
                arrival_basis="observed completion volumes used as an assumed arrival proxy",
            )
        )
    return reports

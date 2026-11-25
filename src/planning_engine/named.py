"""Experimental, exact paid-time assignment for a bounded named roster."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from itertools import groupby
from numbers import Integral
from time import monotonic
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from staffing_optimizer import (
    ShiftConstraints, candidate_shifts, plan_result, validate_fixed_coverage, validate_requirements,
)


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
WorkerId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]
Clock = Annotated[int, Field(ge=0, le=7 * 24 * 60, strict=True)]
Wage = Annotated[int, Field(ge=0, le=10_000_000, strict=True)]

MAX_GRID_ROWS = 5_000
MAX_TEMPLATES = 100_000
MAX_CHOICES = 12_000
MAX_MATRIX_ENTRIES = 500_000
MAX_DAYS = 31
MAX_BUDGET_CENTS = 100_000_000_000
TIME_LIMIT_SECONDS = 12
STATUSES = {
    "infeasible": "INFEASIBLE_EXPERIMENTAL_NAMED_SCHEDULE",
    "solver_limit": "SOLVER_LIMIT",
    "solver_error": "SOLVER_ERROR",
}


class PolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Eligibility(PolicyInput):
    location_id: Name
    role_id: Name


class Availability(PolicyInput):
    location_id: Name
    start: datetime
    end: datetime

    @field_validator("start", "end", mode="before")
    @classmethod
    def explicit_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("Use explicit local ISO date-times, including a clock time.")
        if isinstance(value, str) and (len(value) < 16 or value[4] != "-" or value[7] != "-" or value[10] not in "T "):
            raise ValueError("Use explicit local ISO date-times, including a clock time.")
        return value

    @model_validator(mode="after")
    def interval(self):
        wall_clock(self.start)
        wall_clock(self.end)
        if self.end <= self.start:
            raise ValueError("Availability must end after it starts.")
        return self


class WeekUsage(PolicyInput):
    week_start: date
    outside_plan_paid_minutes: Clock

    @field_validator("week_start", mode="before")
    @classmethod
    def explicit_date(cls, value):
        if type(value) is date or isinstance(value, str) and len(value) == 10 and value[4] == value[7] == "-":
            return value
        raise ValueError("Use an explicit YYYY-MM-DD workweek start.")


class DayUsage(PolicyInput):
    day: date
    outside_plan_paid_minutes: Annotated[int, Field(ge=0, le=1440, strict=True)]

    @field_validator("day", mode="before")
    @classmethod
    def explicit_date(cls, value):
        if type(value) is date or isinstance(value, str) and len(value) == 10 and value[4] == value[7] == "-":
            return value
        raise ValueError("Use an explicit YYYY-MM-DD workday.")

    @field_validator("day")
    @classmethod
    def limited_date(cls, value):
        if not 1900 <= value.year <= 2100:
            raise ValueError("Use workdays from 1900 through 2100.")
        return value


class Worker(PolicyInput):
    worker_id: WorkerId
    eligibility: tuple[Eligibility, ...] = Field(min_length=1, max_length=100)
    skills: frozenset[Name] = Field(default_factory=frozenset, max_length=100)
    availability: tuple[Availability, ...] = Field(max_length=128)
    hourly_wage_cents: Wage
    minimum_paid_shift_minutes: Annotated[int, Field(ge=1, le=1440, strict=True)]
    maximum_paid_shift_minutes: Annotated[int, Field(ge=1, le=1440, strict=True)]
    maximum_weekly_paid_minutes: Clock
    outside_plan_paid_minutes: tuple[WeekUsage, ...] = Field(max_length=12)
    maximum_daily_paid_minutes: Annotated[int, Field(ge=0, le=1440, strict=True)] | None = None
    outside_plan_daily_paid_minutes: tuple[DayUsage, ...] = Field(default=(), max_length=40)

    @model_validator(mode="after")
    def limits(self):
        if self.maximum_paid_shift_minutes < self.minimum_paid_shift_minutes:
            raise ValueError("Maximum paid shift length must cover the minimum.")
        if len({entry.week_start for entry in self.outside_plan_paid_minutes}) != len(self.outside_plan_paid_minutes):
            raise ValueError("An employee can have only one outside-plan paid-time entry per week.")
        if len({entry.day for entry in self.outside_plan_daily_paid_minutes}) != len(self.outside_plan_daily_paid_minutes):
            raise ValueError("An employee can have only one outside-plan paid-time entry per day.")
        if self.maximum_daily_paid_minutes is None and self.outside_plan_daily_paid_minutes:
            raise ValueError("A daily outside-plan ledger requires an explicit daily limit.")
        return self


class ProtectedShift(Eligibility):
    worker_id: WorkerId
    coverage_start: datetime
    coverage_end: datetime
    paid_start: datetime
    paid_end: datetime
    hourly_wage_cents: Wage

    @field_validator("coverage_start", "coverage_end", "paid_start", "paid_end", mode="before")
    @classmethod
    def explicit_datetime(cls, value):
        return Availability.explicit_datetime(value)

    @model_validator(mode="after")
    def endpoints(self):
        for stamp in (self.coverage_start, self.coverage_end, self.paid_start, self.paid_end):
            wall_clock(stamp)
        if not self.paid_start <= self.coverage_start < self.coverage_end <= self.paid_end:
            raise ValueError("Protected paid time must enclose its active shift.")
        return self


class NamedRoster(PolicyInput):
    timezone: Name
    workweek_start_weekday: Annotated[int, Field(ge=0, le=6, strict=True)]
    coverage_policy: Literal["required", "minimize_shortages"]
    workers: tuple[Worker, ...] = Field(min_length=1, max_length=80)
    required_skills_by_role: dict[Name, frozenset[Name]] = Field(default_factory=dict, max_length=100)
    protected_shifts: tuple[ProtectedShift, ...] = Field(default=(), max_length=250)

    @model_validator(mode="after")
    def references(self):
        worker_ids = {worker.worker_id for worker in self.workers}
        if len(worker_ids) != len(self.workers):
            raise ValueError("Worker IDs must be unique within a roster.")
        if len({protected_key(shift) for shift in self.protected_shifts}) != len(self.protected_shifts):
            raise ValueError("Protected shifts must be unique.")
        if any(week.week_start.weekday() != self.workweek_start_weekday
               for worker in self.workers for week in worker.outside_plan_paid_minutes):
            raise ValueError("Outside-plan paid minutes must use the configured workweek boundary.")
        return self


def wall_clock(value):
    if value.tzinfo is not None or value.second or value.microsecond or not 1900 <= value.year <= 2100:
        raise ValueError("Use unzoned local timestamps on whole minutes from 1900 through 2100.")


def local_offset(value, zone):
    # Round trips distinguish both skipped and duplicated wall-clock times.
    offsets = set()
    value = pd.Timestamp(value).to_pydatetime()
    for fold in (0, 1):
        aware = value.replace(tzinfo=zone, fold=fold)
        if aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == value:
            offsets.add(aware.utcoffset())
    return next(iter(offsets)) if len(offsets) == 1 else None


def paid_minutes(start, end):
    return (end - start) // timedelta(minutes=1)


def split_by_week(start, end, weekday):
    parts = []
    while start < end:
        first = start.date() - timedelta(days=(start.weekday() - weekday) % 7)
        boundary = datetime.combine(first + timedelta(days=7), time())
        stop = min(end, boundary)
        parts.append((first, paid_minutes(start, stop)))
        start = stop
    return tuple(parts)


def split_by_day(start, end):
    while start < end:
        day = start.date()
        stop = min(end, datetime.combine(day + timedelta(days=1), time()))
        yield day, paid_minutes(start, stop)
        start = stop


def protected_key(shift):
    return shift.worker_id, shift.location_id, shift.role_id, shift.coverage_start, shift.coverage_end


def merged_availability(worker):
    result = defaultdict(list)
    for window in sorted(worker.availability, key=lambda item: (item.location_id, item.start)):
        spans = result[window.location_id]
        if spans and window.start <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], window.end))
        else:
            spans.append((window.start, window.end))
    return result


@dataclass(frozen=True)
class Choice:
    worker_id: str
    location_id: str
    role_id: str
    coverage_start: datetime
    coverage_end: datetime
    paid_start: datetime
    paid_end: datetime
    hourly_wage_cents: int
    weeks: tuple[tuple[date, int], ...]
    protected: bool

    @property
    def cost_sixtieth_cents(self):
        return self.hourly_wage_cents * paid_minutes(self.paid_start, self.paid_end)


def allowed_shift(worker, start, end, spans):
    minutes = paid_minutes(start, end)
    return (worker.minimum_paid_shift_minutes <= minutes <= worker.maximum_paid_shift_minutes
            and any(a <= start and end <= b for a, b in spans))


def commitment_issue(shift, code):
    return {"code": code, "worker_id": shift.worker_id, "location_id": shift.location_id,
            "role_id": shift.role_id, "coverage_start": shift.coverage_start.isoformat(),
            "coverage_end": shift.coverage_end.isoformat(), "paid_start": shift.paid_start.isoformat(),
            "paid_end": shift.paid_end.isoformat()}


def committed_placements(req, constraints, roster, workers, spans, offset):
    caps = {(row.location_id, row.role_id, row.bucket_start): row.maximum_headcount
            for row in req.itertuples(index=False)}
    counts = defaultdict(int)
    choices, issues = [], []
    width = timedelta(minutes=constraints.bucket_minutes)
    for shift in roster.protected_shifts:
        worker = workers.get(shift.worker_id)
        width_minutes = paid_minutes(shift.coverage_start, shift.coverage_end)
        first = shift.coverage_start.hour * 60 + shift.coverage_start.minute
        start, end = shift.paid_start, shift.paid_end
        minutes = paid_minutes(start, end)
        if worker is None:
            code = "worker_missing"
        elif (Eligibility(location_id=shift.location_id, role_id=shift.role_id) not in worker.eligibility
              or not roster.required_skills_by_role.get(shift.role_id, frozenset()) <= worker.skills):
            code = "ineligible_worker"
        elif not any(a <= start and end <= b for a, b in spans[shift.worker_id][shift.location_id]):
            code = "unavailable_worker"
        elif (not constraints.minimum_hours * 60 <= minutes <= constraints.maximum_hours * 60
              or not worker.minimum_paid_shift_minutes <= minutes <= worker.maximum_paid_shift_minutes
              or paid_minutes(start, shift.coverage_start) < constraints.pre_shift_buffer_minutes
              or paid_minutes(shift.coverage_end, end) < constraints.post_shift_buffer_minutes):
            code = "paid_time_rule_changed"
        elif first % constraints.start_increment_minutes or width_minutes % constraints.bucket_minutes:
            code = "operating_grid_changed"
        elif offset(start) is None or offset(start) != offset(end - timedelta(microseconds=1)):
            code = "ambiguous_local_paid_time"
        else:
            cells = [(shift.location_id, shift.role_id, stamp) for stamp in
                     pd.date_range(shift.coverage_start, shift.coverage_end, freq=width, inclusive="left")]
            if any(cell not in caps for cell in cells):
                issues.append(commitment_issue(shift, "operating_grid_changed"))
                continue
            weeks = split_by_week(start, end, roster.workweek_start_weekday)
            choices.append(Choice(shift.worker_id, shift.location_id, shift.role_id, shift.coverage_start,
                                  shift.coverage_end, start, end, shift.hourly_wage_cents, weeks, True))
            for cell in cells:
                counts[cell] += 1
            continue
        issues.append(commitment_issue(shift, code))

    overlapping = {index for clique in overlap_groups(choices) for index in clique}
    issues.extend(commitment_issue(choices[index], "overlapping_commitments") for index in sorted(overlapping))
    for item in choices:
        cells = ((item.location_id, item.role_id, stamp) for stamp in
                 pd.date_range(item.coverage_start, item.coverage_end, freq=width, inclusive="left"))
        if any(counts[cell] > caps[cell] for cell in cells):
            issues.append(commitment_issue(item, "protected_role_cap_exceeded"))
    return choices, issues


def placements(req, constraints, roster, zone):
    workers = {worker.worker_id: worker for worker in roster.workers}
    spans = {identifier: merged_availability(worker) for identifier, worker in workers.items()}
    offsets = {}

    def offset(stamp):
        if stamp not in offsets:
            offsets[stamp] = local_offset(stamp, zone)
        return offsets[stamp]

    width = timedelta(minutes=constraints.bucket_minutes)
    for stamp in req.bucket_start.drop_duplicates():
        if offset(stamp) is None or offset(stamp) != offset(stamp + width - timedelta(microseconds=1)):
            raise ValueError("The operating grid includes an ambiguous or skipped local paid-time interval.")
    choices, issues = committed_placements(req, constraints, roster, workers, spans, offset)
    if issues:
        return choices, issues
    existing = {protected_key(shift) for shift in choices}
    eligible = defaultdict(list)
    for worker in workers.values():
        for site, role in sorted({(item.location_id, item.role_id) for item in worker.eligibility}):
            if spans[worker.worker_id][site] and roster.required_skills_by_role.get(role, frozenset()) <= worker.skills:
                eligible[site, role].append((worker, spans[worker.worker_id][site]))

    for template in candidate_shifts(req, constraints).itertuples(index=False):
        if not eligible[template.location_id, template.role_id]:
            continue
        start, end = template.shift_start, template.shift_end
        if offset(start) is None or offset(start) != offset(end - timedelta(microseconds=1)):
            continue
        weeks = split_by_week(start.to_pydatetime(), end.to_pydatetime(), roster.workweek_start_weekday)
        for worker, windows in eligible[template.location_id, template.role_id]:
            if not allowed_shift(worker, start, end, windows):
                continue
            item = Choice(worker.worker_id, template.location_id, template.role_id,
                          template.coverage_start, template.coverage_end, start, end,
                          worker.hourly_wage_cents, weeks, False)
            if protected_key(item) in existing:
                continue
            choices.append(item)
            if len(choices) > MAX_CHOICES:
                raise ValueError("The named candidate count exceeds the experimental limit. Reduce scope or restrict availability.")
    return choices, []


def exact_weights(req, fixed):
    weights = []
    for value in req.shortage_weight:
        scaled = Decimal(str(value)) * 10_000
        if scaled > 10_000_000 or scaled != scaled.to_integral_value():
            raise ValueError("Experimental shortage weights accept values up to 1,000 with four decimal places.")
        weights.append(int(scaled))
    return weights + [10_000] * len(fixed)


def overlap_groups(choices):
    """A paid-start clique covers every possible simultaneous pair."""
    by_worker = defaultdict(list)
    for i, shift in enumerate(choices):
        by_worker[shift.worker_id].append((i, shift))
    for worker_choices in by_worker.values():
        active = []
        starts = sorted(worker_choices, key=lambda pair: pair[1].paid_start)
        for stamp, chunk in groupby(starts, lambda pair: pair[1].paid_start):
            active = [pair for pair in active if pair[1].paid_end > stamp]
            active.extend(chunk)
            if len(active) > 1:
                yield [i for i, _ in active]


class ConstraintBook:
    def __init__(self):
        self.rows, self.cols, self.values, self.lower, self.upper = [], [], [], [], []

    def add(self, indexes, lower, upper, values=None):
        self.rows.extend([len(self.lower)] * len(indexes))
        self.cols.extend(indexes)
        self.values.extend([1] * len(indexes) if values is None else values)
        self.lower.append(lower)
        self.upper.append(upper)
        if len(self.values) > MAX_MATRIX_ENTRIES:
            raise ValueError("The experimental roster matrix is too large. Reduce scope or restrict availability.")

    def constraint(self, size):
        matrix = coo_matrix((self.values, (self.rows, self.cols)), shape=(len(self.lower), size)).tocsr()
        return LinearConstraint(matrix, self.lower, self.upper)


def incidence(choices, req, fixed, width):
    ordinary_cells = {(row.location_id, row.role_id, row.bucket_start): i
                      for i, row in enumerate(req.itertuples(index=False))}
    by_site = defaultdict(list)
    ordinary = [[] for _ in range(len(req))]
    size = 0
    for i, shift in enumerate(choices):
        by_site[shift.location_id].append((i, shift))
        stamps = pd.date_range(shift.coverage_start, shift.coverage_end, freq=width, inclusive="left")
        size += len(stamps)
        if size > MAX_MATRIX_ENTRIES:
            raise ValueError("The experimental roster matrix is too large. Reduce scope or restrict availability.")
        for stamp in stamps:
            ordinary[ordinary_cells[shift.location_id, shift.role_id, stamp]].append(i)
    fixed_rows = []
    for row in fixed.itertuples(index=False):
        members = [i for i, shift in by_site[row.location_id] if shift.role_id in row.eligible_roles
                   and shift.coverage_start <= row.bucket_start and shift.coverage_end >= row.coverage_until]
        size += len(members)
        if size > MAX_MATRIX_ENTRIES:
            raise ValueError("The experimental roster matrix is too large. Reduce scope or restrict availability.")
        fixed_rows.append(members)
    return ordinary, fixed_rows


def solve_placements(choices, req, fixed, ordinary, fixed_rows, roster, ledger, daily, budget_cents):
    shortage_authorized = roster.coverage_policy == "minimize_shortages"
    weights = exact_weights(req, fixed) if shortage_authorized else []
    floors = [int(x) for x in [*req.required_headcount, *fixed.minimum_headcount]]
    k = len(choices)
    if not k:
        if not shortage_authorized and any(floors):
            return "infeasible", None, None
        return "optimal", [], None
    shortage_count = len(floors) if shortage_authorized else 0
    size = k + shortage_count
    book = ConstraintBook()
    for i, (members, floor) in enumerate(zip(ordinary + fixed_rows, floors)):
        with_shortage = [*members, k + i] if shortage_authorized else members
        book.add(with_shortage, floor, np.inf)
    for members, cap in zip(ordinary, req.maximum_headcount):
        if np.isfinite(cap):
            book.add(members, -np.inf, cap)
    for clique in overlap_groups(choices):
        book.add(clique, -np.inf, 1)
    weekly_coefficients = defaultdict(list)
    for i, shift in enumerate(choices):
        for week, minutes in shift.weeks:
            weekly_coefficients[shift.worker_id, week].append((i, minutes))
    for key, entries in weekly_coefficients.items():
        booked, maximum = ledger[key]
        indexes, minutes = zip(*entries)
        book.add(indexes, -np.inf, maximum - booked, minutes)
    daily_coefficients = defaultdict(list)
    daily_workers = {worker for worker, _ in daily}
    for index, shift in enumerate(choices):
        if shift.worker_id in daily_workers:
            for day, minutes in split_by_day(shift.paid_start, shift.paid_end):
                daily_coefficients[shift.worker_id, day].append((index, minutes))
    for key, entries in daily_coefficients.items():
        booked, maximum = daily[key]
        indexes, minutes = zip(*entries)
        book.add(indexes, -np.inf, maximum - booked, minutes)

    matrix = book.constraint(size)
    bounds = Bounds([int(item.protected) for item in choices] + [0] * shortage_count,
                    [1] * k + (floors if shortage_authorized else []))
    integrality = np.ones(size, dtype=np.uint8)
    deadline = monotonic() + TIME_LIMIT_SECONDS

    def solve(cost, linear_constraints):
        remaining = deadline - monotonic()
        if remaining <= 0:
            return "solver_limit", None
        result = milp(np.asarray(cost, dtype=float), integrality=integrality, bounds=bounds,
                      constraints=linear_constraints, options={"time_limit": remaining, "mip_rel_gap": 0.0})
        if result.success:
            return "optimal", result
        return {1: "solver_limit", 2: "infeasible"}.get(result.status, "solver_error"), None

    wages = [item.cost_sixtieth_cents for item in choices]
    wage_objective = wages + [0] * shortage_count
    constraints = [matrix]
    if budget_cents is not None:
        constraints.append(LinearConstraint(np.array([wage_objective]), -np.inf, 60 * budget_cents))

    def failure(status):
        if status != "infeasible" or budget_cents is None:
            return status, None, None
        uncapped_status, uncapped = solve(wage_objective, [matrix])
        if uncapped is None:
            return ("infeasible" if uncapped_status == "infeasible" else "budget_infeasible"), None, None
        minimum = sum(wage for wage, bit in zip(wages, uncapped.x) if round(bit) == 1)
        if (not np.allclose(uncapped.x, np.rint(uncapped.x), atol=1e-7, rtol=0)
                or abs(minimum - uncapped.fun) >= 0.5 or minimum <= 60 * budget_cents):
            raise RuntimeError("The solver did not reconcile the proved minimum budget.")
        return "budget_infeasible", None, minimum

    optimum = None
    if shortage_authorized and any(weights):
        shortage_objective = [0] * k + weights
        status, first = solve(shortage_objective, constraints)
        if first is None:
            return failure(status)
        optimum = int(round(first.fun))
        constraints.append(LinearConstraint(np.array([shortage_objective]), -np.inf, optimum))
    status, second = solve(wage_objective, constraints)
    if second is None:
        return failure("solver_error" if optimum is not None and status == "infeasible" else status)
    if not np.allclose(second.x, np.rint(second.x), atol=1e-7, rtol=0):
        raise RuntimeError("The experimental solver returned a nonintegral assignment.")
    selected = [i for i, bit in enumerate(second.x[:k]) if round(bit) == 1]
    held = {i for i, item in enumerate(choices) if item.protected}
    actual_wages = sum(wages[i] for i in selected)
    if not held.issubset(selected) or abs(actual_wages - second.fun) >= 0.5:
        raise RuntimeError("The experimental solver did not reconcile protected assignments and wages.")
    if budget_cents is not None and actual_wages > budget_cents * 60:
        raise RuntimeError("The solver returned an assignment above its exact wage budget.")
    chosen = set(selected)
    realized = [max(0, floor - len(chosen.intersection(members)))
                for floor, members in zip(floors, ordinary + fixed_rows)]
    if (optimum is not None and sum(w * gap for w, gap in zip(weights, realized)) != optimum
            or not shortage_authorized and any(realized)):
        raise RuntimeError("The experimental solver did not reconcile the coverage objective.")
    return "optimal", selected, None


def unavailable(status, reason, *, code=None, **details):
    return {"status": STATUSES[status], "solver_status": status, "experimental": True,
            "code": code or status, "reason": reason, **details}


def budget_details(limit, committed, *, total=None, minimum=None):
    result = {"limit_cents": limit, "committed_wage_cent_minutes": committed}
    if total is not None:
        result["total_wage_cent_minutes"] = total
    if minimum is not None:
        minimum_cents = (minimum + 59) // 60
        result.update(minimum_wage_cent_minutes=minimum, minimum_budget_cents=minimum_cents,
                      additional_budget_cents=max(0, minimum_cents - limit))
    return result


def daily_paid_time(roster, choices, weekly):
    workers = {worker.worker_id: worker for worker in roster.workers if worker.maximum_daily_paid_minutes is not None}
    affected = defaultdict(set)
    for shift in choices:
        if shift.worker_id in workers:
            affected[shift.worker_id].update(day for day, _ in split_by_day(shift.paid_start, shift.paid_end))
    daily = {}
    for identifier, worker in workers.items():
        outside = {row.day: row.outside_plan_paid_minutes for row in worker.outside_plan_daily_paid_minutes}
        if not affected[identifier] <= outside.keys():
            raise ValueError("For a daily limit, declare outside-plan paid minutes, including zeros, on every affected day.")
        by_week = defaultdict(int)
        for day, minutes in outside.items():
            week = day - timedelta(days=(day.weekday() - roster.workweek_start_weekday) % 7)
            by_week[week] += minutes
        if any((identifier, week) in weekly and minutes > weekly[identifier, week][0]
               for week, minutes in by_week.items()):
            raise ValueError("Declared daily outside-plan minutes cannot exceed their containing weekly outside-plan total.")
        daily.update({(identifier, day): (outside[day], worker.maximum_daily_paid_minutes)
                      for day in sorted(affected[identifier])})
    return daily


def solve_named(requirements: pd.DataFrame, roster: NamedRoster, constraints: ShiftConstraints,
                fixed_coverage: pd.DataFrame | None = None, *, budget_cents: int | None = None) -> dict:
    """Select integer named assignments with a hard or explicitly soft coverage policy."""
    if budget_cents is not None:
        if (isinstance(budget_cents, (bool, np.bool_)) or not isinstance(budget_cents, Integral)
                or not 0 <= budget_cents <= MAX_BUDGET_CENTS):
            raise ValueError(f"Supply a whole-cent wage budget from 0 through {MAX_BUDGET_CENTS}.")
        budget_cents = int(budget_cents)
    if requirements.empty or len(requirements) > MAX_GRID_ROWS:
        raise ValueError("Supply a nonempty approved grid with at most 5,000 location/time/role rows.")
    if constraints.bucket_minutes < 15 or constraints.maximum_hours > 24:
        raise ValueError("Experimental named schedules require buckets of at least 15 minutes and shifts of at most 24 paid hours.")
    req = validate_requirements(requirements, constraints)
    if set(roster.required_skills_by_role) - set(req.role_id):
        raise ValueError("A declared skill requirement refers to an unknown role in the selected grid.")
    fixed = validate_fixed_coverage(fixed_coverage, constraints)
    if len(req) * int(constraints.maximum_hours * 60 / constraints.bucket_minutes) > MAX_TEMPLATES:
        raise ValueError("Reduce the experimental scope before generating shift templates.")
    if len(fixed) > MAX_GRID_ROWS:
        raise ValueError("The named experiment supports at most 5,000 fixed coverage rows.")
    if req.required_headcount.gt(1_000).any() or fixed.minimum_headcount.gt(1_000).any():
        raise ValueError("Experimental named coverage rows support a maximum requirement of 1,000.")
    start, end = req.bucket_start.min(), req.bucket_start.max()
    wall_clock(start)
    wall_clock(end)
    if (end.date() - start.date()).days >= MAX_DAYS:
        raise ValueError("Experimental named schedule scopes may contain at most 31 calendar dates.")
    known = set(zip(req.location_id, req.role_id, req.bucket_start))
    if any((row.location_id, role, row.bucket_start) not in known for row in fixed.itertuples(index=False)
           for role in row.eligible_roles):
        raise ValueError("Fixed coverage references a role outside the approved location/time grid.")
    try:
        zone = ZoneInfo(roster.timezone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("Supply a valid IANA timezone for the roster.") from error
    width = pd.Timedelta(minutes=constraints.bucket_minutes)
    choices, issues = placements(req, constraints, roster, zone)
    if issues:
        return unavailable("infeasible", "Approved assignments conflict with current workforce or operating rules.",
                           code="protected_commitment_conflict", conflicts=issues)
    protected = [item for item in choices if item.protected]
    lower = start - pd.Timedelta(minutes=constraints.pre_shift_buffer_minutes)
    upper = end + width + pd.Timedelta(minutes=constraints.post_shift_buffer_minutes)
    weeks = {week for week, _ in split_by_week(lower.to_pydatetime(), upper.to_pydatetime(),
                                               roster.workweek_start_weekday)}
    weeks.update(week for item in protected for week, _ in item.weeks)
    ledger = {}
    for worker in roster.workers:
        supplied = {row.week_start: row.outside_plan_paid_minutes for row in worker.outside_plan_paid_minutes}
        if not weeks <= supplied.keys():
            raise ValueError("Declare outside-plan paid minutes, including explicit zeros, for every affected workweek and worker.")
        for week in sorted(weeks):
            ledger[worker.worker_id, week] = supplied[week], worker.maximum_weekly_paid_minutes
    daily = daily_paid_time(roster, choices, ledger)
    if any(prior > limit for prior, limit in ledger.values()):
        return unavailable("infeasible", "Declared outside-plan paid time already exceeds a weekly limit.",
                           code="workforce_infeasible")
    protected_weekly = defaultdict(int)
    protected_daily = defaultdict(int)
    for item in protected:
        for week, minutes in item.weeks:
            protected_weekly[item.worker_id, week] += minutes
        for day, minutes in split_by_day(item.paid_start, item.paid_end):
            protected_daily[item.worker_id, day] += minutes
    issues = [commitment_issue(item, "protected_weekly_limit_exceeded") for item in protected
              if any(protected_weekly[item.worker_id, week] + ledger[item.worker_id, week][0]
                     > ledger[item.worker_id, week][1] for week, _ in item.weeks)]
    if issues:
        return unavailable("infeasible", "Approved assignments and outside-plan time exceed a weekly limit.",
                           code="protected_commitment_conflict", conflicts=issues)
    excessive_daily = {key for key, (prior, limit) in daily.items() if prior + protected_daily[key] > limit}
    issues = [commitment_issue(item, "protected_daily_limit_exceeded") for item in protected
              if any((item.worker_id, day) in excessive_daily for day, _ in split_by_day(item.paid_start, item.paid_end))]
    if issues:
        return unavailable("infeasible", "Approved assignments and outside-plan time exceed a daily limit.",
                           code="protected_commitment_conflict", conflicts=issues)
    if excessive_daily:
        return unavailable("infeasible", "Declared outside-plan paid time already exceeds a daily limit.",
                           code="workforce_infeasible")
    committed_wages = sum(item.cost_sixtieth_cents for item in protected)
    ordinary, fixed_rows = incidence(choices, req, fixed, width)
    status, selected, minimum = solve_placements(choices, req, fixed, ordinary, fixed_rows, roster, ledger, daily,
                                                budget_cents)
    if selected is None:
        reason = {
            "infeasible": "No roster meets the selected coverage policy, protected shifts and hard workforce limits.",
            "budget_infeasible": "No roster satisfies the hard paid-wage budget and coverage policy.",
            "solver_error": "The solver did not establish a valid optimum.",
            "solver_limit": "The experimental solver reached its time limit before verifying an optimum.",
        }[status]
        details = {} if budget_cents is None else {"budget": budget_details(budget_cents, committed_wages, minimum=minimum)}
        if budget_cents is not None and committed_wages > budget_cents * 60:
            return unavailable("infeasible", "Approved assignments alone exceed the hard paid-wage budget.",
                               code="protected_wages_exceed_cap", **details)
        if status == "budget_infeasible":
            return unavailable("infeasible", reason, code=status, **details)
        return unavailable(status, reason, code="workforce_infeasible" if status == "infeasible" else status, **details)

    chosen = set(selected)
    for table, members, required in ((req, ordinary, "required_headcount"), (fixed, fixed_rows, "minimum_headcount")):
        table["scheduled_headcount"] = [len(chosen.intersection(row)) for row in members]
        table["shortage_headcount"] = (table[required] - table["scheduled_headcount"]).clip(lower=0)
    if req.scheduled_headcount.gt(req.maximum_headcount).any():
        raise RuntimeError("A named assignment exceeded its approved active role cap.")
    columns = ["worker_id", "location_id", "role_id", "coverage_start", "coverage_end", "shift_start", "shift_end",
               "headcount", "paid_minutes", "paid_hours", "active_hours", "hourly_cost", "hourly_wage_cents",
               "estimated_labor_cost", "labor_cost_sixtieth_cents", "protected"]
    assignments, totals, endings = [], defaultdict(int), {}
    daily_totals = defaultdict(int)
    for shift in sorted((choices[i] for i in selected), key=lambda item: (item.worker_id, item.paid_start)):
        if shift.worker_id in endings and shift.paid_start < endings[shift.worker_id]:
            raise RuntimeError("A named assignment overlapped another paid interval.")
        endings[shift.worker_id] = shift.paid_end
        for week, minutes in shift.weeks:
            totals[shift.worker_id, week] += minutes
        for day, minutes in split_by_day(shift.paid_start, shift.paid_end):
            key = shift.worker_id, day
            if key in daily:
                daily_totals[key] += minutes
        minutes = paid_minutes(shift.paid_start, shift.paid_end)
        assignments.append((shift.worker_id, shift.location_id, shift.role_id, shift.coverage_start,
                            shift.coverage_end, shift.paid_start, shift.paid_end, 1, minutes, minutes / 60,
                            paid_minutes(shift.coverage_start, shift.coverage_end) / 60, shift.hourly_wage_cents / 100,
                            shift.hourly_wage_cents, shift.cost_sixtieth_cents / 6000,
                            shift.cost_sixtieth_cents, shift.protected))

    if any(prior + totals[key] > limit for key, (prior, limit) in ledger.items()):
        raise RuntimeError("A named assignment exceeded its approved weekly paid-time limit.")
    if any(prior + daily_totals[key] > limit for key, (prior, limit) in daily.items()):
        raise RuntimeError("A named assignment exceeded its approved daily paid-time limit.")
    shifts = pd.DataFrame(assignments, columns=columns)
    result = plan_result(shifts, req, fixed, "optimal")
    exact_cost = int(shifts.labor_cost_sixtieth_cents.sum())
    if budget_cents is not None:
        result["budget"] = budget_details(budget_cents, committed_wages, total=exact_cost)
    if daily:
        result["daily_paid_minutes"] = [
            {"worker_id": key[0], "day": key[1].isoformat(), "outside_plan": prior,
             "scheduled": daily_totals[key], "total": prior + daily_totals[key], "maximum": limit}
            for key, (prior, limit) in sorted(daily.items())
        ]
    return {**result, "status": "OPTIMAL_EXPERIMENTAL_NAMED_SCHEDULE", "experimental": True,
            "estimated_labor_cost": exact_cost / 6000, "labor_cost_sixtieth_cents": exact_cost,
            "coverage_policy": roster.coverage_policy, "candidate_count": len(choices),
            "weekly_paid_minutes": [
                {"worker_id": key[0], "week_start": key[1].isoformat(), "outside_plan": prior,
                 "scheduled": totals[key], "total": prior + totals[key], "maximum": limit}
                for key, (prior, limit) in sorted(ledger.items())
            ]}

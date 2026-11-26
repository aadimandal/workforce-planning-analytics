"""Experimental, exact paid-time assignment for a bounded named roster."""
from __future__ import annotations

from bisect import bisect_left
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
from scipy.optimize import Bounds, LinearConstraint
from job_cancellation import cancellable_milp as milp
from scipy.sparse import coo_matrix

from staffing_optimizer import (
    ShiftConstraints, candidate_shifts, plan_result, validate_fixed_coverage, validate_requirements,
)
from .feasibility import capacity_evidence, outside_time_conflicts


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


class PaidInterval(PolicyInput):
    start: datetime
    end: datetime

    @field_validator("start", "end", mode="before")
    @classmethod
    def explicit_datetime(cls, value):
        return Availability.explicit_datetime(value)

    @model_validator(mode="after")
    def chronology(self):
        wall_clock(self.start)
        wall_clock(self.end)
        if self.start >= self.end:
            raise ValueError("A paid interval or reviewed evidence window must end after it starts.")
        return self


class RestEvidence(PaidInterval):
    minimum_minutes: Annotated[int, Field(ge=0, le=1440, strict=True)]
    outside_plan_paid_intervals: tuple[PaidInterval, ...] = Field(default=(), max_length=128)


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
    minimum_rest_by_worker: dict[WorkerId, RestEvidence] = Field(default_factory=dict, max_length=80)

    @model_validator(mode="after")
    def references(self):
        worker_ids = {worker.worker_id for worker in self.workers}
        if len(worker_ids) != len(self.workers):
            raise ValueError("Worker IDs must be unique within a roster.")
        if self.minimum_rest_by_worker.keys() - worker_ids:
            raise ValueError("Minimum rest refers to an unknown worker ID.")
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


def assignment_identity(shift):
    return (*protected_key(shift), shift.paid_start, shift.paid_end)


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


def overlap_groups(choices, rest_clock=None):
    """A paid-start clique covers every possible overlap of the chosen time intervals."""
    by_worker = defaultdict(list)
    for index, shift in enumerate(choices):
        clock = rest_clock.get(shift) if rest_clock else None
        start, end = clock if clock is not None else (shift.paid_start, shift.paid_end)
        by_worker[shift.worker_id].append((index, start, end))
    for intervals in by_worker.values():
        active = []
        starts = sorted(intervals, key=lambda interval: interval[1])
        for stamp, chunk in groupby(starts, lambda interval: interval[1]):
            active = [interval for interval in active if interval[2] > stamp]
            active.extend(chunk)
            if len(active) > 1:
                yield [index for index, _, _ in active]


def rest_boundary(stamp, zone):
    offset = local_offset(stamp, zone)
    if offset is None:
        raise ValueError("Rest evidence requires unambiguous timestamps at the review boundaries.")
    return stamp - offset


def rest_interval(start, end, zone):
    begin = rest_boundary(start, zone)
    reference = end - timedelta(microseconds=1)
    return begin, rest_boundary(reference, zone) + timedelta(microseconds=1)


def review_rest_evidence(choices, roster, zone, lower, upper, ledger):
    if not roster.minimum_rest_by_worker:
        return choices, {}, []
    workers = {worker.worker_id: worker for worker in roster.workers}
    covered = defaultdict(list)
    for shift in choices:
        if shift.worker_id in roster.minimum_rest_by_worker:
            covered[shift.worker_id].append(shift)
    policies = {}
    for identifier, policy in roster.minimum_rest_by_worker.items():
        paid_dates = covered[identifier]
        begin = min((shift.paid_start for shift in paid_dates), default=lower)
        end = max((shift.paid_end for shift in paid_dates), default=upper)
        first, last = rest_interval(begin, end, zone)
        rest = timedelta(minutes=policy.minimum_minutes)
        if rest_boundary(policy.start, zone) > first - rest or rest_boundary(policy.end, zone) < last + rest:
            raise ValueError("Review outside-plan assignment evidence for the selected paid scope plus the required rest on both sides.")
        totals = defaultdict(int)
        windows = []
        for interval in policy.outside_plan_paid_intervals:
            start, stop = rest_interval(interval.start, interval.end, zone)
            if (not policy.start <= interval.start < interval.end <= policy.end
                    or stop - start != interval.end - interval.start or stop - start > timedelta(days=1)):
                raise ValueError("Outside-plan paid intervals must be inside the reviewed window, at most 24 hours, and have a stable local UTC offset.")
            for week, minutes in split_by_week(interval.start, interval.end, roster.workweek_start_weekday):
                totals[week] += minutes
            windows.append((start, stop))
        windows.sort()
        if any(next_start < end for (_, end), (next_start, _) in zip(windows, windows[1:])):
            raise ValueError("Outside-plan paid intervals for the same employee cannot overlap.")
        declared = {row.week_start: row.outside_plan_paid_minutes for row in workers[identifier].outside_plan_paid_minutes}
        weeks = totals.keys() | {week for who, week in ledger if who == identifier}
        if any(week not in declared or totals[week] != declared[week] for week in weeks):
            raise ValueError("Outside-plan paid intervals must reconcile with declared weekly paid time for each affected workweek.")
        policies[identifier] = rest, windows, [start for start, _ in windows]

    allowed, projection, issues = [], {}, []
    for shift in choices:
        if shift.worker_id in policies:
            rest, outside, starts = policies[shift.worker_id]
            first, last = rest_interval(shift.paid_start, shift.paid_end, zone)
            index = bisect_left(starts, first)
            if (index > 0 and first < outside[index - 1][1] + rest
                    or index < len(outside) and last + rest > outside[index][0]):
                if shift.protected:
                    issues.append(commitment_issue(shift, "protected_rest_conflict_with_outside_plan"))
                continue
            projection[shift] = first, last + rest
        allowed.append(shift)
    protected = [shift for shift in allowed if shift.protected]
    conflicts = {index for group in overlap_groups(protected, projection) for index in group}
    issues.extend(commitment_issue(protected[index], "protected_minimum_rest_conflict") for index in sorted(conflicts))
    return allowed, projection, issues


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


def solve_placements(choices, req, fixed, ordinary, fixed_rows, roster, ledger, daily, wage_ceiling,
                     repair_reference, outstanding_wage_cent_minutes, rest_clock, *, cost_first,
                     worker_first, maximum_edits, maximum_affected, minimum_retained, solve_deadline):
    shortage_authorized = roster.coverage_policy == "minimize_shortages"
    weights = exact_weights(req, fixed) if shortage_authorized else []
    floors = [int(x) for x in [*req.required_headcount, *fixed.minimum_headcount]]
    k = len(choices)
    if not k:
        if not shortage_authorized and any(floors):
            return "infeasible", None, None
        if maximum_edits is not None and len(repair_reference) > maximum_edits:
            return "assignment_limit_infeasible", None, None
        if minimum_retained or (maximum_affected is not None
                                and len({key[0] for key in repair_reference}) > maximum_affected):
            return "stability_limit_infeasible", None, None
        if wage_ceiling is not None and outstanding_wage_cent_minutes > wage_ceiling:
            return "budget_infeasible", None, outstanding_wage_cent_minutes
        return "optimal", [], None
    shortage_count = len(floors) if shortage_authorized else 0
    size = k + shortage_count
    by_assignment = {assignment_identity(item): index for index, item in enumerate(choices)} if repair_reference is not None else {}
    retained_positions = [index for key, index in by_assignment.items() if key in repair_reference]
    if minimum_retained is not None and minimum_retained > len(retained_positions):
        return "stability_limit_infeasible", None, None
    book = ConstraintBook()
    for i, (members, floor) in enumerate(zip(ordinary + fixed_rows, floors)):
        with_shortage = [*members, k + i] if shortage_authorized else members
        book.add(with_shortage, floor, np.inf)
    for members, cap in zip(ordinary, req.maximum_headcount):
        if np.isfinite(cap):
            book.add(members, -np.inf, cap)
    for clique in overlap_groups(choices, rest_clock):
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

    changed_workers = {}
    forced_workers = set()
    if worker_first or maximum_affected is not None:
        additions, retentions = defaultdict(list), defaultdict(list)
        for key, index in by_assignment.items():
            (retentions if key in repair_reference else additions)[key[0]].append(index)
        forced_workers = {key[0] for key in repair_reference - by_assignment.keys()}
        worker_ids = sorted(additions.keys() | retentions.keys() | forced_workers)
        changed_workers = {worker: size + offset for offset, worker in enumerate(worker_ids)}
        size += len(worker_ids)
        for worker, indicator in changed_workers.items():
            if worker in forced_workers:
                continue
            removed_if_absent, added_if_selected = retentions[worker], additions[worker]
            for index in removed_if_absent:
                book.add([index, indicator], 1, np.inf)
            for index in added_if_selected:
                book.add([index, indicator], -np.inf, 0, [1, -1])
            # The indicator is also zero when all of this employee's assignments stay intact.
            book.add([indicator, *removed_if_absent, *added_if_selected], -np.inf, len(removed_if_absent),
                     [1] * (1 + len(removed_if_absent)) + [-1] * len(added_if_selected))
    if maximum_affected is not None:
        book.add(list(changed_workers.values()), -np.inf, maximum_affected)
    if minimum_retained is not None:
        book.add(retained_positions, minimum_retained, np.inf)

    matrix = book.constraint(size)
    bounds = Bounds([int(item.protected) for item in choices] + [0] * shortage_count
                    + [int(worker in forced_workers) for worker in changed_workers],
                    [1] * k + (floors if shortage_authorized else []) + [1] * len(changed_workers))
    integrality = np.ones(size, dtype=np.uint8)
    deadline = monotonic() + TIME_LIMIT_SECONDS
    if solve_deadline is not None:
        deadline = min(deadline, solve_deadline)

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
    wage_objective = wages + [0] * (size - k)
    edit_coefficients = ([-1 if assignment_identity(item) in repair_reference else 1 for item in choices]
                         if repair_reference is not None else None)
    edit_objective = edit_coefficients + [0] * (size - k) if edit_coefficients is not None else None
    hard_constraints = [matrix]
    if maximum_edits is not None:
        hard_constraints.append(LinearConstraint(np.array([edit_objective]), -np.inf,
                                                 maximum_edits - len(repair_reference)))
    constraints = list(hard_constraints)
    available = None if wage_ceiling is None else wage_ceiling - outstanding_wage_cent_minutes
    if wage_ceiling is not None:
        constraints.append(LinearConstraint(np.array([wage_objective]), -np.inf, available))

    def failure(status):
        if status != "infeasible":
            return status, None, None
        uncapped_failure = (
            "stability_limit_infeasible" if maximum_affected is not None or minimum_retained is not None
            else "assignment_limit_infeasible" if maximum_edits is not None else "infeasible"
        )
        if wage_ceiling is None:
            return uncapped_failure, None, None
        uncapped_status, uncapped = solve(wage_objective, hard_constraints)
        if uncapped is None:
            return (uncapped_failure if uncapped_status == "infeasible" else "budget_infeasible"), None, None
        minimum = sum(wage for wage, bit in zip(wages, uncapped.x) if round(bit) == 1)
        if (not np.allclose(uncapped.x, np.rint(uncapped.x), atol=1e-7, rtol=0)
                or abs(minimum - uncapped.fun) >= 0.5 or minimum <= available):
            raise RuntimeError("The solver did not reconcile the proved minimum budget.")
        return "budget_infeasible", None, minimum + outstanding_wage_cent_minutes

    optimum = None
    if shortage_authorized and any(weights):
        shortage_objective = [0] * k + weights + [0] * len(changed_workers)
        status, first = solve(shortage_objective, constraints)
        if first is None:
            return failure(status)
        optimum = int(round(first.fun))
        constraints.append(LinearConstraint(np.array([shortage_objective]), -np.inf, optimum))
    affected_optimum = None
    if worker_first:
        worker_objective = [0] * (k + shortage_count) + [1] * len(changed_workers)
        status, proposal = solve(worker_objective, constraints)
        if proposal is None:
            return failure("solver_error" if optimum is not None and status == "infeasible" else status)
        affected_optimum = int(round(proposal.fun))
        constraints.append(LinearConstraint(np.array([worker_objective]), -np.inf, affected_optimum))
    disruption_optimum = None
    # Adding |reference| to this signed objective gives exactly the symmetric difference.
    if edit_objective is not None and not cost_first:
        status, proposal = solve(edit_objective, constraints)
        if proposal is None:
            optimized = optimum is not None or affected_optimum is not None
            return failure("solver_error" if optimized and status == "infeasible" else status)
        disruption_optimum = int(round(proposal.fun))
        constraints.append(LinearConstraint(np.array([edit_objective]), -np.inf, disruption_optimum))
    status, final = solve(wage_objective, constraints)
    if final is None:
        optimized = optimum is not None or disruption_optimum is not None
        return failure("solver_error" if optimized and status == "infeasible" else status)
    wage_objective_value = final.fun
    if cost_first:
        constraints.append(LinearConstraint(np.array([wage_objective]), -np.inf, int(round(wage_objective_value))))
        status, final = solve(edit_objective, constraints)
        if final is None:
            return ("solver_error" if status == "infeasible" else status), None, None
        disruption_optimum = int(round(final.fun))
    if not np.allclose(final.x, np.rint(final.x), atol=1e-7, rtol=0):
        raise RuntimeError("The experimental solver returned a nonintegral assignment.")
    selected = [i for i, bit in enumerate(final.x[:k]) if round(bit) == 1]
    held = {i for i, item in enumerate(choices) if item.protected}
    actual_wages = sum(wages[i] for i in selected)
    if not held.issubset(selected) or abs(actual_wages - wage_objective_value) >= 0.5:
        raise RuntimeError("The experimental solver did not reconcile protected assignments and wages.")
    if available is not None and actual_wages > available:
        raise RuntimeError("The solver returned an assignment above its exact wage budget.")
    if disruption_optimum is not None and sum(edit_coefficients[i] for i in selected) != disruption_optimum:
        raise RuntimeError("The solver did not reconcile the integer schedule disruption objective.")
    if maximum_edits is not None and len(repair_reference) + sum(edit_coefficients[i] for i in selected) > maximum_edits:
        raise RuntimeError("The solver returned a schedule above its assignment-change limit.")
    if changed_workers or minimum_retained is not None:
        assignments = {assignment_identity(choices[i]) for i in selected}
        actual_affected = {key[0] for key in assignments ^ repair_reference}
        if (changed_workers and actual_affected != {worker for worker, index in changed_workers.items() if round(final.x[index])}
                or affected_optimum is not None and len(actual_affected) != affected_optimum
                or maximum_affected is not None and len(actual_affected) > maximum_affected):
            raise RuntimeError("The solver did not reconcile the affected-employee objective or limit.")
        if minimum_retained is not None and len(assignments & repair_reference) < minimum_retained:
            raise RuntimeError("The solver returned a schedule below the required retained-assignment count.")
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


def budget_details(limit, committed, *, total=None, minimum=None, outstanding=0):
    result = {"limit_cents": limit, "committed_wage_cent_minutes": committed}
    if outstanding:
        result["outstanding_wage_cent_minutes"] = outstanding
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
                fixed_coverage: pd.DataFrame | None = None, *, budget_cents: int | None = None,
                repair_reference: tuple[ProtectedShift, ...] | None = None,
                outstanding_wage_cent_minutes: int = 0, cost_first: bool = False, worker_first: bool = False,
                maximum_assignment_edits: int | None = None,
                maximum_affected_employees: int | None = None, minimum_retained_assignments: int | None = None,
                maximum_wage_cent_minutes: int | None = None, solve_deadline: float | None = None) -> dict:
    """Select named assignments and price optional stability targets against an authorized reference."""
    if budget_cents is not None:
        if (isinstance(budget_cents, (bool, np.bool_)) or not isinstance(budget_cents, Integral)
                or not 0 <= budget_cents <= MAX_BUDGET_CENTS):
            raise ValueError(f"Supply a whole-cent wage budget from 0 through {MAX_BUDGET_CENTS}.")
        budget_cents = int(budget_cents)
    wage_ceiling = budget_cents * 60 if budget_cents is not None else None
    if maximum_wage_cent_minutes is not None:
        if type(maximum_wage_cent_minutes) is not int or not 0 <= maximum_wage_cent_minutes <= 60 * MAX_BUDGET_CENTS:
            raise ValueError("Supply an exact wage ceiling within the supported range of integer cent-minutes.")
        wage_ceiling = maximum_wage_cent_minutes if wage_ceiling is None else min(wage_ceiling, maximum_wage_cent_minutes)
    if maximum_assignment_edits is not None and (
        type(maximum_assignment_edits) is not int or not 0 <= maximum_assignment_edits <= 2 * MAX_CHOICES
    ):
        raise ValueError("Supply a nonnegative integer assignment-edit limit within the supported range.")
    if maximum_affected_employees is not None and (
        type(maximum_affected_employees) is not int or not 0 <= maximum_affected_employees <= 2 * MAX_CHOICES
    ):
        raise ValueError("Supply a nonnegative integer affected-employee limit within the supported range.")
    if minimum_retained_assignments is not None and (
        type(minimum_retained_assignments) is not int or not 0 <= minimum_retained_assignments <= MAX_CHOICES
    ):
        raise ValueError("Supply a nonnegative integer retained-assignment target within the supported range.")
    if worker_first and cost_first:
        raise ValueError("Choose one primary repair objective.")
    if repair_reference is None and (cost_first or worker_first or any(value is not None for value in (
        maximum_assignment_edits, maximum_affected_employees, minimum_retained_assignments
    ))):
        raise ValueError("A stability objective or limit requires an exact prior schedule.")
    if (isinstance(outstanding_wage_cent_minutes, (bool, np.bool_)) or not isinstance(outstanding_wage_cent_minutes, Integral)
            or not 0 <= outstanding_wage_cent_minutes <= 60 * MAX_BUDGET_CENTS):
        raise ValueError("Supply nonnegative confirmed outstanding wages in integer cent-minutes within the supported budget range.")
    outstanding_wage_cent_minutes = int(outstanding_wage_cent_minutes)
    reference = None
    if repair_reference is not None:
        if (len(repair_reference) > MAX_CHOICES or any(not isinstance(item, ProtectedShift) for item in repair_reference)):
            raise ValueError("Repair references require bounded, typed prior assignments.")
        reference = {assignment_identity(item) for item in repair_reference}
        if len(reference) != len(repair_reference):
            raise ValueError("Repair reference assignments must be unique.")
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
    choices, rest_clock, issues = review_rest_evidence(choices, roster, zone, lower, upper, ledger)
    if issues:
        return unavailable("infeasible", "Approved assignments conflict with the supplied minimum rest policy.",
                           code="protected_commitment_conflict", conflicts=issues)
    daily = daily_paid_time(roster, choices, ledger)
    if weekly_conflicts := outside_time_conflicts(ledger, "workweek"):
        return unavailable("infeasible", "Declared outside-plan paid time already exceeds a weekly limit.",
                           code="workforce_infeasible", work_time_conflicts=weekly_conflicts)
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
                           code="workforce_infeasible", work_time_conflicts=outside_time_conflicts(daily, "day"))
    committed_wages = sum(item.cost_sixtieth_cents for item in protected)
    ordinary, fixed_rows = incidence(choices, req, fixed, width)
    status, selected, minimum = solve_placements(choices, req, fixed, ordinary, fixed_rows, roster, ledger, daily,
                                                wage_ceiling, reference, outstanding_wage_cent_minutes, rest_clock,
                                                cost_first=cost_first, worker_first=worker_first,
                                                maximum_edits=maximum_assignment_edits,
                                                maximum_affected=maximum_affected_employees,
                                                minimum_retained=minimum_retained_assignments,
                                                solve_deadline=solve_deadline)
    if selected is None:
        reason = {
            "infeasible": "No roster meets the selected coverage policy, protected shifts and hard workforce limits.",
            "budget_infeasible": "No roster satisfies the hard paid-wage budget and coverage policy.",
            "assignment_limit_infeasible": "No roster meets the assignment-change limit under the hard workforce constraints.",
            "stability_limit_infeasible": "No roster meets the requested stability target under the hard workforce constraints.",
            "solver_error": "The solver did not establish a valid optimum.",
            "solver_limit": "The experimental solver reached its time limit before verifying an optimum.",
        }[status]
        if budget_cents is None:
            details = {}
        else:
            details = {"budget": budget_details(budget_cents, committed_wages, minimum=minimum,
                                                outstanding=outstanding_wage_cent_minutes)}
            if committed_wages + outstanding_wage_cent_minutes > wage_ceiling:
                if committed_wages > wage_ceiling:
                    return unavailable("infeasible", "Approved assignments alone exceed the hard paid-wage budget.",
                                       code="protected_wages_exceed_cap", **details)
                return unavailable("infeasible", "Approved assignments and confirmed outstanding wages exceed the hard paid-wage budget.",
                                   code="committed_obligations_exceed_cap", **details)
        if maximum_wage_cent_minutes is not None:
            details["maximum_wage_cent_minutes"] = wage_ceiling
        if status in {"budget_infeasible", "assignment_limit_infeasible", "stability_limit_infeasible"}:
            return unavailable("infeasible", reason, code=status, **details)
        if status == "infeasible" and roster.coverage_policy == "required":
            details["capacity_evidence"] = capacity_evidence(
                choices, req, fixed, ordinary, fixed_rows, roster, ledger, daily, rest_clock)
        return unavailable(status, reason, code="workforce_infeasible" if status == "infeasible" else status, **details)

    chosen = set(selected)
    if rest_clock and any(len(group) > 1 for group in overlap_groups([choices[i] for i in selected], rest_clock)):
        raise RuntimeError("A named assignment exceeded its approved minimum rest policy.")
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
    total_cost = exact_cost + outstanding_wage_cent_minutes
    if maximum_wage_cent_minutes is not None:
        result["maximum_wage_cent_minutes"] = wage_ceiling
    if budget_cents is not None:
        result["budget"] = budget_details(budget_cents, committed_wages, total=total_cost,
                                          outstanding=outstanding_wage_cent_minutes)
    if reference is not None or outstanding_wage_cent_minutes:
        result.update(outstanding_wage_cent_minutes=outstanding_wage_cent_minutes, total_wage_cent_minutes=total_cost,
                      total_modeled_wage_cost=total_cost / 6000)
    if reference is not None:
        selected_assignments = {assignment_identity(choices[i]) for i in selected}
        changes = reference ^ selected_assignments
        result["repair"] = {"reference_assignments": len(reference), "preserved_assignments": len(reference & selected_assignments),
                            "removed_assignments": len(reference - selected_assignments),
                            "added_assignments": len(selected_assignments - reference),
                            "changed_assignments": len(changes)}
        result["affected_employees"] = len({key[0] for key in changes})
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

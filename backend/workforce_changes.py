"""Durable review of bounded workforce changes and exact release authorizations."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
import json
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, StringConstraints, field_validator, model_validator

from backend.planning_runs import dumps, fingerprint
from backend.session_access import actor
from backend.workforce_inputs import AVAILABILITY_LIMIT, reject_overlaps, safe_text, worker_profiles
from planning_engine.named import MAX_BUDGET_CENTS, Availability, PolicyInput, WorkerId, local_offset, wall_clock


Identifier = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
TABLES = (
    """CREATE TABLE IF NOT EXISTS workforce_change_reviews (
           id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
           kind TEXT NOT NULL CHECK (kind IN ('availability', 'release')), request_key TEXT NOT NULL,
           content TEXT NOT NULL, UNIQUE (workspace_id, kind, request_key))""",
    """CREATE TABLE IF NOT EXISTS workforce_change_approvals (
           review_id TEXT PRIMARY KEY REFERENCES workforce_change_reviews(id) ON DELETE CASCADE, content TEXT NOT NULL)""",
    *[f"""CREATE TRIGGER IF NOT EXISTS immutable_{table} BEFORE UPDATE ON {table}
           BEGIN SELECT RAISE(ABORT, 'Workforce change review evidence is immutable'); END"""
      for table in ("workforce_change_reviews", "workforce_change_approvals")],
)


class AvailabilityChange(PolicyInput):
    worker_id: WorkerId | None = None
    employee_name: Label | None = None
    operation: Literal["unavailable", "available", "weekends_only"]
    start: datetime
    end: datetime
    location_id: Label | None = None

    @field_validator("start", "end", mode="before")
    @classmethod
    def explicit_time(cls, value):
        return Availability.explicit_datetime(value)

    @model_validator(mode="after")
    def validate_request(self):
        if (self.worker_id is None) == (self.employee_name is None):
            raise ValueError("Supply exactly one stable worker ID or employee name.")
        wall_clock(self.start)
        wall_clock(self.end)
        if self.start >= self.end:
            raise ValueError("The change must end after it starts.")
        if self.operation == "available" and not self.location_id:
            raise ValueError("Choose one eligible location for added availability.")
        return self


class AvailabilityChangeRequest(AvailabilityChange):
    parent_schedule_id: Identifier


class AvailabilityBatchRequest(PolicyInput):
    parent_schedule_id: Identifier
    changes: tuple[AvailabilityChange, ...] = Field(min_length=2, max_length=20)


class ConfirmReview(PolicyInput):
    reviewed_fingerprint: Digest


class ReleaseAssignment(PolicyInput):
    assignment_id: Identifier
    cancellation_pay_cents: Annotated[int, Field(ge=0, le=MAX_BUDGET_CENTS, strict=True)]


class CommitmentReleaseRequest(PolicyInput):
    availability_change_id: Identifier
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    assignments: tuple[ReleaseAssignment, ...] = Field(min_length=1, max_length=250)

    @model_validator(mode="after")
    def validate_assignments(self):
        safe_text(self.reason, "Release reason", 500)
        if len({entry.assignment_id for entry in self.assignments}) != len(self.assignments):
            raise ValueError("Select each protected assignment once.")
        if sum(entry.cancellation_pay_cents for entry in self.assignments) > MAX_BUDGET_CENTS:
            raise ValueError("Keep total confirmed cancellation pay within the supported wage range.")
        return self


def fail(code, message, **values):
    raise HTTPException(422, {"code": code, "message": message, **values})


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def find_employee(roster, spec):
    if spec.worker_id:
        candidates = [person for person in roster["employees"] if person["worker_id"] == spec.worker_id]
    else:
        name = " ".join(spec.employee_name.casefold().split())
        candidates = [person for person in roster["employees"] if " ".join(person["display_name"].casefold().split()) == name]
        # Full displayed names take precedence. Only a whole, unique first name can be shortened.
        if not candidates and " " not in name:
            candidates = [person for person in roster["employees"] if person["display_name"].casefold().split()[0] == name]
    if not candidates:
        fail("unknown_employee", "That employee does not exist in the current approved roster. Select a roster entry.")
    if len(candidates) > 1:
        fail("ambiguous_employee", "Several employees match that name. Select their exact roster entry.",
             candidates=[{key: person[key] for key in ("worker_id", "display_name")} for person in candidates])
    return candidates[0]


def interval(starts, ends):
    return datetime.fromisoformat(starts), datetime.fromisoformat(ends)


def availability_formulation(statement, change):
    mappings = {
        "worker_id": ("employee ID", "workforce_changes.find_employee"),
        "operation": ("availability policy", "workforce_changes.changed_entries"),
        "start": ("local date-time", "planning_engine.named.placements"),
        "end": ("local date-time, exclusive", "planning_engine.named.placements"),
        "location_id": ("location ID", "planning_engine.named.placements"),
    }
    return {"schema_version": 1, "source": {"kind": "chat", "statement": statement},
            "timezone": change["timezone"],
            "requirements": [
                {"field": key, "value": change[key], "units": units, "classification": "hard",
                 "implementation": implementation, "validation": "supported", "confirmation": "required"}
                for key, (units, implementation) in mappings.items()
            ]}


def removals(spec):
    if spec.operation == "unavailable":
        return [(spec.start, spec.end)]
    day = datetime.combine(spec.start.date(), time())
    weekdays = []
    while day < spec.end:
        next_day = day + timedelta(days=1)
        if day.weekday() < 5:
            weekdays.append((max(day, spec.start), min(next_day, spec.end)))
        day = next_day
    return weekdays


def merge_windows(rows, zone):
    merged = []
    for row in sorted(rows, key=lambda value: (value["location_id"], value["start"], value["end"])):
        previous = merged[-1] if merged else None
        if previous and previous["location_id"] == row["location_id"] and row["start"] <= previous["end"]:
            end = max(previous["end"], row["end"])
            lower, upper = interval(previous["start"], end)
            if local_offset(lower, zone) == local_offset(upper - timedelta(microseconds=1), zone):
                previous["end"] = end
                continue
        merged.append(row.copy())
    return merged


def changed_entries(entries, spec, worker_id, zone):
    current, remainder = [], []
    for row in entries:
        matched = (row["worker_id"] == worker_id and row["kind"] == "availability"
                   and (spec.location_id is None or row["location_id"] == spec.location_id))
        (current if matched else remainder).append(row)
    if spec.operation == "available":
        proposed = merge_windows([*current, {"kind": "availability", "worker_id": worker_id,
                                 "location_id": spec.location_id, "start": spec.start.isoformat(), "end": spec.end.isoformat()}], zone)
        for row in remainder:
            if row["worker_id"] == worker_id and row["kind"] == "absence" and row["location_id"] in (None, spec.location_id):
                start, end = interval(row["start"], row["end"])
                if start < spec.end and spec.start < end:
                    fail("existing_absence", "The requested addition overlaps an approved absence. Review the source absence first.")
    else:
        cuts = removals(spec)
        proposed = []
        for row in current:
            remaining = [interval(row["start"], row["end"])]
            for begin, finish in cuts:
                pieces = []
                for lower, upper in remaining:
                    if finish <= lower or upper <= begin:
                        pieces.append((lower, upper))
                    else:
                        if lower < begin:
                            pieces.append((lower, begin))
                        if finish < upper:
                            pieces.append((finish, upper))
                remaining = pieces
            proposed.extend({**row, "start": lower.isoformat(), "end": upper.isoformat()} for lower, upper in remaining)
    rows = remainder + proposed
    if len(rows) > AVAILABILITY_LIMIT or len([row for row in rows if row["kind"] == "availability"
                                               and row["worker_id"] == worker_id]) > 128:
        fail("availability_limit", "The approved snapshot would exceed its supported availability limit.")
    try:
        reject_overlaps(rows)
    except ValueError as error:
        fail("overlapping_availability", str(error))
    rows.sort(key=lambda row: (row["worker_id"], row["kind"], row.get("start", row.get("week_start"))))
    return rows


def impact_of(parent, roster, before, after, changes):
    current = {row["worker_id"]: row["availability"] for row in worker_profiles(roster, before)}
    proposed = {row["worker_id"]: row["availability"] for row in worker_profiles(roster, after)}
    for worker_id in changes:
        if current[worker_id] == proposed[worker_id]:
            fail("no_change", "This request would leave the employee's effective availability unchanged.", worker_id=worker_id)
        if len(proposed[worker_id]) > 128:
            fail("availability_limit", "The proposed effective availability exceeds the solver's per-employee window limit.")
    prior = parent["schedule"]["approval"]
    protected = {item["id"]: item for item in prior["commitments"]}
    cutoff = datetime.combine(date.fromisoformat(parent["provenance"]["observation_cutoff"]) + timedelta(days=1), time())
    affected, commitments = [], []
    for row in parent["result"]["assignments"]:
        worker_id = row["worker_id"]
        spec = changes.get(worker_id)
        if spec is None or (spec.location_id is not None and row["location_id"] != spec.location_id):
            continue
        start, end = interval(row["shift_start"], row["shift_end"])
        if (end <= cutoff or end <= spec.start or spec.end <= start
                or any(item["location_id"] == row["location_id"] and datetime.fromisoformat(item["start"]) <= start
                       and end <= datetime.fromisoformat(item["end"]) for item in proposed[worker_id])):
            continue
        exact = protected.get(row["id"])
        affected.append({**row, "protected": exact is not None})
        if exact is not None:
            commitments.append(exact)
    affected.sort(key=lambda row: (row["shift_start"], row["id"]))
    at_risk = defaultdict(list)
    for assignment in affected:
        at_risk[assignment["location_id"], assignment["role_id"]].append((assignment["coverage_start"], assignment["coverage_end"]))
    risk = []
    for row in parent["result"]["coverage"]:
        losses = sum(start <= row["bucket_start"] < end for start, end in at_risk[row["location_id"], row["role_id"]])
        if losses and row["scheduled_headcount"] - losses < row["required_headcount"]:
            risk.append({"kind": "role", "location_id": row["location_id"], "role_id": row["role_id"],
                         "bucket_start": row["bucket_start"], "lost_assignments": losses,
                         "additional_shortage_headcount": max(0, row["required_headcount"] - row["scheduled_headcount"] + losses)
                         - row["shortage_headcount"]})
    for row in parent["result"]["fixed_coverage"]:
        losses = sum(start <= row["bucket_start"] < end for role in row["eligible_roles"]
                     for start, end in at_risk[row["location_id"], role])
        if losses and row["scheduled_headcount"] - losses < row["minimum_headcount"]:
            risk.append({"kind": "fixed", "location_id": row["location_id"], "eligible_roles": row["eligible_roles"],
                         "bucket_start": row["bucket_start"], "lost_assignments": losses,
                         "additional_shortage_headcount": max(0, row["minimum_headcount"] - row["scheduled_headcount"] + losses)
                         - row["shortage_headcount"]})
    return {"availability_by_worker": {worker_id: {"current_availability": current[worker_id],
                                                   "proposed_availability": proposed[worker_id]} for worker_id in changes},
            "affected_assignments": affected, "protected_commitments": commitments, "coverage_risk": risk,
            "protected_wages_cent_minutes": sum(item["hourly_wage_cents"] * item["paid_minutes"] for item in commitments),
            "parent_budget_cents": parent["schedule"]["budget_cents"],
            "parent_coverage_policy": parent["schedule"]["coverage_policy"]}


class WorkforceChanges:
    def __init__(self, workforce):
        self.workforce = workforce
        self.db = workforce.db
        with self.db.transaction() as conn:
            for instruction in TABLES:
                conn.execute(instruction)

    def parent(self, workspace, token, schedule_id):
        self.workforce.access.require(token, workspace)
        found = self.workforce.schedule(workspace, schedule_id)
        self.workforce.check_current_parent(found["schedule"])
        self.workforce.inputs.require_current(workspace, found["provenance"]["planning_input"]["id"])
        return found

    def active(self, workspace):
        roster = self.workforce.latest(workspace, "roster")
        availability = self.workforce.latest(workspace, "availability")
        if not roster or not availability or availability["roster_id"] != roster["id"]:
            raise HTTPException(409, "Import reviewed availability for the current employee roster first.")
        return roster, availability

    def context(self, workspace, token, parent_schedule_id):
        with self.db.transaction(write=False):
            parent = self.parent(workspace, token, parent_schedule_id)
            roster, availability = self.active(workspace)
            schedule = parent["schedule"]
            return {"timezone": roster["timezone"], "start_date": schedule["scope"]["start"], "end_date": schedule["scope"]["end"],
                    "availability_start_date": availability["start_date"], "availability_end_date": availability["end_date"],
                    "locations": parent["provenance"]["scope_basis"]["locations"], "source_run_id": schedule["source_run_id"]}

    def insert(self, conn, workspace, kind, body):
        digest = fingerprint(body)
        match = conn.execute("SELECT id FROM workforce_change_reviews WHERE workspace_id=? AND kind=? AND request_key=?",
                             (workspace, kind, digest)).fetchone()
        if match is not None:
            return self.read(workspace, kind, match["id"])
        identifier = uuid4().hex
        record = {**body, "id": identifier, "review_fingerprint": digest, "created_at": timestamp()}
        conn.execute("INSERT INTO workforce_change_reviews VALUES (?,?,?,?,?)", (identifier, workspace, kind, digest, dumps(record)))
        return self.read(workspace, kind, identifier)

    def read(self, workspace, kind, identifier):
        row = self.db.one("SELECT r.content AS review, a.content AS approval FROM workforce_change_reviews r "
                          "LEFT JOIN workforce_change_approvals a ON r.id=a.review_id WHERE r.workspace_id=? AND r.kind=? AND r.id=?",
                          (workspace, kind, identifier))
        if row is None:
            raise HTTPException(404, "Workforce review not found in this workspace.")
        content = json.loads(row["review"])
        event = json.loads(row["approval"]) if row["approval"] else None
        status = "approved" if event else "proposed"
        if kind == "availability" and event and content.get("formulation"):
            requirements = content["formulation"]["requirements"]
            content["formulation"]["requirements"] = [
                {**item, "confirmation": "confirmed",
                 "result": {"status": "applied_to_availability", "availability_id": event["availability_id"]}}
                for item in requirements
            ]
        if kind == "release" and event:
            child = self.db.one("SELECT s.id,a.approval FROM workforce_schedules s JOIN workforce_approvals a ON s.id=a.schedule_id "
                                "WHERE s.workspace_id=? AND json_extract(s.body,'$.release_id')=?", (workspace, identifier))
            if child:
                status = "applied"
                content["revision"] = {"schedule_id": child["id"], "approval_id": json.loads(child["approval"])["id"]}
            elif self.workforce.head(content["root_schedule_id"]) != content["parent_schedule_id"]:
                status = "superseded"
        return {**content, "status": status, "approval": event}

    def detail(self, workspace, token, kind, identifier):
        with self.db.transaction(write=False) as conn:
            self.workforce.access.require(token, workspace)
            public = self.public(self.read(workspace, kind, identifier))
            if kind == "availability":
                public.update(self.related_releases(conn, workspace, public))
            return public

    def related_releases(self, conn, workspace, change):
        matches = "r.workspace_id=? AND r.kind='release' AND json_extract(r.content,'$.availability_change_id')=?"
        parameters = (workspace, change["id"])
        assigned = conn.execute("SELECT r.id FROM workforce_change_reviews r JOIN workforce_schedules s "
                                "ON json_extract(s.body,'$.release_id')=r.id JOIN workforce_approvals a ON a.schedule_id=s.id "
                                "WHERE " + matches, parameters).fetchone()
        can_repair = (self.workforce.schedule(workspace, change["parent_schedule_id"])["schedule"]["status"] == "approved")
        latest_id = assigned["id"] if assigned else None
        if can_repair and latest_id is None:
            base_query = "SELECT r.id FROM workforce_change_reviews r "
            authorized = conn.execute(base_query + "JOIN workforce_change_approvals a ON a.review_id=r.id "
                                      "WHERE " + matches + " LIMIT 2", parameters).fetchall()
            eligible = authorized or conn.execute(base_query + "WHERE " + matches + " LIMIT 2", parameters).fetchall()
            if len(eligible) == 1:
                latest_id = eligible[0]["id"]
        choices = []
        for row in conn.execute("SELECT r.id,r.content,a.review_id AS approved FROM workforce_change_reviews r "
                                "LEFT JOIN workforce_change_approvals a ON a.review_id=r.id "
                                "WHERE " + matches + " ORDER BY r.rowid DESC LIMIT 25", parameters):
            record = json.loads(row["content"])
            status = "applied" if assigned and row["id"] == assigned["id"] else (
                ("approved" if can_repair else "superseded") if row["approved"] else "proposed")
            choices.append({"id": row["id"], "status": status, "reason": record["reason"], "created_at": record["created_at"],
                            "commitment_count": len(record["commitments"]),
                            "outstanding_wage_cent_minutes": record["outstanding_wage_cent_minutes"]})
        return {"latest_release": self.public(self.read(workspace, "release", latest_id)) if latest_id else None,
                "release_choices": choices}

    @staticmethod
    def public(review):
        return {key: value for key, value in review.items() if key != "entries"}

    def propose(self, workspace, token, spec, *, source_statement=None, guided_trace=None):
        spec = AvailabilityChangeRequest.model_validate(spec)
        return self.review_changes(workspace, token, spec.parent_schedule_id, (spec,), source_statement=source_statement,
                                   guided_trace=guided_trace)

    def propose_batch(self, workspace, token, spec, *, source_statement=None, source_spans=None, guided_trace=None):
        spec = AvailabilityBatchRequest.model_validate(spec)
        return self.review_changes(workspace, token, spec.parent_schedule_id, spec.changes,
                                   source_statement=source_statement, source_spans=source_spans, guided_trace=guided_trace)

    def review_changes(self, workspace, token, parent_schedule_id, changes, *, source_statement, source_spans=None,
                       guided_trace=None):
        with self.db.transaction(write=False):
            parent = self.parent(workspace, token, parent_schedule_id)
            roster, availability = self.active(workspace)
        if (roster["timezone"] != parent["provenance"]["scope_basis"]["timezone"] or
                roster["workweek_start_weekday"] != parent["provenance"]["workweek_start_weekday"]):
            raise HTTPException(409, "The current roster timezone or workweek differs from the reviewed schedule.")
        resolved = {}
        details = {}
        for spec in changes:
            person = find_employee(roster, spec)
            worker_id = person["worker_id"]
            if worker_id in resolved:
                fail("duplicate_employee", "Use one change per employee in a single review.", worker_id=worker_id)
            self.check_range(spec, roster, availability, parent, person)
            resolved[worker_id] = spec
            details[worker_id] = {**spec.model_dump(mode="json", exclude={"employee_name", "parent_schedule_id"}),
                                  "worker_id": worker_id, "display_name": person["display_name"], "timezone": roster["timezone"]}
        existing = defaultdict(list)
        for entry in availability["entries"]:
            existing[entry["worker_id"]].append(entry)
        for worker_id, spec in sorted(resolved.items()):
            existing[worker_id] = changed_entries(existing[worker_id], spec, worker_id, ZoneInfo(roster["timezone"]))
        entries = [entry for worker_id in sorted(existing) for entry in existing[worker_id]]
        if len(entries) > AVAILABILITY_LIMIT:
            fail("availability_limit", "The approved snapshot would exceed its supported availability limit.")
        after = {**availability, "entries": entries}
        impact = impact_of(parent, roster, availability, after, resolved)
        body = {"parent_schedule_id": parent_schedule_id, "source_run_id": parent["schedule"]["source_run_id"],
                "parent_approval_id": parent["schedule"]["approval"]["id"], "roster_id": roster["id"],
                "availability_id": availability["id"], "entries": entries, "impact": impact}
        if guided_trace:
            body["guided_review"] = guided_trace
        if len(details) == 1:
            worker_id, change = next(iter(details.items()))
            body["change"] = change
            impact.update(impact.pop("availability_by_worker")[worker_id])
            if source_statement:
                body["formulation"] = availability_formulation(source_statement, change)
        else:
            body["changes"] = [details[worker_id] for worker_id in sorted(details)]
            if source_statement:
                requirements = []
                for change in body["changes"]:
                    worker_id = change["worker_id"]
                    span = (source_spans or {}).get(worker_id)
                    for requirement in availability_formulation(source_statement, change)["requirements"]:
                        requirements.append({**requirement, "worker_id": worker_id, "source_span": span,
                                             "source_text": source_statement[slice(*span)] if span else None})
                body["formulation"] = {"schema_version": 1, "source": {"kind": "chat", "statement": source_statement},
                                       "timezone": roster["timezone"], "requirements": requirements}
        with self.db.transaction() as conn:
            self.check_current(workspace, token, body, body["availability_id"])
            return self.public(self.insert(conn, workspace, "availability", body))

    def check_range(self, spec, roster, availability, parent, person):
        scope = parent["schedule"]["scope"]
        first = max(availability["start_date"], scope["start"])
        last = min(availability["end_date"], scope["end"])
        lower = datetime.combine(date.fromisoformat(first), time())
        upper = datetime.combine(date.fromisoformat(last) + timedelta(days=1), time())
        if not lower <= spec.start < spec.end <= upper:
            fail("outside_review_window", f"Choose an interval within the reviewed schedule and availability dates, {first} through {last}.")
        zone = ZoneInfo(roster["timezone"])
        start_offset = local_offset(spec.start, zone)
        end_offset = local_offset(spec.end, zone)
        if start_offset is None or end_offset is None:
            fail("ambiguous_local_time", "Choose unambiguous local times outside a daylight-saving clock transition.")
        if spec.operation == "available" and start_offset != local_offset(spec.end - timedelta(microseconds=1), zone):
            fail("ambiguous_local_time", "Split added availability at local daylight-saving transitions.")
        employee_sites = {pair["location_id"] for pair in person["eligibility"]}
        scope_sites = set(parent["provenance"]["scope_basis"]["locations"])
        if spec.location_id and spec.location_id not in employee_sites & scope_sites:
            fail("unknown_location", "Choose a location that belongs to the reviewed scope and the employee's eligibility.")
        if spec.location_id is None and employee_sites - scope_sites:
            fail("location_confirmation_required", "This employee works beyond the selected schedule's scope. Choose one eligible location within this review.")

    def check_current(self, workspace, token, review, availability_id):
        parent = self.parent(workspace, token, review["parent_schedule_id"])
        if parent["schedule"]["approval"]["id"] != review["parent_approval_id"]:
            raise HTTPException(409, "The schedule approval changed. Review a new proposal.")
        self.workforce.active_inputs(workspace, review["roster_id"], availability_id)
        return parent

    def approve(self, workspace, token, kind, identifier, confirmation):
        with self.db.transaction() as conn:
            self.workforce.access.require(token, workspace)
            review = self.read(workspace, kind, identifier)
            if review["review_fingerprint"] != confirmation.reviewed_fingerprint:
                raise HTTPException(409, "The confirmation does not match the exact displayed review.")
            if review["approval"]:
                return self.public(review)
            self.check_current(workspace, token, review, review["availability_id"])
            event = {"id": uuid4().hex, "approved_at": timestamp(), "approval_method": "authorized workspace session",
                     "parent_approval_id": review["parent_approval_id"], "review_fingerprint": confirmation.reviewed_fingerprint}
            if kind == "availability":
                before = self.workforce.snapshot(workspace, "availability", review["availability_id"])
                content = {key: before[key] for key in ("roster_id", "start_date", "end_date")}
                snapshot = self.workforce.save_snapshot(workspace, token, "availability", {**content, "entries": review["entries"]},
                                                        {"availability_change_id": identifier, "approval_id": event["id"]})
                event["availability_id"] = snapshot["id"]
            conn.execute("INSERT INTO workforce_change_approvals VALUES (?,?)", (identifier, dumps(event)))
            return self.public(self.read(workspace, kind, identifier))

    def propose_release(self, workspace, token, spec):
        with self.db.transaction() as conn:
            self.workforce.access.require(token, workspace)
            change = self.read(workspace, "availability", spec.availability_change_id)
            if not change["approval"]:
                raise HTTPException(409, "Confirm the availability change before reviewing a commitment release.")
            after = change["approval"]["availability_id"]
            parent = self.check_current(workspace, token, change, after)
            protected = {row["id"]: row for row in change["impact"]["protected_commitments"]}
            if any(row.assignment_id not in protected for row in spec.assignments):
                fail("unrelated_commitment", "Release only an exact protected assignment affected by the approved availability change.")
            original_labels = {row["id"]: row["display_name"] for row in parent["result"]["assignments"]}
            commitments = [{**entry.model_dump(), "original": protected[entry.assignment_id],
                            "display_name": original_labels[entry.assignment_id]}
                           for entry in sorted(spec.assignments, key=lambda entry: entry.assignment_id)]
            body = {key: change[key] for key in ("parent_schedule_id", "parent_approval_id", "roster_id", "source_run_id")}
            body.update(root_schedule_id=parent["schedule"]["root_schedule_id"], availability_id=after,
                        availability_change_id=change["id"], reason=spec.reason, commitments=commitments,
                        outstanding_wage_cent_minutes=sum(entry["cancellation_pay_cents"] * 60 for entry in commitments))
            return self.public(self.insert(conn, workspace, "release", body))

    def repair_context(self, workspace, spec, parent):
        if spec.availability_change_id is None:
            return None, None
        change = self.read(workspace, "availability", spec.availability_change_id)
        if (not change["approval"] or change["approval"]["availability_id"] != spec.availability_id
                or change["parent_schedule_id"] != spec.parent_schedule_id or change["source_run_id"] != spec.source_run_id
                or change["roster_id"] != spec.roster_id or not parent
                or change["parent_approval_id"] != parent["schedule"]["approval"]["id"]):
            raise HTTPException(409, "Use the confirmed availability change, current roster and exact reviewed parent forecast for repair.")
        release = None
        if spec.release_id is not None:
            release = self.read(workspace, "release", spec.release_id)
            if release["status"] != "approved" or release["availability_change_id"] != change["id"]:
                raise HTTPException(409, "Choose an authorized release for this exact availability change and current parent.")
        return change, release


def add_workforce_change_routes(router: APIRouter, service):
    @router.post("/availability-changes", status_code=201)
    def propose_change(workspace: str, spec: AvailabilityChangeRequest, request: Request):
        return service.propose(workspace, actor(request), spec)

    @router.post("/availability-change-batches", status_code=201)
    def propose_change_batch(workspace: str, spec: AvailabilityBatchRequest, request: Request):
        return service.propose_batch(workspace, actor(request), spec)

    @router.get("/availability-changes/{identifier}")
    def change_status(workspace: str, identifier: Identifier, request: Request):
        return service.detail(workspace, actor(request), "availability", identifier)

    @router.post("/availability-changes/{identifier}/approval", status_code=201)
    def approve_change(workspace: str, identifier: Identifier, confirmation: ConfirmReview, request: Request):
        return service.approve(workspace, actor(request), "availability", identifier, confirmation)

    @router.post("/commitment-releases", status_code=201)
    def propose_release(workspace: str, spec: CommitmentReleaseRequest, request: Request):
        return service.propose_release(workspace, actor(request), spec)

    @router.get("/commitment-releases/{identifier}")
    def release_status(workspace: str, identifier: Identifier, request: Request):
        return service.detail(workspace, actor(request), "release", identifier)

    @router.post("/commitment-releases/{identifier}/approval", status_code=201)
    def approve_release(workspace: str, identifier: Identifier, confirmation: ConfirmReview, request: Request):
        return service.approve(workspace, actor(request), "release", identifier, confirmation)

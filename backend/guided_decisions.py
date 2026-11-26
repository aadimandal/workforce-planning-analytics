"""Versioned guided inputs for existing planning, forecast and disruption workflows."""

from datetime import date, datetime, timedelta
from decimal import Decimal
import json
import re
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from backend.adaptive_planning import ProposalRequest
from backend.chat.availability import interpret_availability
from backend.chat.conversations import ConversationHistory
from backend.chat.material_integrity import Assessment, ISO, USD, choices, verified_forecast
from backend.chat.planner import Planner
from backend.planning_runs import dumps, fingerprint
from backend.session_access import actor
from backend.workforce_changes import AvailabilityBatchRequest, AvailabilityChangeRequest, Identifier

Kind = Literal["wage", "absence", "forecast"]
Coverage = Literal["require_full_coverage", "allow_shortages"]
ISO_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d(?::00)?")
UNAMBIGUOUS = re.compile(r"\s*(?:(?:review|start) (?:a |the )?)?(?:guided )?(?:wage budget|labor budget|hard budget|"
                         r"budget check|availability change|employee absence|schedule disruption|forecast scope)[.!?]?\s*", re.I)

SCHEMA = """CREATE TABLE IF NOT EXISTS guided_decisions (
    id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    owner TEXT NOT NULL, kind TEXT NOT NULL, source_id TEXT NOT NULL,
    revision INTEGER NOT NULL, record TEXT NOT NULL)"""


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConversationReview(Payload):
    conversation_id: Identifier
    review_id: Identifier


class StartDraft(Payload):
    kind: Kind
    source_id: Identifier
    statement: str = Field(default="", max_length=1000)
    conversation_ref: ConversationReview | None = None


class ScopeFields(Payload):
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, max_length=100)

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def calendar_dates(cls, value):
        if value is not None and (not isinstance(value, str) or not ISO.fullmatch(value)):
            raise ValueError("Use a local calendar date in YYYY-MM-DD format.")
        return value


class WageFields(ScopeFields):
    budget_cents: int | None = Field(default=None, strict=True, ge=0, le=100_000_000_000)
    coverage_policy: Coverage | None = None


class ForecastFields(ScopeFields):
    role: str | None = Field(default=None, max_length=100)


class AbsenceRow(Payload):
    row_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    worker_id: str | None = Field(default=None, max_length=64)
    location: str | None = Field(default=None, max_length=100)
    start: str | None = Field(default=None, max_length=19)
    end: str | None = Field(default=None, max_length=19)


class AbsenceFields(Payload):
    absences: list[AbsenceRow] = Field(default_factory=list, max_length=20)


class DraftRevision(Payload):
    revision: int = Field(strict=True, ge=1)


class EditDraft(DraftRevision):
    changes: dict
    separate_scope: bool = Field(default=False, strict=True)


FIELD_MODELS = {"wage": WageFields, "absence": AbsenceFields, "forecast": ForecastFields}
REQUIRED = {
    "wage": ("start_date", "end_date", "location", "budget_cents", "coverage_policy"),
    "forecast": ("start_date", "end_date", "location", "role"),
}


def dump_fields(kind, value):
    try:
        return FIELD_MODELS[kind].model_validate(value).model_dump(mode="json")
    except ValidationError as exc:
        raise HTTPException(422, "Check the guided field types and permitted values.") from exc


def outstanding(kind, fields):
    if kind != "absence":
        return [name for name in REQUIRED[kind] if fields[name] is None]
    if not fields["absences"]:
        return ["absences"]
    return [f"{row['row_id']}.{name}" for row in fields["absences"] for name in ("worker_id", "location", "start", "end")
            if row[name] is None]


def provenance(fields):
    if "absences" in fields:
        return {f"{row['row_id']}.{name}": value for row in fields["absences"]
                for name, value in row.items() if name != "row_id" and value is not None}
    return {field: value for field, value in fields.items() if value is not None}


def worker_match(label, options):
    simple = label.casefold()
    simple = re.sub(r"^(?:employee|worker) id ", "", simple)
    exact = [row for row in options if simple in (row["worker_id"].casefold(), row["display_name"].casefold())]
    first = [row for row in options if row["display_name"].split() and simple == row["display_name"].split()[0].casefold()]
    candidates = exact or first
    return candidates[0]["worker_id"] if len(candidates) == 1 else None


def suggestions(kind, source, statement):
    """Copy narrowly checked spans into an editable form, leaving the statement unresolved."""
    if kind == "absence":
        rows = []
        for text in re.split(r"[;\n]+", statement)[:20]:
            if not text.strip():
                continue
            try:
                change = interpret_availability(text, source)
            except ValueError:
                continue
            if change.operation == "unavailable":
                rows.append({"row_id": uuid4().hex, "worker_id": worker_match(change.name, source["employees"]),
                             "location": change.location_id or "*",
                             "start": change.start.isoformat(timespec="minutes"), "end": change.end.isoformat(timespec="minutes")})
        return {"absences": rows}
    values = {}
    dates = list(ISO.finditer(statement))
    if len(dates) == 1:
        values.update(start_date=dates[0].group(), end_date=dates[0].group())
    elif len(dates) == 2 and re.fullmatch(r"\s*(?:to|through|until|–|—)\s*", statement[dates[0].end():dates[1].start()], re.I):
        values.update(start_date=dates[0].group(), end_date=dates[1].group())
    sites = {site for site, _ in choices(statement, source["locations"])}
    has_scope_exception = re.search(r"\b(?:not|except|excluding|only if|other than|anywhere but)\b", statement, re.I)
    if len(sites) == 1 and not has_scope_exception:
        values["location"] = next(iter(sites))
    elif not sites and not has_scope_exception and re.search(r"\b(?:all|both) (?:locations|sites)\b", statement, re.I):
        values["location"] = "*"
    if kind == "wage":
        found = list(USD.finditer(statement))
        if len(found) == 1 and not has_scope_exception:
            values["budget_cents"] = int(Decimal(found[0].group(1).replace(",", "")) * 100)
        strict = bool(re.search(r"\b(?:full coverage|no shortages)\b", statement, re.I))
        soft = bool(re.search(r"\b(?:allow shortages|allow gaps|some shortages)\b", statement, re.I))
        if strict != soft and not has_scope_exception:
            values["coverage_policy"] = "require_full_coverage" if strict else "allow_shortages"
    else:
        roles = {role for role, _ in choices(statement, source["roles"])}
        if len(roles) == 1 and not has_scope_exception:
            values["role"] = next(iter(roles))
        elif not roles and not has_scope_exception and re.search(r"\b(?:all roles|no role filter)\b", statement, re.I):
            values["role"] = "*"
    try:
        return dump_fields(kind, values)
    except HTTPException:
        return dump_fields(kind, {})


def forecast_fields_from_review(requirements, reference, revision):
    """Carry only source-bound clauses the conversation validated."""
    fields, evidence = {}, {}
    for clause in requirements:
        if clause["validation_status"] != "supported" or clause["negated"]:
            continue
        value = clause["value"]
        if clause["field"] == "dates":
            inferred = {"start_date": value[0], "end_date": value[1]}
        elif clause["field"] == "location":
            inferred = {"location": value[0] if value else "*"}
        elif clause["field"] == "role":
            inferred = {"role": value}
        else:
            continue
        fields.update(inferred)
        for field, selected in inferred.items():
            evidence[field] = {
                "value": selected, "origin": "conversation_review", "revision": revision,
                "conversation_ref": reference.model_dump(), "source_statement": clause["source_statement"],
                "source_span": clause["source_span"], "source_revision": clause["configuration_revision"],
            }
    return fields, evidence


class GuidedDecisions:
    def __init__(self, db, access, adaptive, workforce):
        self.db = db
        self.access = access
        self.adaptive = adaptive
        self.workforce = workforce
        self.chat = ConversationHistory(db)
        with db.transaction() as conn:
            conn.execute(SCHEMA)
            conn.execute("CREATE INDEX IF NOT EXISTS guided_sources ON guided_decisions(workspace_id,owner,kind,source_id)")

    def source(self, workspace, token, kind, source_id):
        self.access.require(token, workspace)
        if kind == "absence":
            parent = self.workforce.changes.parent(workspace, token, source_id)
            roster, availability = self.workforce.changes.active(workspace)
            board = self.workforce.changes.context(workspace, token, source_id)
            employees = [{key: row[key] for key in ("worker_id", "display_name")} for row in roster["employees"]]
            return {**board, "employees": employees, "approved_wage_cap_cents": parent["schedule"]["budget_cents"],
                    "revision": fingerprint([parent["schedule"]["approval"]["id"], roster["id"], availability["id"]])}
        record, demand = self.adaptive.inputs.resolve(workspace, source_id)
        origin = demand["bucket_start"].max().date() + timedelta(days=1)
        config = record["config"]
        return {"timezone": record["timezone"], "locations": sorted(demand.location_id.unique()),
                "roles": [row["role_id"] for row in config["roles"]], "start_date": str(origin),
                "end_date": str(origin + timedelta(days=record["settings"]["forecast_days"] - 1)),
                "revision": fingerprint([record["id"], record["configuration_version"], record["dataset_revision"]])}

    def own(self, conn, workspace, token, identifier):
        self.access.require(token, workspace)
        row = conn.execute("SELECT record FROM guided_decisions WHERE id=? AND workspace_id=? AND owner=?",
                           (identifier, workspace, token)).fetchone()
        if not row:
            raise HTTPException(404, "Guided review unavailable in this session.")
        return json.loads(row["record"])

    def list(self, workspace, token, kind, source_id):
        self.access.require(token, workspace)
        with self.db.transaction(write=False) as conn:
            rows = conn.execute("SELECT record FROM guided_decisions WHERE workspace_id=? AND owner=? AND kind=? AND source_id=? "
                                "ORDER BY rowid DESC LIMIT 15", (workspace, token, kind, source_id)).fetchall()
        return [self.public(json.loads(row["record"])) for row in rows]

    def public(self, record):
        pending = outstanding(record["kind"], record["fields"])
        if record["source_requires_review"] and not record["separate_scope"]:
            pending.append("original_statement")
        return {**record, "pending": pending}

    def start(self, workspace, token, request):
        statement = request.statement.strip()
        with self.db.transaction() as conn:
            source = self.source(workspace, token, request.kind, request.source_id)
            if request.conversation_ref:
                if request.kind != "forecast":
                    raise HTTPException(422, "A forecast conversation review can only seed a guided forecast.")
                statement, requirements = self.chat.guided_forecast_review(
                    token, workspace, request.source_id, request.conversation_ref)
                inferred, evidence = forecast_fields_from_review(requirements, request.conversation_ref, revision=1)
            else:
                inferred = suggestions(request.kind, source, statement)
            fields = dump_fields(request.kind, inferred)
            if not request.conversation_ref:
                evidence = {name: {"value": value, "origin": "text_suggestion", "revision": 1}
                            for name, value in provenance(fields).items()}
            record = {"id": uuid4().hex, "kind": request.kind, "source_id": request.source_id,
                      "source": source, "revision": 1, "statement": statement, "fields": fields,
                      "evidence": evidence,
                      "source_requires_review": bool(request.conversation_ref or statement and not UNAMBIGUOUS.fullmatch(statement)),
                      "separate_scope": False, "handoff": None}
            conn.execute("INSERT INTO guided_decisions VALUES(?,?,?,?,?,?,?)",
                         (record["id"], workspace, token, request.kind, request.source_id, 1, dumps(record)))
        return self.public(record)

    def assert_current(self, workspace, token, record, revision):
        if record["revision"] != revision:
            raise HTTPException(409, "The guided review changed. Reopen its latest revision.")
        current = self.source(workspace, token, record["kind"], record["source_id"])
        if current["revision"] != record["source"]["revision"]:
            raise HTTPException(409, "The approved inputs changed. Start a new guided review from the current source.")

    def save(self, conn, record):
        conn.execute("UPDATE guided_decisions SET revision=?,record=? WHERE id=?",
                     (record["revision"], dumps(record), record["id"]))

    def edit(self, workspace, token, identifier, update):
        with self.db.transaction() as conn:
            record = self.own(conn, workspace, token, identifier)
            self.assert_current(workspace, token, record, update.revision)
            if record["handoff"]:
                raise HTTPException(409, "This guided revision was already sent for review. Start a new draft to change it.")
            record["fields"] = dump_fields(record["kind"], {**record["fields"], **update.changes})
            record["revision"] += 1
            old = record["evidence"]
            record["evidence"] = {name: old[name] if name in old and old[name]["value"] == value else {
                "value": value, "origin": "manager_selection", "revision": record["revision"],
            } for name, value in provenance(record["fields"]).items()}
            record["separate_scope"] = (record["separate_scope"] and not update.changes) or update.separate_scope
            self.save(conn, record)
        return self.public(record)

    def fork(self, workspace, token, identifier, revision):
        with self.db.transaction() as conn:
            original = self.own(conn, workspace, token, identifier)
            self.assert_current(workspace, token, original, revision)
            if not original["handoff"]:
                raise HTTPException(409, "Keep editing the open draft until it is submitted for review.")
            record = {**original, "id": uuid4().hex, "revision": revision + 1, "handoff": None,
                      "revises": {"id": identifier, "revision": revision}}
            conn.execute("INSERT INTO guided_decisions VALUES(?,?,?,?,?,?,?)",
                         (record["id"], workspace, token, record["kind"], record["source_id"], record["revision"], dumps(record)))
        return self.public(record)

    def canonical(self, record):
        values = record["fields"]
        source = record["source"]
        if record["kind"] != "absence":
            start, end = map(date.fromisoformat, (values["start_date"], values["end_date"]))
            if not date.fromisoformat(source["start_date"]) <= start <= end <= date.fromisoformat(source["end_date"]):
                raise HTTPException(422, "Choose dates inside the approved forecast window, in chronological order.")
            site = values["location"]
            if site != "*" and site not in source["locations"]:
                raise HTTPException(422, "Choose an approved site or explicitly select all sites.")
            payload = {"start_date": str(start), "horizon_days": (end-start).days+1, "location": None if site == "*" else site}
            if record["kind"] == "forecast":
                role = values["role"]
                if role != "*" and role not in source["roles"]:
                    raise HTTPException(422, "Choose a configured role or explicitly use all roles.")
                return {**payload, "end_date": str(end), "role": None if role == "*" else role}
            return {**payload, "planning_input_id": record["source_id"], "budget_cents": values["budget_cents"],
                    "coverage_policy": values["coverage_policy"]}
        rows = values["absences"]
        if len({row["row_id"] for row in rows}) != len(rows) or len({row["worker_id"] for row in rows}) != len(rows):
            raise HTTPException(422, "Use one distinct row per employee in this review.")
        expected_ids = {row["worker_id"] for row in source["employees"]}
        changes = []
        for row in rows:
            if row["worker_id"] not in expected_ids or row["location"] != "*" and row["location"] not in source["locations"]:
                raise HTTPException(422, "Select employee IDs and sites from the approved roster.")
            if not ISO_TIME.fullmatch(row["start"]) or not ISO_TIME.fullmatch(row["end"]):
                raise HTTPException(422, "Enter exact local date-times on whole minutes.")
            try:
                start, end = map(datetime.fromisoformat, (row["start"], row["end"]))
            except ValueError as exc:
                raise HTTPException(422, "Enter valid local dates and times.") from exc
            if start >= end:
                raise HTTPException(422, "Each absence must end after it starts.")
            changes.append({"worker_id": row["worker_id"], "operation": "unavailable",
                            "start": start.isoformat(timespec="minutes"), "end": end.isoformat(timespec="minutes"),
                            "location_id": None if row["location"] == "*" else row["location"]})
        return {"parent_schedule_id": record["source_id"], "changes": sorted(changes, key=lambda row: row["worker_id"])}

    def prepare_review(self, workspace, token, record, revision):
        self.assert_current(workspace, token, record, revision)
        if self.public(record)["pending"]:
            raise HTTPException(422, "Complete the required fields and review the original wording before continuing.")
        canonical = self.canonical(record)
        trace = {"id": record["id"], "revision": revision, "source_id": record["source_id"],
                 "source_revision": record["source"]["revision"], "canonical": canonical,
                 "evidence": {field: {**row, "confirmation": "confirmed for guided review"}
                              for field, row in record["evidence"].items()},
                 "scope_selected_separately": record["separate_scope"], "original_statement": record["statement"]}
        if record.get("revises"):
            trace["revises"] = record["revises"]
        trace["fingerprint"] = fingerprint(trace)
        return canonical, trace

    def forecast_handoff(self, workspace, record, canonical):
        approved, demand = self.adaptive.inputs.resolve(workspace, record["source_id"])
        planner = Planner(demand, approved["config"], "approved planning input", settings=approved["settings"])
        assessment = Assessment("demand_forecast", record["source"]["revision"])
        label = "Manager selected the guided forecast fields."
        assessment.add("operation", label, None, value="demand_forecast", reference="forecast-only pathway")
        assessment.add("dates", label, None, value=[canonical["start_date"], canonical["end_date"]],
                       units="local calendar dates", reference="forecast calendar slice")
        assessment.add("location", label, None, value=[canonical["location"]] if canonical["location"] else [],
                       reference="forecast site filter")
        if canonical["role"]:
            assessment.add("role", label, None, value=canonical["role"], reference="configured role lens")
        try:
            reply, verification = verified_forecast(planner, assessment)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"type": "forecast", "reply": reply.text, "evidence": reply.source_evidence, "verification": verification}

    def review(self, workspace, token, identifier, revision, submit):
        with self.db.transaction(write=False) as conn:
            record = self.own(conn, workspace, token, identifier)
            if record["handoff"] and record["revision"] == revision:
                return self.public(record)
            canonical, trace = self.prepare_review(workspace, token, record, revision)
        forecast = self.forecast_handoff(workspace, record, canonical) if record["kind"] == "forecast" else None
        with self.db.transaction() as conn:
            record = self.own(conn, workspace, token, identifier)
            if record["handoff"] and record["revision"] == revision:
                return self.public(record)
            self.assert_current(workspace, token, record, revision)
            if record["kind"] == "wage":
                prepared = self.adaptive.prepare(workspace, token, ProposalRequest.model_validate(canonical))
                job = submit(workspace, token, lambda progress: {
                    "run_id": self.adaptive.execute(workspace, token, prepared, progress, guided=trace).id,
                })
                handoff = {"type": "wage", "job_id": job["id"]}
            elif record["kind"] == "absence":
                changes = self.workforce.changes
                if len(canonical["changes"]) == 1:
                    spec = AvailabilityChangeRequest.model_validate({
                        "parent_schedule_id": canonical["parent_schedule_id"], **canonical["changes"][0],
                    })
                    review = changes.propose(workspace, token, spec, guided_trace=trace)
                else:
                    spec = AvailabilityBatchRequest.model_validate(canonical)
                    review = changes.propose_batch(workspace, token, spec, guided_trace=trace)
                handoff = {"type": "absence", "review_id": review["id"]}
            else:
                handoff = forecast
            record["handoff"] = {**handoff, "specification": trace}
            self.save(conn, record)
        return self.public(record)


def install_guided_decisions(app, service, submit):
    router = APIRouter(prefix="/api/workspaces/{workspace}/guided-decisions", tags=["guided decisions"])

    @router.get("")
    def list_drafts(workspace: str, kind: Kind, source_id: Identifier, request: Request):
        return service.list(workspace, actor(request), kind, source_id)

    @router.post("", status_code=201)
    def start(workspace: str, payload: StartDraft, request: Request):
        return service.start(workspace, actor(request), payload)

    @router.patch("/{identifier}")
    def edit(workspace: str, identifier: Identifier, payload: EditDraft, request: Request):
        return service.edit(workspace, actor(request), identifier, payload)

    @router.post("/{identifier}/review")
    def review(workspace: str, identifier: Identifier, payload: DraftRevision, request: Request):
        return service.review(workspace, actor(request), identifier, payload.revision, submit)

    @router.post("/{identifier}/revision", status_code=201)
    def revise(workspace: str, identifier: Identifier, payload: DraftRevision, request: Request):
        return service.fork(workspace, actor(request), identifier, payload.revision)

    app.include_router(router)

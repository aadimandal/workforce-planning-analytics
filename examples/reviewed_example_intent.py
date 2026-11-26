"""Source checks and durable, dry-run requirement state for the reviewed-example experiment."""

from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import re
import sqlite3
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

REQUIRED = {
    "wage": ("site", "start_date", "budget_cents", "coverage"),
    "absence": ("site", "start_date", "worker_id", "availability"),
    "forecast": ("site", "start_date"),
    "protected": ("commitment", "cancellation_cents"),
    "repair": (),
    "queue": (),
}
COMMON = ("site", "start_date", "end_date", "parent")
POLICIES = ("break_minutes", "earliest_start", "latest_end", "rest_hours")
FIELDS = {
    "wage": (*COMMON, "budget_cents", "coverage", "role", "worker_id", *POLICIES, "commitment"),
    "absence": (*COMMON, "worker_id", "availability", "start_time", "end_time", *POLICIES, "commitment"),
    "forecast": (*COMMON, "role"),
    "protected": (*COMMON, "worker_id", "commitment", "cancellation_cents", *POLICIES),
    "repair": (*COMMON, "worker_id", "budget_cents", "coverage", "commitment", "cancellation_cents", *POLICIES),
    "queue": (*COMMON, "service_level", "max_wait_minutes"),
}
ROUTES = (
    ("queue", r"\b(?:queue|wait time|service level|call[- ]answer)"),
    ("repair", r"\b(?:repair|rebuild|reoptimi[sz]e|reshuffle)\b"),
    ("forecast", r"\b(?:forecast|predict|projection|demand outlook)\b"),
    ("absence", r"\b(?:unavailable|availability|absent|sick|leave|can(?:not|'t) work|can work|out sick|off duty|time off)\b"),
    ("protected", r"\b(?:release|protected shift|commitment|locked shift|shift-(?:maria|jordan))\b"),
    ("wage", r"\b(?:cap|wages?|payroll|budget|labor cost|spend|full coverage)\b|\$"),
)
OPERATIONS = set(FIELDS)
ISSUE_KEYS = {*set().union(*FIELDS.values()), "other_clause", "conflict", "reference", "repair", "queue"}
SPECIFIC = {
    "site": Literal["north", "south"],
    "worker_id": Literal["maria", "jordan", "riley", "lee-n", "lee-s"],
    "coverage": Literal["required", "minimize_shortages"],
    "availability": Literal["unavailable", "available"],
    "role": Literal["trainer", "desk"],
    "parent": Literal["plan-north", "plan-south", "parent"],
    "commitment": Literal["shift-maria", "shift-jordan"],
}
CORRECTION = re.compile(r"\b(?:actually|correction|correct that|change|make (?:that|it)|instead|rather|switch|only update|keep everything else|same as before)\b", re.I)
ANSWER = re.compile(r"^(?:\s*(?:yes|no)[,.! ]+)?\s*(?:north|south|\$\d|(?:lee-[ns]|maria|jordan|riley)\b|full coverage)", re.I)
REFERENCE = re.compile(r"\b(?:same as last time|usual (?:amount|location|site|cap)|site from last time|that employee|previous plan|same (?:place|site|shift)|there|former|the other site|their usual)\b", re.I)
SPLIT = re.compile(r"(?:[;\n]+|(?<!\d)\.\s+|,?\s+\b(?:but|except(?: for)?|provided(?: that)?|as long as|without|and also|also|so long as)\s+|,?\s+and\s+(?=(?:keep|give|require|ensure|do not|never|don't|only|respect|use|make|add|leave|exclude|let|one more)\b))", re.I)
POLICY_CUES = {
    "break_minutes": r"\b(?:break|meal period|meal relief|lunch)\b",
    "earliest_start": r"\b(?:no earlier than|nothing before|no shifts? before|start(?:s|ing)? (?:at|after) or after|earliest|begin before|clock in before|start before|no one (?:starts?|begins?) before)\b",
    "latest_end": r"\b(?:no later than|nothing after|latest|end(?:s|ing)? after|finish(?:es)? after)\b",
    "rest_hours": r"\b(?:rest|between (?:consecutive )?(?:shifts|assignments)|turnaround)\b",
}
WORKER = r"\b(maria|jordan|riley|lee-[ns])\b"
DATE = r"\b2026-02-(?:0[5-9]|1[0-2])\b"
TIME = r"\b(?:[01]?\d|2[0-3]):[0-5]\d\b"
NEGATION = r"\b(?:don't|do not|never|mustn't|cannot|can't|without|except|no|only)\b"
PROTECT = r"\b(?:keep|preserve|don't release|do not release|never release|protected|must stay|remain|lock)\b"


class TermsBase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def schemas():
    for operation, keys in FIELDS.items():
        terms = create_model(f"{operation.title()}Terms", __base__=TermsBase,
                             **{key: (SPECIFIC.get(key, str) | None, None) for key in keys})
        yield operation, create_model(
            f"{operation.title()}Extraction", __base__=TermsBase,
            terms=(terms, ...), unresolved=(list[str], Field(default_factory=list, max_length=10)),
        )


SCHEMAS = dict(schemas())


def choose_operation(text, immediate=None, open_operations=()):
    matches = [name for name, pattern in ROUTES if re.search(pattern, text, re.I)]
    if re.search(r"\b(?:back to|return to|revisit)\b", text, re.I) and matches:
        return matches[0]
    if matches and (not immediate or not CORRECTION.search(text) or len(matches) == 1):
        if matches[0] == "wage" and immediate in ("repair", "protected") and CORRECTION.search(text):
            return immediate
        return matches[0]
    if immediate:
        return immediate
    if len(open_operations) == 1:
        return open_operations[0]
    return matches[0] if matches else None


def clauses(text):
    # Retain the exact source, including the connector or negation, for each material fragment.
    positions = [match.start() for match in SPLIT.finditer(text)]
    cuts = [0, *positions, len(text)]
    return tuple(fragment.strip() for start, end in zip(cuts, cuts[1:])
                 if (fragment := text[start:end]).strip(" \n;,.!?"))


def find_all(pattern, text):
    return {match.group(1).casefold() for match in re.finditer(pattern, text, re.I)}


def dates(text):
    result = {match.group() for match in re.finditer(DATE, text)}
    for match in re.finditer(r"\b(?:february|feb\.?)\s+(\d{1,2})(?:st|nd|rd|th)?\b", text, re.I):
        day = int(match.group(1))
        if 5 <= day <= 12:
            result.add(date(2026, 2, day).isoformat())
    return result


def times(text):
    values = {match.group().zfill(5) for match in re.finditer(TIME, text)}
    for match in re.finditer(r"\b(1[0-2]|[1-9])(?::([0-5]\d))?\s*(am|pm)\b", text, re.I):
        hour, minute, interval = match.groups()
        values.add(f"{int(hour) % 12 + 12 * (interval.casefold() == 'pm'):02}:{minute or '00'}")
    return values


def money(text):
    tokens = find_all(r"\$\s*(\d+(?:,\d{3})*(?:\.\d{1,2})?)", text)
    tokens |= find_all(r"\b(\d+(?:,\d{3})*(?:\.\d{1,2})?)\s*(?:usd|dollars)\b", text)
    cents = {str(int(Decimal(token.replace(",", "")) * 100)) for token in tokens}
    cents |= find_all(r"\b(\d+)\s*cents\b", text)
    if re.search(r"\b(?:no (?:cancel(?:lation)? )?(?:pay|payment|fee)|zero (?:usd|dollars|pay|cents))\b", text, re.I):
        cents.add("0")
    return cents


def evidence(text, operation):
    result = {}
    result["site"] = find_all(r"\b(north|south)\b", re.sub(r"\b(?:plan|lee)-(?:north|south|[ns])\b", "", text, flags=re.I))
    result["start_date"] = result["end_date"] = dates(text)
    result["start_time"] = result["end_time"] = result["earliest_start"] = result["latest_end"] = times(text)
    result["worker_id"] = find_all(WORKER, re.sub(r"\bshift-(?:maria|jordan)\b", "", text, flags=re.I))
    result["role"] = find_all(r"\b(trainer|desk)\b", text)
    result["parent"] = find_all(r"\b(plan-north|plan-south|parent)\b", text)
    result["commitment"] = find_all(r"\b(shift-maria|shift-jordan)\b", text)
    result["budget_cents"] = result["cancellation_cents"] = money(text)
    result["break_minutes"] = result["max_wait_minutes"] = find_all(r"\b(\d+)\s*(?:-\s*)?(?:minute|min)", text)
    result["rest_hours"] = find_all(r"\b(\d+)\s*(?:-\s*)?(?:hour|hr)", text)
    result["service_level"] = find_all(r"\b(\d+)\s*%", text) | find_all(r"\b(\d+)\s*percent\b", text)
    coverage = set()
    if re.search(r"\b(?:full coverage|cover (?:every|all)|no (?:coverage )?(?:gaps|shortages)|all (?:demand|roles|intervals)|require coverage|no understaff)", text, re.I):
        coverage.add("required")
    if re.search(r"\b(?:allow (?:gaps|shortages)|permit (?:gaps|shortages)|minimi[sz]e (?:gaps|shortages)|gaps (?:are|if) |shortages (?:are|if) |some (?:gaps|shortages)|(?:shortage|gap)[- ]minimi[sz])", text, re.I):
        coverage.add("minimize_shortages")
    result["coverage"] = coverage
    availability = set()
    if re.search(r"\b(?:unavailable|absent|sick|leave|can(?:not|'t) work|off duty|time off|will be out|take .* off|cannot cover)\b", text, re.I):
        availability.add("unavailable")
    if re.search(r"\b(?:is available|available to work|can work|put .* back|restore|available again)\b", text, re.I):
        availability.add("available")
    result["availability"] = availability
    return {key: values for key, values in result.items() if key in FIELDS[operation] and values}


def findings(source, operation, sources):
    detected = {}
    observed = evidence(source, operation)
    for key, pattern in POLICY_CUES.items():
        if re.search(pattern, source, re.I):
            detected[key] = source
    if operation != "forecast" and re.search(PROTECT, source, re.I) and (
            operation not in ("protected",) or re.search(r"\b(?:keep|preserve|don't|do not|never|must stay|remain)\b", source, re.I)):
        if re.search(r"\b(?:shift|commitment|assignment|lock|protected)\b", source, re.I):
            detected["commitment"] = source
    if re.search(r"\blee\b(?!-[ns])", source, re.I) and not sources.get("worker_id"):
        detected["worker_id"] = source
    if REFERENCE.search(source) and not (sources.get("site") or sources.get("parent") or sources.get("worker_id")):
        detected["reference"] = source
    if len(observed.get("coverage", ())) > 1 or (len(observed.get("budget_cents", ())) > 1 and operation == "wage"):
        detected["conflict"] = source
    # Preserve detached residual fragments. A recognized value is insufficient to discharge a restrictive clause.
    added = bool(re.match(r"^[\s;,.]*(?:and|also|but|except|provided|as long|without|so long)\b", source, re.I))
    restriction = bool(re.search(r"\b(?:only if|except|must|ensure|require|cannot|never|don't|do not|provided|without)\b", source, re.I))
    resolved_negation = set(observed) & {"coverage", "availability", "cancellation_cents"}
    if not detected and ((added and not observed) or (restriction and added and not resolved_negation)):
        detected["other_clause"] = source
    if not detected and re.search(r"\b(?:exception|unless|other than|all but)\b", source, re.I):
        detected["other_clause"] = source
    return detected


def gate(text, operation, proposed, *, history=(), prior=None):
    """Reject unanchored fields and keep the source of every identified blocker."""
    prior = prior or {}
    old = prior.get("terms", {})
    tracked = prior.get("unresolved_source", {})
    correcting = bool(CORRECTION.search(text) or ANSWER.search(text))
    current = evidence(text, operation)
    backed = dict(current)
    for message in reversed(history):
        for key, candidates in evidence(message, operation).items():
            backed.setdefault(key, candidates)
    if old:
        for key, value in old.items():
            if not correcting:
                backed[key] = {value}
            else:
                backed.setdefault(key, {value})
    terms = dict(old)
    unanchored = {}
    for key, value in proposed.get("terms", {}).items():
        if value in backed.get(key, ()) and (key not in old or old[key] == value or correcting):
            terms[key] = value
        else:
            unanchored[key] = text
    unfilled = {key: text for key in REQUIRED[operation] if key not in terms}
    blocked = {}
    if operation in ("repair", "queue"):
        blocked[operation] = text
    indexed = []
    for source in clauses(text):
        hits = findings(source, operation, current)
        indexed.append({"source": source, "detected": sorted(hits)})
        blocked.update(hits)
    for key in tracked:
        if key in POLICIES or key in ("other_clause", "commitment", "repair", "queue") or key not in terms:
            blocked.setdefault(key, tracked[key])
    for key in proposed.get("unresolved", []):
        if key in ISSUE_KEYS and key not in terms:
            blocked.setdefault(key, text)
    unresolved = {**unfilled, **unanchored, **blocked}
    if "conflict" in unresolved:
        result = "clarify"
    elif any(k in unresolved for k in (*POLICIES, "commitment", "other_clause", "queue", "repair")
             if k != "commitment" or k in blocked):
        result = "unsupported"
    elif unresolved:
        result = "clarify"
    elif operation == "forecast":
        result = "read"
    else:
        result = "review"
    return {
        "operation": operation, "action": result, "terms": terms, "unresolved": sorted(unresolved),
    }, {
        "terms": terms, "unresolved_source": unresolved, "clauses": indexed,
        "unanchored_terms": sorted(unanchored), "writes": 0,
    }


class ClarificationLedger:
    """Append one ordered research receipt per isolated conversation turn."""

    def __init__(self, path: Path):
        self.path = path
        with sqlite3.connect(path) as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS receipts (
                conversation TEXT NOT NULL, turn INTEGER NOT NULL, operation TEXT NOT NULL,
                receipt TEXT NOT NULL, PRIMARY KEY (conversation, turn))""")

    def append(self, conversation, turn, operation, receipt):
        with sqlite3.connect(self.path) as connection:
            connection.execute("INSERT INTO receipts VALUES (?, ?, ?, ?)",
                               (conversation, turn, operation, json.dumps(receipt, sort_keys=True)))

    def latest(self, conversation):
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute(
                "SELECT operation, receipt FROM receipts WHERE conversation=? ORDER BY turn",
                (conversation,),
            ).fetchall()
        return {operation: json.loads(receipt) for operation, receipt in rows}

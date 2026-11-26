"""Fictional reviewed demonstrations and deterministic operation-local selection."""

from collections.abc import Mapping
from copy import deepcopy
import re
from typing import TypedDict


class ReviewCard(TypedDict):
    id: str
    text: str
    terms: dict[str, str]
    unresolved: list[str]
    tags: list[str]


# These teaching inputs are separate from this sprint's case inventory. Terms show
# the requested meaning. An unresolved entry can also mark an understood request
# that has no safe operational implementation.
FIXED: dict[str, ReviewCard] = {
    "wage": {
        "id": "teach-wage-base",
        "text": "At Velkrun, cap payroll at $275.40 from 2054-03-11 through 2054-03-14 with full coverage.",
        "terms": {"site": "velkrun", "start_date": "2054-03-11", "end_date": "2054-03-14",
                  "budget_cents": "27540", "coverage": "required"},
        "unresolved": [], "tags": [],
    },
    "absence": {
        "id": "teach-absence-base",
        "text": "Employee ID tressik is unavailable all day at Velkrun on 2054-03-19.",
        "terms": {"worker_id": "tressik", "site": "velkrun", "start_date": "2054-03-19",
                  "availability": "unavailable"},
        "unresolved": [], "tags": [],
    },
    "forecast": {
        "id": "teach-forecast-base",
        "text": "Forecast demand at Nardove from 2054-04-03 to 2054-04-06.",
        "terms": {"site": "nardove", "start_date": "2054-04-03", "end_date": "2054-04-06"},
        "unresolved": [], "tags": [],
    },
    "repair": {
        "id": "teach-repair-base",
        "text": "Review a repair of approved roster tessel-42 with a $309.85 cap. Minimize shortages if needed.",
        "terms": {"parent": "tessel-42", "budget_cents": "30985", "coverage": "minimize_shortages"},
        "unresolved": [], "tags": [],
    },
    "protected": {
        "id": "teach-protected-base",
        "text": "Review release of protected commitment pelvar-25 for $14.70 cancellation pay.",
        "terms": {"commitment": "pelvar-25", "cancellation_cents": "1470"},
        "unresolved": [], "tags": [],
    },
    "queue": {
        "id": "teach-queue-base",
        "text": "Guarantee a maximum wait of 11 minutes at Clinval on 2054-06-28.",
        "terms": {"site": "clinval", "start_date": "2054-06-28", "max_wait_minutes": "11"},
        "unresolved": ["queue"], "tags": ["wait"],
    },
}

SUPPLEMENTAL: dict[str, tuple[ReviewCard, ...]] = {
    "wage": (
        {
            "id": "teach-wage-break",
            "text": "Cap payroll at $256 with full coverage at Velkrun on 2054-03-12, with a 22-minute break.",
            "terms": {"site": "velkrun", "start_date": "2054-03-12", "budget_cents": "25600",
                      "coverage": "required", "break_minutes": "22"},
            "unresolved": ["break_minutes"], "tags": ["break"],
        },
        {
            "id": "teach-wage-shift-bounds",
            "text": "At Clinval on 2054-03-15, cap pay at $271, allow shortages, and schedule nobody before 07:35 or after 17:25.",
            "terms": {"site": "clinval", "start_date": "2054-03-15", "budget_cents": "27100",
                      "coverage": "minimize_shortages", "earliest_start": "07:35", "latest_end": "17:25"},
            "unresolved": ["earliest_start", "latest_end"], "tags": ["early", "late"],
        },
        {
            "id": "teach-wage-unresolved-scope",
            "text": "At that site on 2054-03-23, set a $292 cap. Allow shortages.",
            "terms": {"start_date": "2054-03-23", "budget_cents": "29200", "coverage": "minimize_shortages"},
            "unresolved": ["site"], "tags": ["site_reference"],
        },
        {
            "id": "teach-wage-coverage-conflict",
            "text": "At Nardove on 2054-03-25, cap wages at $285, require full coverage, and allow uncovered shifts.",
            "terms": {"site": "nardove", "start_date": "2054-03-25", "budget_cents": "28500"},
            "unresolved": ["coverage"], "tags": ["coverage_conflict"],
        },
    ),
    "absence": (
        {
            "id": "teach-absence-window",
            "text": "Employee ID zolvik can work at Nardove on 2054-04-07 only from 10:25 to 13:40.",
            "terms": {"worker_id": "zolvik", "site": "nardove", "start_date": "2054-04-07",
                      "availability": "available", "start_time": "10:25", "end_time": "13:40"},
            "unresolved": [], "tags": ["time_window"],
        },
        {
            "id": "teach-absence-reference",
            "text": "That employee is unavailable at Clinval on 2054-04-11.",
            "terms": {"site": "clinval", "start_date": "2054-04-11", "availability": "unavailable"},
            "unresolved": ["worker_id"], "tags": ["worker_reference"],
        },
        {
            "id": "teach-absence-exception",
            "text": "Employee ID vuress is out at Nardove on 2054-04-14 except 12:15–13:25.",
            "terms": {"worker_id": "vuress", "site": "nardove", "start_date": "2054-04-14"},
            "unresolved": ["availability", "start_time", "end_time"], "tags": ["exception", "time_window"],
        },
    ),
    "forecast": (
        {
            "id": "teach-forecast-role",
            "text": "Forecast Nardove demand for role glass-reader on 2054-04-16.",
            "terms": {"site": "nardove", "start_date": "2054-04-16", "role": "glass-reader"},
            "unresolved": [], "tags": ["role"],
        },
        {
            "id": "teach-forecast-date-reference",
            "text": "Forecast Clinval demand for that same week.",
            "terms": {"site": "clinval"}, "unresolved": ["start_date", "end_date"], "tags": ["date_reference"],
        },
        {
            "id": "teach-forecast-site-reference",
            "text": "Forecast demand there on 2054-04-29.",
            "terms": {"start_date": "2054-04-29"}, "unresolved": ["site"], "tags": ["site_reference"],
        },
    ),
    "repair": (
        {
            "id": "teach-repair-keep-commitment",
            "text": "Repair approved roster mericon-41 without moving protected commitment senvar-18. Cap pay at $309 and require full coverage.",
            "terms": {"parent": "mericon-41", "commitment": "senvar-18", "budget_cents": "30900",
                      "coverage": "required"},
            "unresolved": ["commitment"], "tags": ["protect"],
        },
        {
            "id": "teach-repair-break",
            "text": "Repair approved roster klorvon-76 for $318 with full coverage and a 27-minute break.",
            "terms": {"parent": "klorvon-76", "budget_cents": "31800", "coverage": "required", "break_minutes": "27"},
            "unresolved": ["break_minutes"], "tags": ["break"],
        },
        {
            "id": "teach-repair-shift-bounds",
            "text": "Repair approved roster tressal-36 with $316, allowing shortages. Keep starts at or after 08:20 and ends by 17:15.",
            "terms": {"parent": "tressal-36", "budget_cents": "31600", "coverage": "minimize_shortages",
                      "earliest_start": "08:20", "latest_end": "17:15"},
            "unresolved": ["earliest_start", "latest_end"], "tags": ["early", "late"],
        },
        {
            "id": "teach-repair-rest",
            "text": "Repair approved roster kalvor-13 with $311 and full coverage, keeping at least 12 hours of rest between shifts.",
            "terms": {"parent": "kalvor-13", "budget_cents": "31100", "coverage": "required", "rest_hours": "12"},
            "unresolved": ["rest_hours"], "tags": ["rest"],
        },
        {
            "id": "teach-repair-worker-exception",
            "text": "Repair approved roster narnex-29 with $312 and full coverage, but never move employee ID siltrix's shifts.",
            "terms": {"parent": "narnex-29", "budget_cents": "31200", "coverage": "required", "worker_id": "siltrix"},
            "unresolved": ["worker_id"], "tags": ["worker_exception"],
        },
        {
            "id": "teach-repair-parent-reference",
            "text": "Repair that roster at a cap of $333 with full coverage.",
            "terms": {"budget_cents": "33300", "coverage": "required"},
            "unresolved": ["parent"], "tags": ["parent_reference"],
        },
    ),
    "protected": (
        {
            "id": "teach-protected-negation",
            "text": "Do not release protected commitment wilrax-28.",
            "terms": {"commitment": "wilrax-28"}, "unresolved": ["commitment"], "tags": ["negation"],
        },
        {
            "id": "teach-protected-reference",
            "text": "Review release of that commitment for $17.80 cancellation pay.",
            "terms": {"cancellation_cents": "1780"}, "unresolved": ["commitment"], "tags": ["commitment_reference"],
        },
        {
            "id": "teach-protected-exception",
            "text": "Leave every protected commitment intact except kestral-64; review release of kestral-64 for zero cancellation pay.",
            "terms": {"commitment": "kestral-64", "cancellation_cents": "0"},
            "unresolved": [], "tags": ["exception"],
        },
    ),
    "queue": (
        {
            "id": "teach-queue-service",
            "text": "Guarantee 87% service level at Velkrun on 2054-06-10.",
            "terms": {"site": "velkrun", "start_date": "2054-06-10", "service_level": "87"},
            "unresolved": ["queue"], "tags": ["service"],
        },
        {
            "id": "teach-queue-wait-and-service",
            "text": "At Nardove on 2054-06-23, promise a maximum 9-minute wait and 92% service level.",
            "terms": {"site": "nardove", "start_date": "2054-06-23", "max_wait_minutes": "9", "service_level": "92"},
            "unresolved": ["queue"], "tags": ["service", "wait"],
        },
    ),
}


SIGNALS = {
    "break": r"\b(?:breaks?|meal periods?|uninterrupted meals?|lunch)\b",
    "early": r"\b(?:earliest(?: start)?|(?:starts? |schedul\w+ |shifts? )?before \d{1,2}:\d{2}|"
             r"(?:starts?|begin) (?:no earlier than|at or after|after))\b",
    "late": r"\b(?:latest(?: end)?|(?:ends?|finish\w*) (?:by|no later than|before)|"
            r"(?:no\b.{0,28}|not\b.{0,28}|nobody\b.{0,28})after \d{1,2}:\d{2})\b",
    "rest": r"\b(?:hours? of rest|rest (?:between|period)|turnaround)\b",
    "site_reference": r"\b(?:there|(?:that(?: same)?|the same|last) (?:site|location|store|facility))\b",
    "worker_reference": r"\b(?:(?:that(?: same)?|the same) (?:employee|worker|person)|she|he|them)\b",
    "date_reference": r"\b(?:(?:that(?: same)?|the same|previous) (?:day|dates?|period|week)|as before)\b",
    "parent_reference": r"\b(?:that(?: same)?|the same|previous) (?:approved )?(?:roster|plan|schedule|repair)\b",
    "commitment_reference": r"\b(?:that(?: same)?|the same|the previous) (?:protected )?(?:assignment|commitment|shift)\b",
    "exception": r"\b(?:except|unless|other than|excluding|only when)\b",
    "negation": r"\b(?:do not|don't|never|must not|cannot|can't|no)\b.{0,30}\b(?:release|move|drop|cancel)\b",
    "protect": r"\b(?:protect\w*|commitments?|leave\b.{0,30}\bintact|preserv\w*)\b",
    "worker_exception": r"\b(?:except|excluding|never move|only move|leave|don't move|do not move)\b"
                        r".{0,30}\b(?:employee|worker|staff)\b",
    "role": r"\b(?:role|position)\b",
    "service": r"\b(?:service level|answered within|served within|wait target|percentile)\b|\d\s*%",
    "wait": r"\b(?:wait(?:ing)?|queue delay)\b",
    "time_window": r"\b\d{1,2}:\d{2}\s*(?:to|through|until|–|—|-)\s*\d{1,2}:\d{2}\b",
}
PATTERNS = {tag: re.compile(pattern, re.IGNORECASE) for tag, pattern in SIGNALS.items()}
POSITIVE_COVERAGE = re.compile(r"(?<!not )(?<!never )(?<!don't )\brequire full coverage\b", re.IGNORECASE)
POSITIVE_SHORTAGE = re.compile(r"(?<!not )(?<!never )(?<!don't )\ballow (?:shortages|uncovered)\b", re.IGNORECASE)

PRIOR_TAGS = {
    "break_minutes": "break", "earliest_start": "early", "latest_end": "late", "rest_hours": "rest",
    "commitment": "protect", "start_time": "time_window", "end_time": "time_window", "role": "role",
    "service_level": "service", "max_wait_minutes": "wait",
}


def fixed_card(operation: str) -> list[dict]:
    """Return the single reviewed example for a recognized operation."""
    card = FIXED.get(operation)
    return [deepcopy(card)] if card else []


def complementary_cards(
    operation: str, text: str, prior_terms: Mapping[str, str] | None = None,
) -> list[dict]:
    """Select one topical demonstration and at most one with new signal coverage."""
    if operation not in FIXED:
        return []

    current = {tag for tag, pattern in PATTERNS.items() if pattern.search(text)}
    if operation == "wage" and POSITIVE_COVERAGE.search(text) and POSITIVE_SHORTAGE.search(text):
        current.add("coverage_conflict")
    previous = {PRIOR_TAGS[key] for key, value in (prior_terms or {}).items() if key in PRIOR_TAGS and value}
    active = current | previous
    ranked = sorted(
        (FIXED[operation], *SUPPLEMENTAL[operation]),
        key=lambda card: (len(current.intersection(card["tags"])), len(previous.intersection(card["tags"]))),
        reverse=True,
    )
    selected = []
    covered: set[str] = set()
    for card in ranked:
        matching = active.intersection(card["tags"])
        if matching - covered:
            selected.append(deepcopy(card))
            covered.update(matching)
            if len(selected) == 2:
                break
    return selected or fixed_card(operation)

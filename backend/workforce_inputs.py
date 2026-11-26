"""Parse and validate the versioned employee and availability import formats."""
from collections import defaultdict
import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from re import fullmatch
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from planning_engine.named import Availability, WeekUsage, Worker, local_offset
from tabular_input import read_upload_isolated as read_upload


ROSTER_COLUMNS = (
    "worker_id", "display_name", "eligibility", "skills", "hourly_wage_usd",
    "minimum_paid_shift_minutes", "maximum_paid_shift_minutes", "maximum_weekly_paid_minutes",
    "contracted_weekly_paid_minutes",
)
AVAILABILITY_COLUMNS = (
    "kind", "worker_id", "location_id", "start", "end", "week_start", "outside_plan_paid_minutes",
)
TEMPLATES = {
    "roster": (ROSTER_COLUMNS, (("demo-01", "Demo worker", "north:trainer|south:trainer", "training", "18.25", 120, 480, 2400, 1200),)),
    "availability": (AVAILABILITY_COLUMNS, (
        ("availability", "demo-01", "north", "2026-03-09T08:00", "2026-03-09T12:00", "", ""),
        ("absence", "demo-01", "north", "2026-03-09T10:00", "2026-03-09T11:00", "", ""),
        ("outside_plan", "demo-01", "", "", "", "2026-03-09", 0),
    )),
}
MAX_IMPORT_BYTES = 2 * 1024 * 1024
ROSTER_LIMIT = 80
AVAILABILITY_LIMIT = 10_000


def columns(filename, content, sheet, kind, maximum, content_type=None):
    if len(content) > MAX_IMPORT_BYTES:
        raise ValueError("Workforce files may contain at most 2 MB of data.")
    table, sheets, selected = read_upload(filename, content, dtype=str, sheet=sheet, content_type=content_type)
    expected = TEMPLATES[kind][0]
    if set(table.columns) != set(expected):
        raise ValueError(f"Use the {kind} template's exact column headers.")
    if not 1 <= len(table) <= maximum:
        raise ValueError(f"Supply between 1 and {maximum:,} {kind} rows.")
    if sheet is None and len(sheets) > 1:
        raise ValueError("Specify the worksheet name for a multi-sheet workforce workbook.")
    return table.fillna("").to_dict(orient="records"), selected


def safe_text(value, field, maximum=100, *, empty=False):
    value = value.strip()
    if (not value and not empty) or len(value) > maximum or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{field} must be valid text of at most {maximum} characters.")
    return value


def integer(value, field, *, empty=False):
    value = value.strip()
    if not value and empty:
        return None
    if not fullmatch(r"[0-9]{1,7}", value):
        raise ValueError(f"{field} must be a nonnegative whole number of minutes.")
    return int(value)


def wage_cents(value):
    value = value.strip()
    if not fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,2})?", value):
        raise ValueError("hourly_wage_usd must be a nonnegative USD amount with up to two decimals.")
    return int(Decimal(value) * 100)


def validation_message(error):
    return error.errors(include_url=False, include_context=False, include_input=False)[0]["msg"]


def parse_roster(filename, content, sheet, timezone, weekday, approved_input=None, *, content_type=None):
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("Use an IANA timezone such as America/Indiana/Indianapolis.") from error
    if not 0 <= weekday <= 6:
        raise ValueError("Workweek start must be between 0 (Monday) and 6 (Sunday).")
    rows, selected = columns(filename, content, sheet, "roster", ROSTER_LIMIT, content_type)
    employees = {}
    for line, row in enumerate(rows, 2):
        try:
            items = [value.split(":") for value in row["eligibility"].split("|")]
            if not all(len(parts) == 2 for parts in items):
                raise ValueError("eligibility must use location:role pairs separated by |.")
            pairs = {tuple(safe_text(value, "Eligibility") for value in pair) for pair in items}
            if len(pairs) != len(items):
                raise ValueError("Eligibility pairs must be unique for each employee.")
            contracted = integer(row["contracted_weekly_paid_minutes"], "Contracted weekly time", empty=True)
            employee = Worker.model_validate({
                "worker_id": row["worker_id"].strip(),
                "eligibility": [{"location_id": location, "role_id": role} for location, role in sorted(pairs)],
                "skills": [safe_text(value, "Skill") for value in row["skills"].split("|")] if row["skills"].strip() else [],
                "availability": [], "outside_plan_paid_minutes": [],
                "hourly_wage_cents": wage_cents(row["hourly_wage_usd"]),
                **{name: integer(row[name], name) for name in ROSTER_COLUMNS[5:8]},
            })
            if employee.worker_id in employees:
                raise ValueError("Employee identifiers must be unique within a roster.")
            if contracted is not None and contracted > employee.maximum_weekly_paid_minutes:
                raise ValueError("Contracted weekly time exceeds the employee's maximum weekly time.")
            entry = employee.model_dump(mode="json", exclude={"availability", "outside_plan_paid_minutes",
                                        "maximum_daily_paid_minutes", "outside_plan_daily_paid_minutes"})
            entry["skills"].sort()
            if os.environ.get("WPA_BUSINESS_PILOT") == "1" and row["display_name"].strip() != employee.worker_id:
                raise ValueError("Pilot rosters must use the scheduling ID as display_name. Keep the name mapping outside this application.")
            employees[employee.worker_id] = {
                **entry, "display_name": safe_text(row["display_name"], "Display name"),
                "contracted_weekly_paid_minutes": contracted,
            }
        except (ValueError, InvalidOperation) as error:
            detail = validation_message(error) if isinstance(error, ValidationError) else str(error)
            raise ValueError(f"Roster row {line}: {detail}") from error
    roster = {"timezone": timezone, "workweek_start_weekday": weekday, "employees": list(employees.values())}
    if os.environ.get("WPA_BUSINESS_PILOT") == "1" and len(employees) > 40:
        raise ValueError("Pilot rosters are limited to forty pseudonymous employees.")
    if approved_input is not None:
        validate_roster_scope(roster, approved_input)
    roster["employees"].sort(key=lambda person: person["worker_id"])
    return roster, selected


def validate_roster_scope(roster, approved):
    if roster["timezone"] != approved["timezone"]:
        raise ValueError("The roster and approved planning input must use the same timezone.")
    roles = {role["role_id"] for role in approved["config"]["roles"]}
    sites = {window["location_id"] for window in approved["observation_windows"]}
    for worker in roster["employees"]:
        if any(pair["role_id"] not in roles or pair["location_id"] not in sites for pair in worker["eligibility"]):
            raise ValueError(f"Employee ID {worker['worker_id']} has an eligibility pair outside the approved roles or locations.")


def snapshot_interval(start_date, end_date):
    if not date(1900, 1, 1) <= start_date <= end_date < date(2101, 1, 1):
        raise ValueError("Provide an inclusive availability date range between 1900 and 2100.")
    if (end_date - start_date).days >= 66:
        raise ValueError("An availability snapshot supports at most 66 calendar dates, including any paid buffers.")
    return datetime.combine(start_date, time()), datetime.combine(end_date + timedelta(days=1), time())


def reject_overlaps(entries):
    grouped = defaultdict(list)
    for entry in entries:
        if entry["kind"] != "outside_plan":
            grouped[entry["worker_id"], entry["kind"]].append(entry)
    for (_, kind), intervals in grouped.items():
        ordered = sorted(intervals, key=lambda row: row["start"])
        for previous, current in zip(ordered, ordered[1:]):
            if current["start"] < previous["end"]:
                raise ValueError(f"An employee has overlapping {kind} windows. Review the source timestamps before importing.")


def parse_availability(filename, content, sheet, roster, start_date, end_date, *, content_type=None):
    start, end = snapshot_interval(start_date, end_date)
    rows, selected = columns(filename, content, sheet, "availability", AVAILABILITY_LIMIT, content_type)
    employees = {worker["worker_id"]: {pair["location_id"] for pair in worker["eligibility"]}
                 for worker in roster["employees"]}
    zone = ZoneInfo(roster["timezone"])
    weekly, entries = set(), []
    for line, row in enumerate(rows, 2):
        row = {key: value.strip() for key, value in row.items()}
        kind, employee, site = row["kind"], row["worker_id"], row["location_id"]
        try:
            if employee not in employees:
                raise ValueError("Employee ID does not belong to this roster version.")
            if kind == "outside_plan":
                if site or row["start"] or row["end"]:
                    raise ValueError("Outside-plan entries must leave location and interval fields blank.")
                entry = WeekUsage(week_start=row["week_start"], outside_plan_paid_minutes=integer(
                    row["outside_plan_paid_minutes"], "Outside-plan paid time"))
                key = employee, entry.week_start
                if (entry.week_start.weekday() != roster["workweek_start_weekday"] or key in weekly or
                        not (start.date() - timedelta(days=6) <= entry.week_start < end.date())):
                    raise ValueError("Supply one entry per employee and affected workweek using the roster's week boundary.")
                weekly.add(key)
            elif kind in {"availability", "absence"}:
                if row["week_start"] or row["outside_plan_paid_minutes"]:
                    raise ValueError("Interval rows must leave weekly fields blank.")
                if (kind == "availability" or site) and site not in employees[employee]:
                    raise ValueError("The employee is not eligible at the listed location.")
                entry = Availability(location_id=site or "*", start=row["start"], end=row["end"])
                begin_offset = local_offset(entry.start, zone)
                end_offset = local_offset(entry.end - timedelta(microseconds=1), zone)
                if entry.start < start or entry.end > end or begin_offset is None or begin_offset != end_offset:
                    raise ValueError("Use unambiguous local minutes within the snapshot and split windows at daylight-saving transitions.")
            else:
                raise ValueError("kind must be availability, absence or outside_plan.")
            fields = entry.model_dump(mode="json")
            if kind == "absence" and not site:
                fields["location_id"] = None
            entries.append({"kind": kind, "worker_id": employee, **fields})
        except ValueError as error:
            detail = validation_message(error) if isinstance(error, ValidationError) else str(error)
            raise ValueError(f"Availability row {line}: {detail}") from error
    reject_overlaps(entries)
    entries.sort(key=lambda row: (row["worker_id"], row["kind"], row.get("start", row.get("week_start"))))
    return {"start_date": start_date.isoformat(), "end_date": end_date.isoformat(), "entries": entries}, selected


def available_parts(windows, absences):
    available = []
    for window in windows:
        start, end, site = window["start"], window["end"], window["location_id"]
        for absence in absences:
            if absence["location_id"] not in {None, site} or absence["end"] <= start or absence["start"] >= end:
                continue
            if start < absence["start"]:
                available.append({"location_id": site, "start": start, "end": absence["start"]})
            start = max(start, absence["end"])
        if start < end:
            available.append({"location_id": site, "start": start, "end": end})
    return available


def worker_profiles(roster, snapshot):
    inputs = defaultdict(lambda: defaultdict(list))
    for entry in snapshot["entries"]:
        inputs[entry["worker_id"]][entry["kind"]].append({key: value for key, value in entry.items()
                                                         if key not in {"worker_id", "kind"}})
    return [{**{key: value for key, value in person.items() if key not in {"display_name", "contracted_weekly_paid_minutes"}},
             "availability": available_parts(inputs[person["worker_id"]]["availability"], inputs[person["worker_id"]]["absence"]),
             "outside_plan_paid_minutes": inputs[person["worker_id"]]["outside_plan"]} for person in roster["employees"]]

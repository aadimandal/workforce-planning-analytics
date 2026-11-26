"""Audit KAHO data set 1 from pinned XML using daily matching and Hall bounds."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import date, time, timedelta
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from subprocess import run
from xml.etree import ElementTree as ET
from zipfile import ZipFile


ARCHIVE_SHA = "381b721d3eeda3a282076275fcaea721c921d8a3affde627411fa45c73d1fc35"
SCHEMA_SHA = "e7279d9fb2d20efad3a92047f4a736eda3b4d333a98ec9bdd36768f7479c0bca"
DAY = timedelta(days=1)
MINUTES_PER_DAY = 1440
UNKNOWN_SKILL = "-1"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class Requirement:
    day: date
    skill: str
    shifts: tuple[str, ...]
    minimum: int
    norm: int
    maximum: int
    weight: int


@dataclass(frozen=True)
class Shift:
    start: int
    end: int
    paid: int
    offset: str


@dataclass(frozen=True)
class Input:
    ward: str
    scenario: str
    start: date
    end: date
    employees: dict
    shifts: dict[str, Shift]
    employment: dict
    locks: set
    shifts_in_roster: dict
    requirements: list[Requirement]
    source: dict


def xml_date(node, name="Date"):
    return date.fromisoformat(node.findtext(name))


def xml_clock(node, name):
    stamp = time.fromisoformat(node.findtext(name))
    if stamp.second or stamp.microsecond:
        raise ValueError(f"Non-minute-aligned {name}")
    return 60 * stamp.hour + stamp.minute, stamp.strftime("%z")


def unique_entries(nodes, key):
    entries = {key(node): node for node in nodes}
    if len(entries) != len(nodes) or None in entries:
        raise ValueError("Source records have a missing or duplicate identifier")
    return entries


def read_input(member, data):
    _, ward, scenario = Path(member).stem.split("-")
    root = ET.fromstring(data)
    definitions = root.find("ScheduleDefinitions")
    period = root.find("SchedulePeriod")
    start, end = xml_date(period, "StartDate"), xml_date(period, "EndDate")
    assert start <= end and WEEKDAYS[start.weekday()] == period.findtext("StartDayOfWeek")
    people = unique_entries(definitions.findall("Employees/Employee"), lambda row: row.findtext("ID"))
    skill_types = unique_entries(definitions.findall("SkillTypes/SkillType"), lambda row: row.findtext("ID"))
    employees = {person: tuple(row.text for row in node.findall("SkillTypes/SkillTypeID"))
                 for person, node in people.items()}
    distinct_skills = set(skill_types)
    assert all(skills and len(skills) == len(set(skills)) and set(skills) <= distinct_skills
               for skills in employees.values())
    employment = {person: [(xml_date(job, "StartDate"), xml_date(job, "EndDate"))
                           for job in node.findall("EmploymentHistory/Employment")]
                  for person, node in people.items()}
    assert all(periods and all(begin <= finish for begin, finish in periods) for periods in employment.values())
    shifts = {}
    shift_nodes = unique_entries(definitions.findall("ShiftTypes/ShiftType"), lambda row: row.findtext("ID"))
    for shift_id, node in shift_nodes.items():
        begins, start_offset = xml_clock(node, "StartTime")
        ends, finish_offset = xml_clock(node, "EndTime")
        assert start_offset == finish_offset
        paid, remainder = divmod(int(node.findtext("JobTime")), 60)
        assert not remainder and paid >= 0 and (not paid or begins != ends)
        shifts[shift_id] = Shift(begins, ends + MINUTES_PER_DAY * (ends < begins), paid, start_offset)

    locks = [(row.findtext("EmployeeID"), xml_date(row)) for row in root.findall("ScheduleLocks/ScheduleLock")]
    assert all(person in employees for person, _ in locks)
    assignments = {}
    for person in root.findall("Schedule/EmployeeSchedule"):
        employee = person.findtext("EmployeeID")
        assert employee in employees
        for row in person.findall("Shifts/Shift"):
            day = xml_date(row)
            shift, skill = row.findtext("ShiftTypeID"), row.findtext("SkillTypeID")
            assert (employee, day) not in assignments and shift in shifts
            assert skill == UNKNOWN_SKILL or skill in distinct_skills
            assignments[employee, day] = (shift, skill)

    indexed_rules = defaultdict(list)
    requirements = []
    for row in root.findall("ScheduleRequirements/ScheduleRequirement"):
        day, skill = xml_date(row), row.findtext("SkillTypeID")
        eligible_shifts = tuple(sorted(shift.text for shift in row.findall("ShiftTypes/ShiftTypeID")))
        minimum, norm, maximum, weight = (int(row.findtext(key)) for key in ("Min", "Norm", "Max", "Weight"))
        assert start <= day <= end and skill in distinct_skills and eligible_shifts
        assert len(set(eligible_shifts)) == len(eligible_shifts) and set(eligible_shifts) <= shifts.keys()
        assert minimum >= 0 and norm >= minimum and (maximum == -1 or maximum >= norm)
        requirements.append(Requirement(day, skill, eligible_shifts, minimum, norm, maximum, weight))
        for shift in eligible_shifts:
            indexed_rules[day, skill, shift].append(len(requirements) - 1)

    # In these files, each employee assignment can serve at most one demand row.
    assert all(len(rows) == 1 for rows in indexed_rules.values())
    dated_nodes = (root.findall("ScheduleRequirements/ScheduleRequirement") + root.findall("ScheduleLocks/ScheduleLock")
                   + root.findall("Schedule/EmployeeSchedule/Shifts/Shift"))
    assert all((xml_date(node) - start).days == int(node.findtext("DayIndex")) for node in dated_nodes)
    agreements = definitions.findall("Employees/Employee/EmploymentHistory/Employment")
    assert all((xml_date(node, f"{prefix}Date") - start).days == int(node.findtext(f"{prefix}DayIndex"))
               for node in agreements for prefix in ("Start", "End"))
    native_constraints = Counter(child.tag for child in definitions.findall(
        "ConstraintSets/ConstraintSet/Constraints/Constraint/Details/*"))
    requests = Counter(child.tag for reqs in definitions.findall("Employees/Employee/Requests") for child in reqs)
    source = {"member": member, "xml_sha256": sha256(data).hexdigest(), "day_indices_checked": len(dated_nodes),
              "employment_boundary_indices_checked": 2 * len(agreements),
              "duplicate_lock_entries": len(locks) - len(set(locks)),
              "skill_types": len(distinct_skills), "requests": dict(requests),
              "horizontal_constraint_elements": dict(native_constraints),
              "max_minus_one_rows": sum(row.maximum == -1 for row in requirements),
              "norm_differs_from_min_rows": sum(row.norm != row.minimum for row in requirements)}
    return Input(ward, scenario, start, end, employees, shifts, employment,
                 {(employee, day) for employee, day in locks if start <= day <= end}, assignments, requirements, source)


def interval(case, day, shift_id):
    shift = case.shifts[shift_id]
    origin = day.toordinal() * MINUTES_PER_DAY
    return origin + shift.start, origin + shift.end


def is_overlap(left, right):
    return max(left[0], right[0]) < min(left[1], right[1])


def stage_domains(case):
    """Return exact assignment domain and diagnostic supersets from raw XML."""
    day_range = [case.start + offset * DAY for offset in range((case.end - case.start).days + 1)]
    defined = defaultdict(set)
    for row in case.requirements:
        defined[row.day].update((row.skill, shift) for shift in row.shifts if case.shifts[shift].paid > 0)
    full_staff, qualified, employed, locked, fixed, final = ({}, {}, {}, {}, {}, {})
    required = set()
    history = defaultdict(list)
    for (employee, day), (shift, skill) in case.shifts_in_roster.items():
        if day in (case.start - DAY, case.end + DAY) and case.shifts[shift].paid > 0:
            history[employee].append((day, shift, skill))
    for day, employee in product(day_range, case.employees):
        key = employee, day
        skills = case.employees[employee]
        full_staff[key] = defined[day]
        qualified[key] = {(skill, shift) for skill, shift in full_staff[key] if skill in skills}
        active = any(begin <= day <= end for begin, end in case.employment[employee])
        employed[key] = qualified[key] if active else set()
        scheduled = case.shifts_in_roster.get(key)
        frozen = key in case.locks
        if not scheduled:
            locked[key] = set() if frozen else employed[key]
            fixed[key] = locked[key]
        else:
            shift, skill = scheduled
            paid = case.shifts[shift].paid > 0
            if skill == UNKNOWN_SKILL:
                carry = {(role, s) for role, s in qualified[key] if s == shift}
                immutable = not carry
            else:
                immutable = (skill, shift) not in qualified[key]
                assert skill in skills
                carry = {(UNKNOWN_SKILL if immutable else skill, shift)}
            if (frozen or immutable) and paid:
                assert active
                required.add(key)
                carry = carry or {(UNKNOWN_SKILL, shift)}
            if not paid:
                carry = set()
            locked[key] = carry if frozen else employed[key]
            fixed[key] = carry if frozen or immutable else employed[key]
        final[key] = {(skill, shift) for skill, shift in fixed[key]
                      if not any(is_overlap(interval(case, day, shift), interval(case, adjacent, external_shift))
                                 for adjacent, external_shift, _ in history[employee])}
    assert all(final[key] for key in required)
    return (full_staff, qualified, employed, locked, fixed, final), required, history


def maximum_matching(edges):
    """Return the matched worker-to-unit map and a maximum-deficiency Hall set."""
    matched = {}

    def augment(unit, visited):
        for worker in edges[unit]:
            if worker in visited:
                continue
            visited.add(worker)
            if worker not in matched or augment(matched[worker], visited):
                matched[worker] = unit
                return True
        return False

    for unit in range(len(edges)):
        augment(unit, set())
    reached = set(range(len(edges))) - set(matched.values())
    frontier = deque(sorted(reached))
    neighbors = set()
    while frontier:
        unit = frontier.popleft()
        for worker in edges[unit]:
            if worker in neighbors:
                continue
            neighbors.add(worker)
            other_unit = matched[worker]
            if other_unit not in reached:
                reached.add(other_unit)
                frontier.append(other_unit)
    assert len(reached) - len(neighbors) == len(edges) - len(matched)
    return matched, reached, neighbors


def measure_daily(case, domain, details=False):
    nodes = defaultdict(list)
    row_neighbors = {}
    for index, row in enumerate(case.requirements):
        if not row.minimum:
            continue
        nodes[row.day].extend([index] * row.minimum)
        covered = {(row.skill, shift) for shift in row.shifts}
        row_neighbors[index] = tuple(employee for employee in sorted(case.employees)
                                     if domain[employee, row.day] & covered)
    lower_bound = 0
    hall_days = []
    for day, unit_rows in sorted(nodes.items()):
        edges = [row_neighbors[index] for index in unit_rows]
        matching, reached, neighbors = maximum_matching(edges)
        lower_bound += len(edges) - len(matching)
        if details and reached:
            cut = Counter(unit_rows[i] for i in reached)
            hall_days.append({"day": day.isoformat(), "day_demand": len(edges), "day_capacity": len(matching),
                              "demand_in_cut": len(reached), "staff_in_cut": len(neighbors),
                              "deficit": len(reached) - len(neighbors),
                              "rows": [{"xml_row_one_based": index + 1, "skill": case.requirements[index].skill,
                                        "shift_set": case.requirements[index].shifts, "minimum": minimum,
                                        "available_qualified_staff": len(row_neighbors[index])}
                                       for index, minimum in sorted(cut.items())]})
    row_deficit = sum(max(0, case.requirements[index].minimum - len(people)) for index, people in row_neighbors.items())
    return {"shortage_lower_bound": lower_bound, "row_shortage_lower_bound": row_deficit,
            "matching_days_with_shortfall": len(hall_days), "hall_certificates": hall_days}


def compare_adapter(case, current, limit, domain, required, history):
    assert (case.start, case.end, case.locks) == (current.start, current.end, current.locks)
    assert {employee: frozenset(skills) for employee, skills in case.employees.items()} == current.qualified
    assert {employee: tuple(periods) for employee, periods in case.employment.items()} == current.employed
    assert {key: (shift.start, shift.end, shift.paid) for key, shift in case.shifts.items()} == {
        key: (shift.start, shift.end, shift.paid_minutes) for key, shift in current.shifts.items()}
    assert [(row.day, row.skill, frozenset(row.shifts), row.minimum) for row in case.requirements] == [
        (row.day, row.skill, row.shifts, row.minimum) for row in current.requirements]
    assert case.shifts_in_roster == {(row.employee, row.day): (row.shift, row.skill) for row in current.input_rows}
    assert {employee: sorted(rows) for employee, rows in history.items() if rows} == {
        employee: sorted((row.day, row.shift, row.skill) for row in rows)
        for employee, rows in limit.history.items() if rows}
    assert required == limit.required
    assert domain == {key: {(row.skill, row.shift) for row in rows} for key, rows in limit.choices.items()}
    for row, choices in zip(case.requirements, limit.by_requirement, strict=True):
        covered = {(row.skill, shift) for shift in row.shifts}
        expected = {(employee, day, skill, shift) for (employee, day), options in domain.items() if day == row.day
                    for skill, shift in options & covered}
        assert expected == {(item.employee, item.day, item.skill, item.shift) for item in choices}


def read_paid_sample(files, case, scenario):
    output_ward = case.ward
    if case.ward == "Meal Preparation":
        output_ward = "Meal"
    if case.ward == "Palliative Care":
        output_ward = "Palliatieve" if scenario == "Absence" else "Palliative"
    members = [name for name in files.namelist() if f"/Dataout-{output_ward}-{scenario}-" in name]
    assert len(members) == 1
    data = files.read(members[0])
    root = ET.fromstring(data)
    rows = []
    for person in root.findall("Schedule/EmployeeSchedule"):
        employee = person.findtext("EmployeeID")
        assert employee in case.employees
        for row in person.findall("Shifts/Shift"):
            day, shift = xml_date(row), row.findtext("ShiftTypeID")
            if case.start <= day <= case.end and case.shifts[shift].paid > 0:
                rows.append((employee, day, shift, row.findtext("SkillTypeID")))
    assert len(rows) == len(set(rows)) and len(rows) == len({(employee, day) for employee, day, _, _ in rows})
    return set(rows), sha256(data).hexdigest()


def schema_diagnostic(data, schema):
    def validate(document):
        result = run(["xmllint", "--nonet", "--noout", "--schema", str(schema), "-"],
                     input=document, capture_output=True)
        return {"exit": result.returncode, "messages": result.stderr.decode().strip().splitlines()}

    original = validate(data)
    if original["exit"] == 0:
        return {"original": original}
    # Keep the source and modeling input byte-identical. Try only schema ordering on a copy to
    # establish whether it accounts for the schema rejection, independently of the calculations.
    root = ET.fromstring(data)
    for node, order in ((root, ("Reference", "Parameters", "SchedulePeriod", "Schedule", "ScheduleLocks",
                              "ScheduleRequirements", "ScheduleDefinitions")),
                        (root.find("ScheduleDefinitions"), ("Holidays", "SkillTypes", "ShiftTypes", "ConstraintSets",
                                                            "Employees", "Weights"))):
        node[:] = sorted(node, key=lambda child: order.index(child.tag))
    return {"original": original, "reordered_copy": validate(ET.tostring(root, encoding="utf-8"))}


def audit(archive, schema, previous):
    from examples.edelman_studio_external_kaho import read_cases, restrictions

    archive_sha = sha256(archive.read_bytes()).hexdigest()
    schema_sha = sha256(schema.read_bytes()).hexdigest() if schema else None
    if archive_sha != ARCHIVE_SHA or (schema and schema_sha != SCHEMA_SHA):
        raise ValueError("Use the pinned KAHO archive and published data set 1 schema")
    adapter = {(case.ward, case.scenario): (case, restrictions(case)) for case in read_cases(archive)}
    published = {(entry["ward"], entry["scenario"]): entry for entry in json.loads(previous.read_text())["results"]}
    cases = []
    raw = {}
    with ZipFile(archive) as files:
        for name in sorted(files.namelist()):
            if "/data set 1/Input/" not in name or not name.endswith(".xml"):
                continue
            data = files.read(name)
            validation = schema_diagnostic(data, schema) if schema else None
            case = read_input(name, data)
            stages, required, history = stage_domains(case)
            domain = stages[-1]
            key = (case.ward, case.scenario)
            raw[key] = case
            prior_case, prior_limits = adapter[key]
            compare_adapter(case, prior_case, prior_limits, domain, required, history)
            sample, sample_hash = read_paid_sample(files, case, case.scenario)
            reference, reference_hash = read_paid_sample(files, case, "Normal")
            assert sample == {(row.employee, row.day, row.shift, row.skill) for row in prior_case.sample}
            assert reference == {(row.employee, row.day, row.shift, row.skill) for row in prior_case.reference}
            defined = {(row.day, row.skill, shift) for row in case.requirements for shift in row.shifts}
            normalized_reference = {(person, day, shift, skill if (day, skill, shift) in defined else UNKNOWN_SKILL)
                                    for person, day, shift, skill in reference}
            assert normalized_reference == {(row.employee, row.day, row.shift, row.skill) for row in prior_limits.reference}
            measures = {stage: measure_daily(case, options, stage == "restricted") for stage, options in zip(
                ("headcount", "qualified", "employed", "locked", "fixed", "restricted"), stages)}
            exact = published[key]["coverage_floor"]
            floor = measures["restricted"]["shortage_lower_bound"]
            assert exact["stages"]["shortage"] == "OPTIMAL" and floor == exact["shortage_units"]
            assert measures["restricted"]["row_shortage_lower_bound"] == published[key]["row_shortage_lower_bound"]
            demand = sum(row.minimum for row in case.requirements)
            roles_on_fixed_unknown = Counter(len({skill for skill, _ in domain[key] if skill != UNKNOWN_SKILL})
                                            for key in required if case.shifts_in_roster[key][1] == UNKNOWN_SKILL)
            cases.append({"ward": case.ward, "scenario": case.scenario, "start": case.start.isoformat(),
                          "end": case.end.isoformat(), "employees": len(case.employees), "shifts": len(case.shifts),
                          "coverage_rows": len(case.requirements), "demand_units": demand, "max_daily_coverage_capacity": demand - floor,
                          "available_paid_employee_days": sum(bool(values) for values in domain.values()),
                          "in_horizon_employee_day_locks": len(case.locks), "explicit_locked_off_days": len(case.locks - required),
                          "unlocked_preassigned_paid_days": len(required - case.locks), "paid_fixed_days": len(required),
                          "options": sum(map(len, domain.values())), "fixed_unknown_paid_role_choices": dict(roles_on_fixed_unknown),
                          "overnight_paid_shift_types": sum(shift.paid > 0 and shift.end > MINUTES_PER_DAY for shift in case.shifts.values()),
                          "boundary_paid_assignments": sum(map(len, history.values())),
                          "boundary_options_removed": sum(len(options - domain[k]) for k, options in stages[-2].items()),
                          "xml_clock_offsets": sorted({shift.offset for shift in case.shifts.values()}),
                          "schema_diagnostics": validation,
                          "raw_paid_reference_count": len(reference), "raw_paid_reference_sha256": reference_hash,
                          "raw_paid_sample_count": len(sample), "raw_paid_sample_sha256": sample_hash,
                          "source": case.source, "stages": measures, "prior_cp_sat_floor": exact["shortage_units"],
                          "strict_full_coverage": floor == 0})
    for result in cases:
        ward, scenario = result["ward"], result["scenario"]
        case, normal = raw[ward, scenario], raw[ward, "Normal"]
        assert (case.start, case.end, case.employees, case.shifts, case.employment) == (
            normal.start, normal.end, normal.employees, normal.shifts, normal.employment)
        def demand_rows(source):
            return {(row.day, row.skill, row.shifts): row.minimum for row in source.requirements}

        normal_demand, demand = demand_rows(normal), demand_rows(case)
        result["change_from_normal"] = {"rows_added": len(demand.keys() - normal_demand.keys()),
                                        "rows_removed": len(normal_demand.keys() - demand.keys()),
                                        "shared_minimum_changed": sum(demand[key] != normal_demand[key]
                                                                      for key in demand.keys() & normal_demand.keys()),
                                        "locks_added": len(case.locks - normal.locks),
                                        "locks_removed": len(normal.locks - case.locks)}
    assert {(row["ward"], row["scenario"]) for row in cases} == adapter.keys() == published.keys()
    return {"archive_sha256": archive_sha, "source_schema_sha256": schema_sha,
            "previous_receipt_sha256": sha256(previous.read_bytes()).hexdigest(), "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("previous", type=Path, help="Archived CP-SAT case results")
    parser.add_argument("output", type=Path)
    parser.add_argument("--schema", type=Path, help="Pinned publisher XSD, validated locally with xmllint")
    args = parser.parse_args()
    evidence = audit(args.archive, args.schema, args.previous)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()

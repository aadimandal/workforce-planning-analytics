"""Run a restricted adaptive repair comparison on KU Leuven's public KAHO data set 1."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from examples.research_runtime_security import require_safe_research_runtime

require_safe_research_runtime()

from ortools.sat.python import cp_model


SOURCE_COMMIT = "269a7a302b1c5f59f4938d7e2a26d1421a159a39"
SOURCE_ARCHIVES = frozenset((
    "19e6599b4f49e53eb7107cbc4e9fa1d41a2a791da250f7537ad9f9b3a2598554",
    "381b721d3eeda3a282076275fcaea721c921d8a3affde627411fa45c73d1fc35",
))
WARD_ALIASES = {"Meal Preparation": "Meal", "Palliative Care": "Palliative"}
MINUTES_PER_DAY = 1440
PRICE_UNIT_CENTS = 50
OPAQUE_SKILL = "-1"


@dataclass(frozen=True, order=True)
class Assignment:
    employee: str
    day: date
    shift: str
    skill: str


@dataclass(frozen=True)
class Shift:
    start: int
    end: int
    paid_minutes: int

    def interval(self, day):
        origin = day.toordinal() * MINUTES_PER_DAY
        return origin + self.start, origin + self.end


@dataclass(frozen=True)
class Requirement:
    day: date
    skill: str
    shifts: frozenset[str]
    minimum: int

    def covers(self, assignment):
        return (assignment.day == self.day and assignment.skill == self.skill
                and assignment.shift in self.shifts)


@dataclass
class Case:
    ward: str
    scenario: str
    start: date
    end: date
    shifts: dict[str, Shift]
    qualified: dict[str, frozenset[str]]
    employed: dict[str, tuple[tuple[date, date], ...]]
    input_rows: tuple[Assignment, ...]
    locks: frozenset[tuple[str, date]]
    requirements: tuple[Requirement, ...]
    sample: frozenset[Assignment]
    reference: frozenset[Assignment]
    defined: dict[tuple[date, str], frozenset[str]]

    def wage(self, assignment, wage_mode):
        return self.shifts[assignment.shift].paid_minutes * wage_mode[assignment.employee]

    def has_employment(self, employee, day):
        return any(start <= day <= end for start, end in self.employed[employee])


def field(node, name):
    value = node.findtext(name)
    if value is None:
        raise ValueError(f"Missing KAHO field {name}")
    return value


def parse_day(node, name="Date"):
    return date.fromisoformat(field(node, name))


def minutes(stamp):
    clock = time.fromisoformat(stamp)
    if clock.second or clock.microsecond:
        raise ValueError("This adapter requires minute-aligned shift boundaries")
    return 60 * clock.hour + clock.minute


def parse_shifts(root):
    shifts = {}
    for node in root.findall("ScheduleDefinitions/ShiftTypes/ShiftType"):
        start = minutes(field(node, "StartTime"))
        end = minutes(field(node, "EndTime"))
        paid, remainder = divmod(int(field(node, "JobTime")), 60)
        if remainder or (paid and start == end):
            raise ValueError("Unsupported paid duration or shift boundary")
        shifts[field(node, "ID")] = Shift(start, end + MINUTES_PER_DAY * (end < start), paid)
    return shifts


def roster(root):
    return tuple(
        Assignment(field(employee, "EmployeeID"), parse_day(row),
                   field(row, "ShiftTypeID"), field(row, "SkillTypeID"))
        for employee in root.findall("Schedule/EmployeeSchedule")
        for row in employee.findall("Shifts/Shift")
    )


def read_cases(path):
    if sha256(path.read_bytes()).hexdigest() not in SOURCE_ARCHIVES:
        raise ValueError("KAHO archive does not match the audited download")
    with ZipFile(path) as archive:
        entries = archive.namelist()

        def sample(ward, scenario):
            alias = WARD_ALIASES.get(ward, ward)
            if ward == "Palliative Care" and scenario == "Absence":
                alias = "Palliatieve"
            matches = [name for name in entries if f"/Dataout-{alias}-{scenario}-" in name]
            if len(matches) != 1:
                raise ValueError(f"Expected one sample for {ward} {scenario}")
            return roster(ET.fromstring(archive.read(matches[0])))

        for name in sorted(entries):
            if "/data set 1/Input/" not in name or not name.endswith(".xml"):
                continue
            _, ward, scenario = Path(name).stem.split("-")
            root = ET.fromstring(archive.read(name))
            dates = root.find("SchedulePeriod")
            start, end = parse_day(dates, "StartDate"), parse_day(dates, "EndDate")
            if scenario != "Normal":
                normal = ET.fromstring(archive.read(name.replace(scenario, "Normal")))
                normal_dates = normal.find("SchedulePeriod")
                if (start, end) != (parse_day(normal_dates, "StartDate"), parse_day(normal_dates, "EndDate")):
                    raise ValueError(f"Normal and {scenario} dates differ in {ward}")
            shifts = parse_shifts(root)
            qualified = {}
            employed = {}
            for employee in root.findall("ScheduleDefinitions/Employees/Employee"):
                identity = field(employee, "ID")
                qualified[identity] = frozenset(skill.text for skill in employee.findall("SkillTypes/SkillTypeID"))
                employed[identity] = tuple((parse_day(job, "StartDate"), parse_day(job, "EndDate"))
                                           for job in employee.findall("EmploymentHistory/Employment"))
            locks = frozenset((field(lock, "EmployeeID"), parse_day(lock))
                              for lock in root.findall("ScheduleLocks/ScheduleLock")
                              if start <= parse_day(lock) <= end)
            requirements = tuple(
                Requirement(parse_day(row), field(row, "SkillTypeID"),
                            frozenset(item.text for item in row.findall("ShiftTypes/ShiftTypeID")),
                            int(field(row, "Min")))
                for row in root.findall("ScheduleRequirements/ScheduleRequirement")
            )
            defined = defaultdict(set)
            for row in requirements:
                for shift in row.shifts:
                    defined[row.day, shift].add(row.skill)

            def paid_scope(rows):
                return frozenset(row for row in rows if start <= row.day <= end and shifts[row.shift].paid_minutes)

            yield Case(ward, scenario, start, end, shifts, qualified, employed, roster(root), locks, requirements,
                       paid_scope(sample(ward, scenario)), paid_scope(sample(ward, "Normal")),
                       {key: frozenset(skills) for key, skills in defined.items()})


def overlaps(case, first, second):
    start, end = case.shifts[first.shift].interval(first.day)
    other_start, other_end = case.shifts[second.shift].interval(second.day)
    return start < other_end and other_start < end


def normalize_fixed(case, row):
    """The unknown-skill sentinel on an immutable noncoverage shift remains opaque."""
    if row.skill not in case.defined.get((row.day, row.shift), frozenset()):
        return Assignment(row.employee, row.day, row.shift, OPAQUE_SKILL)
    return row


@dataclass
class Restrictions:
    choices: dict[tuple[str, date], tuple[Assignment, ...]]
    required: frozenset[tuple[str, date]]
    history: dict[str, tuple[Assignment, ...]]
    reference: frozenset[Assignment]
    by_requirement: tuple[tuple[Assignment, ...], ...]


def restrictions(case):
    active = {}
    history = defaultdict(list)
    for row in case.input_rows:
        if not case.start <= row.day <= case.end:
            if case.shifts[row.shift].paid_minutes and (case.start - timedelta(days=1) <= row.day
                                                       <= case.end + timedelta(days=1)):
                history[row.employee].append(row)
            continue
        key = (row.employee, row.day)
        if key in active:
            raise ValueError("Input contains multiple shift starts on one employee-day")
        active[key] = row

    choices = {}
    required = set()
    for offset in range((case.end - case.start).days + 1):
        day = case.start + timedelta(days=offset)
        defined_shifts = {shift: skills for (when, shift), skills in case.defined.items() if when == day}
        for employee, skills in sorted(case.qualified.items()):
            key = employee, day
            row = active.get(key)
            if key in case.locks and (row is None or not case.shifts[row.shift].paid_minutes):
                choices[key] = ()
                continue
            allowed_skills = skills & defined_shifts.get(row.shift, frozenset()) if row else frozenset()
            immutable = row and (not allowed_skills if row.skill == OPAQUE_SKILL else row.skill not in allowed_skills)
            if row and (key in case.locks or immutable):
                if not case.shifts[row.shift].paid_minutes:
                    choices[key] = ()
                    continue
                required.add(key)
                fixed = normalize_fixed(case, row)
                if row.skill == OPAQUE_SKILL and allowed_skills:
                    available = [Assignment(employee, day, row.shift, skill)
                                 for skill in sorted(allowed_skills)]
                else:
                    available = [fixed]
            elif case.has_employment(employee, day):
                available = [Assignment(employee, day, shift, skill)
                             for shift, defined_skills in sorted(defined_shifts.items())
                             if case.shifts[shift].paid_minutes for skill in sorted(skills & defined_skills)]
            else:
                available = []
            choices[key] = tuple(item for item in available
                                 if not any(overlaps(case, item, h) for h in history[employee]))

    by_slot = defaultdict(list)
    for options in choices.values():
        for item in options:
            by_slot[item.day, item.skill, item.shift].append(item)
    by_requirement = tuple(tuple(item for shift in sorted(row.shifts)
                                 for item in by_slot[row.day, row.skill, shift]) for row in case.requirements)
    return Restrictions(choices, frozenset(required), {key: tuple(rows) for key, rows in history.items()},
                        frozenset(normalize_fixed(case, item) for item in case.reference), by_requirement)


def inspect(case, limits, roster_rows, rates, budget=None):
    """Recount the materialized roster independently of solver variables and objective values."""
    days = defaultdict(list)
    people = defaultdict(list)
    failures = Counter()
    qualifications = case.qualified
    for row in roster_rows:
        days[row.employee, row.day].append(row)
        people[row.employee].append(row)
        if row not in limits.choices.get((row.employee, row.day), ()):
            failures["assignment_not_allowed"] += 1
        if row.skill != OPAQUE_SKILL and row.skill not in qualifications[row.employee]:
            failures["skill"] += 1
    failures["day_cardinality"] = sum(max(0, len(rows) - 1) for rows in days.values())
    failures["fixed_shift_missing"] = sum(not days[key] for key in limits.required)
    # Sort by absolute wall time including the previous/next boundary shifts.
    for employee, rows in people.items():
        intervals = sorted((*case.shifts[row.shift].interval(row.day), row in roster_rows)
                           for row in [*rows, *limits.history.get(employee, ())])
        failures["overlap"] += sum(
            late[0] < early[1] and (early[2] or late[2])
            for early, late in zip(intervals, intervals[1:])
        )
    coverage = Counter((row.day, row.skill, row.shift) for row in roster_rows)
    shortages = [max(0, requirement.minimum - sum(coverage[requirement.day, requirement.skill, shift]
                                                  for shift in requirement.shifts))
                 for requirement in case.requirements]
    wage_units = sum(case.wage(row, rates) for row in roster_rows)
    failures["budget"] = int(budget is not None and wage_units > budget)
    added = roster_rows - limits.reference
    removed = limits.reference - roster_rows
    employees = {row.employee for row in added | removed}
    return {"shortage_units": sum(shortages), "deficient_coverage_rows": sum(value > 0 for value in shortages),
            "constraint_violations": {key: value for key, value in sorted(failures.items()) if value},
            "wage_units": wage_units, "modeled_wages_usd": round(wage_units * PRICE_UNIT_CENTS / 6000, 2),
            "additions": len(added), "removals": len(removed), "edits": len(added) + len(removed),
            "affected": len(employees), "paid_minutes": sum(case.shifts[row.shift].paid_minutes for row in roster_rows)}


def greedy(case, limits, rates):
    picked = {}
    tallies = Counter()
    requirement_ids = defaultdict(list)
    for index, options in enumerate(limits.by_requirement):
        for option in options:
            requirement_ids[option].append(index)

    def compatible(row):
        return ((row.employee, row.day) not in picked
                and all(not overlaps(case, row, picked[row.employee, day])
                        for day in (row.day - timedelta(days=1), row.day + timedelta(days=1))
                        if (row.employee, day) in picked))

    def add(row):
        picked[row.employee, row.day] = row
        tallies.update(requirement_ids[row])

    def priority(row):
        return row not in limits.reference, case.wage(row, rates), row

    for key in sorted(limits.required):
        candidates = [row for row in limits.choices[key] if compatible(row)]
        if candidates:
            add(min(candidates, key=priority))
    ordered = sorted(enumerate(limits.by_requirement), key=lambda pair: (len(pair[1]), pair[0]))
    for index, options in ordered:
        for row in sorted(options, key=priority):
            if tallies[index] >= case.requirements[index].minimum:
                break
            if compatible(row):
                add(row)
    for row in sorted(limits.reference):
        if row in limits.choices.get((row.employee, row.day), ()) and compatible(row):
            add(row)
    return frozenset(picked.values())


class Model:
    def __init__(self, case, limits):
        model = self.model = cp_model.CpModel()
        decisions = self.decisions = {}
        shift_groups = defaultdict(list)
        changed = defaultdict(list)
        for key, options in limits.choices.items():
            daily = []
            for item in options:
                var = decisions[item] = model.new_bool_var(f"a{len(decisions)}")
                daily.append(var)
                shift_groups[item.employee, item.day, item.shift].append(var)
                changed[item.employee].append(~var if item in limits.reference else var)
            if key in limits.required:
                model.add_exactly_one(daily)
            elif daily:
                model.add_at_most_one(daily)
        for row in limits.reference - decisions.keys():
            changed[row.employee].append(1)
        affected = []
        for employee, terms in changed.items():
            variable = model.new_bool_var(f"changed_{employee}")
            model.add_max_equality(variable, terms)
            affected.append(variable)
        for (employee, day, shift), variables in shift_groups.items():
            if case.shifts[shift].end <= MINUTES_PER_DAY:
                continue
            tomorrow = day + timedelta(days=1)
            for neighbor in {row.shift for row in limits.choices.get((employee, tomorrow), ())}:
                if case.shifts[shift].end > case.shifts[neighbor].start + MINUTES_PER_DAY:
                    model.add_at_most_one(variables + shift_groups[employee, tomorrow, neighbor])
        shortages = []
        for row, options in zip(case.requirements, limits.by_requirement):
            if row.minimum:
                value = model.new_int_var(0, row.minimum, f"shortage_{len(shortages)}")
                model.add(value + sum(decisions[item] for item in options) >= row.minimum)
                shortages.append(value)
        self.shortage = sum(shortages)
        self.edits = len(limits.reference) + sum(-var if item in limits.reference else var
                                                for item, var in decisions.items())
        self.affected = sum(affected)

    def optimize(self, case, limits, rates, order, hint, seconds, budget=None, shortage=None):
        model = self.model.clone()
        wage_terms = {item: case.wage(item, rates) for item in self.decisions}
        wages = sum(wage_terms[item] * var for item, var in self.decisions.items())
        if budget is not None:
            model.add(wages <= budget)
        if shortage is not None:
            model.add(self.shortage == shortage)
        objectives = {"wages": wages, "edits": self.edits, "affected": self.affected, "shortage": self.shortage}
        values = {}
        states = {}
        bounds = {}
        start = perf_counter()
        rows = None
        for name in order:
            model.clear_hints()
            if hint is not None:
                for row, variable in self.decisions.items():
                    model.add_hint(variable, int(row in hint))
            model.minimize(objectives[name])
            solver = cp_model.CpSolver()
            solver.parameters.num_search_workers = 1
            solver.parameters.linearization_level = 2
            solver.parameters.random_seed = 0
            solver.parameters.max_time_in_seconds = seconds
            state = solver.solve(model)
            states[name] = solver.status_name(state)
            if state not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
                break
            bounds[name] = solver.best_objective_bound
            rows = frozenset(row for row, variable in self.decisions.items() if solver.value(variable))
            proof = inspect(case, limits, rows, rates, budget)
            if proof["constraint_violations"] or (shortage is not None and proof["shortage_units"] != shortage):
                raise AssertionError(f"Independent roster check failed for {case.ward} {case.scenario}")
            values[name] = int(solver.value(objectives[name]))
            receipt_key = {"wages": "wage_units", "shortage": "shortage_units"}.get(name, name)
            if values[name] != proof[receipt_key]:
                raise AssertionError(f"Independent objective check failed for {case.ward} {case.scenario} {name}")
            if state == cp_model.FEASIBLE:
                break
            model.add(objectives[name] == values[name])
            hint = rows
        receipt = {"stages": states, "objective_bounds": bounds, "wall_seconds": round(perf_counter() - start, 3)}
        if rows is not None:
            receipt.update(inspect(case, limits, rows, rates, budget))
        return receipt, rows


def comparison(case, seconds):
    limits = restrictions(case)
    rates = {employee: (44, 49, 54, 59, 64)[index % 5]
             for index, employee in enumerate(sorted(case.qualified))}
    flat = dict.fromkeys(rates, 54)
    model = Model(case, limits)
    result = {"ward": case.ward, "scenario": case.scenario,
              "days": (case.end - case.start).days + 1, "employees": len(case.qualified),
              "coverage_rows": len(case.requirements), "required_units": sum(row.minimum for row in case.requirements),
              "locked_days": len(case.locks), "fixed_paid_shifts": len(limits.required),
              "locked_paid_unknown_skill": sum((row.employee, row.day) in case.locks
                                               and row.skill == OPAQUE_SKILL and case.shifts[row.shift].paid_minutes > 0
                                               for row in case.input_rows)}
    result["normal_reference"] = inspect(case, limits, limits.reference, rates)
    sample = frozenset(normalize_fixed(case, row) for row in case.sample)
    result["scenario_sample"] = inspect(case, limits, sample, rates)
    start = perf_counter()
    heuristic = greedy(case, limits, rates)
    result["greedy"] = inspect(case, limits, heuristic, rates)
    result["greedy"]["wall_seconds"] = round(perf_counter() - start, 3)
    result["row_shortage_lower_bound"] = sum(max(0, row.minimum - len({item.employee for item in choices}))
                                             for row, choices in zip(case.requirements, limits.by_requirement))
    coverage, coverage_plan = model.optimize(case, limits, rates, ("shortage",), heuristic, seconds)
    result["coverage_floor"] = coverage
    # Trade-offs use minimum proven aggregate shortfall, including zero wherever feasible.
    if coverage["stages"]["shortage"] != "OPTIMAL":
        return result
    shortage = coverage["shortage_units"]
    options = {"seconds": seconds, "shortage": shortage}
    result["wage_first"], wage_plan = model.optimize(case, limits, rates, ("wages", "edits"), coverage_plan, **options)
    if wage_plan is None:
        return result
    result["minimum_edits"], edit_plan = model.optimize(case, limits, rates, ("edits", "wages"), wage_plan, **options)
    result["minimum_affected"], _ = model.optimize(case, limits, rates, ("affected", "edits", "wages"),
                                                  edit_plan or wage_plan, **options)
    result["flat_wage_first"], _ = model.optimize(case, limits, flat, ("wages", "edits"), wage_plan, **options)
    if result["wage_first"]["stages"]["wages"] == "OPTIMAL":
        minimum = result["wage_first"]["wage_units"]
        result["frontier"] = []
        for percent in (0, 2, 5):
            cap = minimum * (100 + percent) // 100
            for objective in ("edits", "affected"):
                order = (objective, "wages") if objective == "edits" else (objective, "edits", "wages")
                point, _ = model.optimize(case, limits, rates, order, wage_plan, budget=cap, **options)
                result["frontier"].append({"cap_above_floor_percent": percent, "priority": objective,
                                           "budget_units": cap, **point})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=float, default=2, help="Per exact objective stage, one local solver worker")
    parser.add_argument("--ward", choices=("Emergency", "Geriatrics", "Meal Preparation", "Psychiatry", "Reception",
                                           "Palliative Care"))
    args = parser.parse_args()
    results = []
    for case in read_cases(args.archive):
        if args.ward and case.ward != args.ward:
            continue
        result = comparison(case, args.seconds)
        results.append(result)
        print(case.ward, case.scenario, result["coverage_floor"]["stages"],
              result.get("wage_first", {}).get("stages", {}), flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"source_commit": SOURCE_COMMIT,
                                       "archive_sha256": sha256(args.archive.read_bytes()).hexdigest(),
                                       "seconds_per_stage": args.seconds, "results": results}, indent=2) + "\n")


if __name__ == "__main__":
    main()

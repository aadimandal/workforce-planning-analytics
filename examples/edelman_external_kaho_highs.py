"""Cross-check restricted KAHO repair objectives with a sparse SciPy/HiGHS model."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import timedelta
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from time import perf_counter

import numpy as np
import scipy
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_array, csr_array

from examples.edelman_studio_external_kaho import (
    SOURCE_COMMIT, greedy, normalize_fixed, read_cases, restrictions,
)


WAGE_CENTS_PER_RATE_UNIT = 50
RATES = (44, 49, 54, 59, 64)
STATUS = {0: "optimal", 1: "limit", 2: "infeasible", 3: "unbounded", 4: "error"}
SCORE_KEY = {"wages": "wage_units", "edits": "edits", "affected": "affected", "shortage": "shortage_units"}


def coverage_deficits(case, picked):
    counts = Counter((row.day, row.skill, row.shift) for row in picked)
    return tuple(max(0, demand.minimum - sum(counts[demand.day, demand.skill, shift] for shift in demand.shifts))
                 for demand in case.requirements)


def score(case, domain, picked, rates):
    """Reconstruct slate, compatibility, coverage and cost without the archival verifier."""
    active = defaultdict(list)
    keys = Counter((row.employee, row.day) for row in picked)
    issues = Counter()
    issues["out_of_domain"] = sum(row not in domain.choices.get((row.employee, row.day), ()) for row in picked)
    issues["multiple_starts"] = sum(count > 1 for count in keys.values())
    issues["missing_fixed"] = sum(keys[key] != 1 for key in domain.required)
    for row in picked:
        issues["unqualified"] += int(row.skill != "-1" and row.skill not in case.qualified[row.employee])
        start, end = case.shifts[row.shift].interval(row.day)
        active[row.employee].append((start, end, True))
    for employee, intervals in active.items():
        for row in domain.history.get(employee, ()):
            intervals.append((*case.shifts[row.shift].interval(row.day), False))
        latest_end = -1
        latest_assigned_end = -1
        for start, end, assigned in sorted(intervals):
            if assigned:
                issues["overlap"] += int(start < latest_end)
                latest_assigned_end = max(latest_assigned_end, end)
            else:
                issues["overlap"] += int(start < latest_assigned_end)
            latest_end = max(latest_end, end)
    additions, removals = picked - domain.reference, domain.reference - picked
    deficits = coverage_deficits(case, picked)
    wages = sum(case.shifts[row.shift].paid_minutes * rates[row.employee] for row in picked)
    return {"wage_units": wages, "modeled_wages_usd": round(wages * WAGE_CENTS_PER_RATE_UNIT / 6000, 2),
            "shortage_units": sum(deficits), "deficient_rows": sum(bool(value) for value in deficits),
            "additions": len(additions), "removals": len(removals), "edits": len(additions) + len(removals),
            "affected": len({row.employee for row in additions | removals}),
            "issues": {name: count for name, count in sorted(issues.items()) if count}}


class SparseRows:
    def __init__(self):
        self.row = []
        self.column = []
        self.coefficients = []
        self.lower = []
        self.upper = []

    def add(self, terms, *, lower=-np.inf, upper=np.inf):
        position = len(self.lower)
        for column, coefficient in terms:
            self.row.append(position)
            self.column.append(column)
            self.coefficients.append(coefficient)
        self.lower.append(lower)
        self.upper.append(upper)

    def constraint(self, columns):
        matrix = coo_array((np.array(self.coefficients, dtype=float),
                            (np.array(self.row, dtype=np.int32), np.array(self.column, dtype=np.int32))),
                           shape=(len(self.lower), columns)).tocsc()
        return LinearConstraint(matrix, self.lower, self.upper)


class Formulation:
    def __init__(self, case, domain):
        self.case = case
        self.domain = domain
        self.roster = tuple(row for options in domain.choices.values() for row in options)
        self.index = {row: index for index, row in enumerate(self.roster)}
        self.demand = tuple(i for i, row in enumerate(case.requirements) if row.minimum)
        self.employee = tuple(sorted(case.qualified))
        self.target_start = len(self.roster)
        self.people_start = self.target_start + len(self.demand)
        self.coverage = self.coverage_columns()
        self.daily = self.day_constraints()

    def coverage_columns(self):
        buckets = defaultdict(list)
        for index, row in enumerate(self.roster):
            buckets[row.day, row.skill, row.shift].append(index)
        return {i: [index for shift in sorted(self.case.requirements[i].shifts)
                    for index in buckets[self.case.requirements[i].day, self.case.requirements[i].skill, shift]]
                for i in self.demand}

    def day_constraints(self):
        constraints = SparseRows()
        for key, options in self.domain.choices.items():
            if options or key in self.domain.required:
                constraints.add(((self.index[row], 1) for row in options),
                                lower=int(key in self.domain.required), upper=1)
        # Group each physical shift first. Comparing the absolute intervals on consecutive
        # days checks overnight overlap independently of the CP-SAT inequalities.
        groups = defaultdict(lambda: defaultdict(list))
        for index, row in enumerate(self.roster):
            groups[row.employee, row.day][row.shift].append(index)
        for (employee, day), shifts in groups.items():
            following = groups.get((employee, day + timedelta(days=1)), {})
            for shift, columns in shifts.items():
                _, finish = self.case.shifts[shift].interval(day)
                for other, other_columns in following.items():
                    next_start, _ = self.case.shifts[other].interval(day + timedelta(days=1))
                    if next_start < finish:
                        constraints.add(((column, 1) for column in (*columns, *other_columns)), upper=1)
        return constraints

    def setup(self, order, rates, shortage_limit, budget, profile, maximum_edits):
        use_people = "affected" in order
        people_start = self.target_start if profile is not None else self.people_start
        ncols = people_start + (len(self.employee) if use_people else 0)
        lower = np.zeros(ncols)
        upper = np.ones(ncols)
        binary = np.ones(ncols, dtype=np.uint8)
        extra = SparseRows()
        wages = np.zeros(ncols)
        edits = np.zeros(ncols)
        for index, row in enumerate(self.roster):
            wages[index] = self.case.shifts[row.shift].paid_minutes * rates[row.employee]
            edits[index] = -1 if row in self.domain.reference else 1
        objectives = {"wages": (wages, 0), "edits": (edits, len(self.domain.reference))}

        if profile is None:
            # The fulfilled coverage variable is continuous. With integer selected
            # assignments its maximum value is the integer min(demand, served).
            served = np.zeros(ncols)
            binary[self.target_start:people_start] = 0
            for offset, index in enumerate(self.demand):
                target = self.target_start + offset
                upper[target] = self.case.requirements[index].minimum
                served[target] = -1
                extra.add([(column, -1) for column in self.coverage[index]] + [(target, 1)], upper=0)
            total = int(upper[self.target_start:people_start].sum())
            objectives["shortage"] = (served, total)
            if shortage_limit is not None:
                extra.add(((column, -1) for column in range(self.target_start, people_start)),
                          upper=shortage_limit - total)
        else:
            for index in self.demand:
                extra.add(((column, 1) for column in self.coverage[index]),
                          lower=self.case.requirements[index].minimum - profile[index])

        if use_people:
            affected = np.zeros(ncols)
            affected[people_start:] = 1
            objectives["affected"] = (affected, 0)
            person = {employee: people_start + i for i, employee in enumerate(self.employee)}
            by_day = {(row.employee, row.day): row for row in self.domain.reference}
            for key, options in self.domain.choices.items():
                flag = person[key[0]]
                row = by_day.get(key)
                if row is None:
                    if options:
                        extra.add([(self.index[item], 1) for item in options] + [(flag, -1)], upper=0)
                elif (column := self.index.get(row)) is None:
                    lower[flag] = 1
                else:
                    extra.add(((column, 1), (flag, 1)), lower=1)
        if budget is not None:
            extra.add(((index, value) for index, value in enumerate(wages) if value), upper=budget)
        if maximum_edits is not None:
            extra.add(((index, value) for index, value in enumerate(edits) if value),
                      upper=maximum_edits - len(self.domain.reference))
        return objectives, Bounds(lower, upper), binary, [self.daily.constraint(ncols), extra.constraint(ncols)]

    def solve(self, order, rates, seconds, *, shortage_limit=None, budget=None, profile=None, maximum_edits=None):
        objectives, bounds, binary, constraints = self.setup(order, rates, shortage_limit, budget, profile, maximum_edits)
        stages = {}
        picked = None
        receipt = {"stages": stages}
        started = perf_counter()
        for objective in order:
            c, offset = objectives[objective]
            before = perf_counter()
            solved = milp(c, integrality=binary, bounds=bounds, constraints=constraints,
                          options={"time_limit": seconds, "mip_rel_gap": 0.0})
            status = STATUS.get(solved.status, "error")
            stage = stages[objective] = {"status": status, "wall_seconds": round(perf_counter() - before, 4),
                                         "nodes": getattr(solved, "mip_node_count", None)}
            bound = getattr(solved, "mip_dual_bound", None)
            if bound is not None and np.isfinite(bound):
                stage["dual_bound"] = round(float(bound + offset), 7)
                # All reported public objectives are integral even when covered units
                # use continuous auxiliaries. Round the bound in the safe direction.
                stage["lower_bound"] = ceil(bound + offset - 1e-5)
            if solved.x is None:
                break
            current = frozenset(row for i, row in enumerate(self.roster) if solved.x[i] > 0.5)
            scored = score(self.case, self.domain, current, rates)
            observed = scored[SCORE_KEY[objective]]
            if (scored["issues"] or (budget is not None and scored["wage_units"] > budget)
                    or (maximum_edits is not None and scored["edits"] > maximum_edits)
                    or (shortage_limit is not None and scored["shortage_units"] != shortage_limit)
                    or (profile is not None and coverage_deficits(self.case, current) != profile)
                    or abs(solved.fun + offset - observed) > 1e-4):
                raise AssertionError(f"HiGHS plan does not reconcile: {self.case.ward} {self.case.scenario} {objective}")
            if any(scored[SCORE_KEY[previous]] != stage["incumbent"]
                   for previous, stage in stages.items() if previous != objective):
                raise AssertionError(f"HiGHS plan lost a previously proved objective: {objective}")
            stage["incumbent"] = observed
            if status == "optimal":
                stage["lower_bound"] = observed
            receipt.update(scored)
            picked = current
            if status != "optimal":
                break
            constraints.append(LinearConstraint(csr_array(c.reshape(1, -1)), observed - offset, observed - offset))
        receipt["wall_seconds"] = round(perf_counter() - started, 4)
        return receipt, picked


def completed(receipt, order):
    return all(receipt.get("stages", {}).get(objective, {}).get("status") == "optimal" for objective in order)


def evaluate(case, seconds, full):
    domain = restrictions(case)
    model = Formulation(case, domain)
    rates = {person: RATES[i % len(RATES)] for i, person in enumerate(model.employee)}
    result = {"ward": case.ward, "scenario": case.scenario, "assignment_columns": len(model.roster),
              "required_units": sum(row.minimum for row in case.requirements), "coverage_rows": len(case.requirements),
              "locked_days": len(case.locks), "fixed_paid_starts": len(domain.required)}
    result["normal_reference"] = score(case, domain, domain.reference, rates)
    result["scenario_sample"] = score(case, domain, frozenset(normalize_fixed(case, row) for row in case.sample), rates)
    start = perf_counter()
    result["greedy"] = score(case, domain, greedy(case, domain, rates), rates)
    result["greedy"]["wall_seconds"] = round(perf_counter() - start, 4)
    coverage, _ = model.solve(("shortage",), rates, seconds)
    result["coverage_floor"] = coverage
    if not full or not completed(coverage, ("shortage",)):
        return result

    floor = coverage["shortage_units"]
    options = {"shortage_limit": floor}
    wage, stable_roster = model.solve(("wages", "edits"), rates, seconds, **options)
    result["wage_first"] = wage
    result["minimum_edits"], _ = model.solve(("edits", "wages"), rates, seconds, **options)
    result["minimum_affected"], _ = model.solve(("affected", "edits", "wages"), rates, seconds, **options)
    result["flat_wage_first"], _ = model.solve(("wages", "edits"), dict.fromkeys(rates, 54), seconds, **options)
    if not completed(wage, ("wages",)):
        return result

    frontier = result["frontier"] = []
    for percent in (0, 2, 5):
        cap = wage["wage_units"] * (100 + percent) // 100
        for priority, order in (("edits", ("edits", "wages")), ("affected", ("affected", "edits", "wages"))):
            point, _ = model.solve(order, rates, seconds, budget=cap, **options)
            frontier.append({"cap_above_floor_percent": percent, "priority": priority, "budget_units": cap, **point})

    if completed(wage, ("wages", "edits")):
        profile = coverage_deficits(case, stable_roster)
        target = wage["edits"] - 10
        if target >= 0:
            quote, _ = model.solve(("wages", "edits"), rates, seconds, profile=profile, maximum_edits=target)
            result["fixed_profile_ten_edit_quote"] = {"maximum_edits": target, **quote}
        profile_receipts = result["fixed_shortage_profile"] = []
        for percent in (2, 5):
            cap = wage["wage_units"] * (100 + percent) // 100
            point, _ = model.solve(("edits", "wages"), rates, seconds, budget=cap, profile=profile)
            profile_receipts.append({"cap_above_floor_percent": percent, "budget_units": cap,
                                     "profile_sha256": sha256(json.dumps(profile).encode()).hexdigest(), **point})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=float, default=5, help="HiGHS timeout for each individual objective")
    parser.add_argument("--coverage-only", action="store_true", help="Skip all wage and stability alternatives")
    parser.add_argument("--ward", help="Only run this ward")
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    results = []
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for case in read_cases(args.archive):
        if args.ward and case.ward != args.ward:
            continue
        result = evaluate(case, args.seconds, not args.coverage_only)
        results.append(result)
        print(case.ward, case.scenario, result["coverage_floor"].get("shortage_units"),
              result["coverage_floor"]["stages"]["shortage"]["status"], flush=True)
        args.output.write_text(json.dumps({"source_commit": SOURCE_COMMIT,
                                           "archive_sha256": sha256(args.archive.read_bytes()).hexdigest(),
                                           "scipy_version": scipy.__version__, "seconds_per_stage": args.seconds,
                                           "results": results}, indent=2) + "\n")
    if not results:
        parser.error("no wards matched")


if __name__ == "__main__":
    main()

"""Necessary staffing-capacity bounds from the exact named-model candidates."""
from collections import defaultdict
from math import isfinite

from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_bipartite_matching


def outside_time_conflicts(ledger, period):
    return [
        {"worker_id": worker, "period_type": period, "date": day.isoformat(),
         "outside_paid_minutes": used, "limit_paid_minutes": limit, "excess_minutes": used - limit}
        for (worker, day), (used, limit) in sorted(ledger.items()) if used > limit
    ]


def individually_possible(choices, ledger, daily, rest_clock):
    from .named import split_by_day

    protected = defaultdict(list)
    booked_weeks, booked_days = defaultdict(int), defaultdict(int)
    for shift in choices:
        if shift.protected:
            protected[shift.worker_id].append(rest_clock.get(shift, (shift.paid_start, shift.paid_end)))
            for day, time in split_by_day(shift.paid_start, shift.paid_end):
                booked_days[shift.worker_id, day] += time
            for week, time in shift.weeks:
                booked_weeks[shift.worker_id, week] += time

    def fits(key, time, hours, booked):
        if key not in hours:
            return True
        prior, limit = hours[key]
        return prior + booked[key] + time <= limit

    possible = set()
    for index, shift in enumerate(choices):
        worker = shift.worker_id
        start, end = rest_clock.get(shift, (shift.paid_start, shift.paid_end))
        if shift.protected or (
            all(fits((worker, week), time, ledger, booked_weeks) for week, time in shift.weeks)
            and all(fits((worker, day), time, daily, booked_days)
                    for day, time in split_by_day(shift.paid_start, shift.paid_end))
            and all(end <= first or start >= last for first, last in protected[worker])
        ):
            possible.add(index)
    return possible


def capacity_evidence(choices, requirements, fixed, ordinary, fixed_rows, roster, ledger, daily, rest_clock):
    """Return sound local upper bounds. A lack of certificates leaves the joint cause unresolved."""
    qualified = defaultdict(set)
    for employee in roster.workers:
        for item in employee.eligibility:
            if roster.required_skills_by_role.get(item.role_id, frozenset()) <= employee.skills:
                qualified[item.location_id, item.role_id].add(employee.worker_id)

    admissible = individually_possible(choices, ledger, daily, rest_clock)
    findings = []
    simultaneous = defaultdict(list)

    def assess(location, stamp, roles, need, cap, indices, kind):
        if not need:
            return
        permitted = set().union(*(qualified[location, role] for role in roles))
        with_placement = {choices[index].worker_id for index in indices}
        coworkers = {choices[index].worker_id for index in indices if index in admissible}
        available = int(min(len(coworkers), cap))
        if kind == "role":
            simultaneous[stamp].append((location, roles[0], int(need), coworkers))
        if available >= need:
            return

        groups = []
        if cap < need:
            groups.append("active_role_cap")
        if len(permitted) < need:
            groups.append("eligibility_or_qualifications")
        elif len(with_placement) < need:
            groups.append("availability_shift_limits_or_reviewed_rest")
        elif len(coworkers) < need:
            groups.append("remaining_paid_time_or_protected_commitments")
        findings.append({
            "kind": kind, "location_id": location, "bucket_start": stamp.isoformat(), "role_ids": list(roles),
            "required": int(need), "capacity_upper_bound": available, "shortfall_lower_bound": int(need - available),
            "qualified_workers": len(permitted), "workers_with_candidate_shift": len(with_placement),
            "individually_admissible_workers": len(coworkers),
            "active_role_cap": int(cap) if isfinite(cap) else None, "constraint_groups": groups,
        })

    caps = {}
    for row, columns in zip(requirements.itertuples(index=False), ordinary):
        caps[row.location_id, row.role_id, row.bucket_start] = row.maximum_headcount
        assess(row.location_id, row.bucket_start, (row.role_id,), row.required_headcount,
               row.maximum_headcount, columns, "role")
    for row, columns in zip(fixed.itertuples(index=False), fixed_rows):
        cap = sum(caps[row.location_id, role, row.bucket_start] for role in row.eligible_roles)
        assess(row.location_id, row.bucket_start, row.eligible_roles, row.minimum_headcount,
               cap, columns, "fixed_coverage")

    for stamp, cells in simultaneous.items():
        if len(cells) < 2:
            continue
        workers = set().union(*(workers for _, _, _, workers in cells))
        required = sum(need for _, _, need, _ in cells)
        upper_bound = len(workers)
        if upper_bound >= required:
            # Once the simple bound passes, the full expansion has at most 80
            # slots because the roster has at most 80 workers.
            identifiers = sorted(workers)
            slots = [[wid in eligible for wid in identifiers]
                     for _, _, need, eligible in cells for _ in range(need)]
            matches = maximum_bipartite_matching(csr_matrix(slots), perm_type="column")
            upper_bound = int((matches >= 0).sum())
        if upper_bound < required:
            findings.append({
                "kind": "simultaneous_roles", "bucket_start": stamp.isoformat(),
                "site_roles": [{"location_id": site, "role_id": role} for site, role, _, _ in cells],
                "required": required, "capacity_upper_bound": upper_bound,
                "shortfall_lower_bound": required - upper_bound, "constraint_groups": ["shared_employee_capacity"],
            })
    limit = 20
    ranked = sorted(findings, key=lambda row: (-row["shortfall_lower_bound"], row["bucket_start"], row["kind"]))
    return {"method": "necessary_capacity_upper_bounds", "finding_count": len(ranked), "findings": ranked[:limit]}

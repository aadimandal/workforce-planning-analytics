"""Deterministic handoff to reviewed proposals and grounded saved-plan summaries."""
import re
from datetime import date, timedelta
from decimal import Decimal

from backend.planning_runs import METRIC_UNITS
from .answers import Reply, number
from .parser import parse


REPLAN = re.compile(r"\b(?:replan|recalculate|revise|update)\b.{0,65}\b(?:plan|staff(?:ing)?|schedule|week|days?)\b"
                    r"|\b(?:keep|preserve|protect|lock)\b.{0,40}\b(?:approved|committed)\b")
BUDGET = re.compile(r"\b(?:within|under|hard|cap|maximum)\b.{0,26}\bbudget\b|\bbudget\s*(?:of|is|:|-)\s*\$"
                    r"|\bbudget-constrained\b|\b(?:cannot|can't|must not)\s+(?:spend|pay)\b|\b(?:no more than|at most)\s*\$")
UNSUPPORTED = re.compile(r"\bemployees?['’]? availability\b|\bnamed employees?\b|\bovertime\b|\bbreak requirements\b"
                         r"|\b(?:wait(?:ing)?|service)[ -]?(?:time|level)?[ -]?(?:target|guarantee)\b"
                         r"|\b(?:wait|waiting)\b.{0,40}\b(?:under|below|within|at most)\b")
MONEY = re.compile(r"\$\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)(?![a-z\d]|[.,]\d)")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def proposal_handoff(message, parent_run_id=None):
    text = message.casefold()
    rolling, budget = REPLAN.search(text), BUDGET.search(text)
    if not (rolling or budget) or UNSUPPORTED.search(text):
        return None
    if budget:
        amounts = MONEY.findall(text)
        if text.count("$") != len(amounts):
            return Reply("Enter one complete dollar amount with up to two decimal places, such as $425.00."), None
        if len(amounts) > 1:
            return Reply("Which single dollar amount is the hard budget for this proposal?"), None
    else:
        amounts = []
    action = {"kind": "adaptive_review", "mode": "rolling" if rolling else "budget", "parent_run_id": parent_run_id if rolling else None}
    if amounts:
        cents = int(Decimal(amounts[0].replace(",", "")) * 100)
        if cents > 100_000_000_000:
            return Reply("Enter a budget no greater than one billion dollars for the selected planning scope."), None
        action["budget_cents"] = cents
    if rolling:
        return Reply("Review the approved parent, refreshed observations, protected dates and coverage policy. "
                     "The calculation creates a proposal for your review."), action
    return Reply("Review the exact paid-wage cap and dates. Choose required coverage or explicitly authorize shortages, "
                 "then calculate a budget-constrained proposal."), action


def describe(result):
    scope = result["scope"]
    policy = result["run"]["adaptive"]
    roles = result["run"]["configuration"]["roles"]
    return {"label": "the selected adaptive plan", "history_end": policy["observation_cutoff_date"],
            "plan_start": scope["start"], "plan_start_label": scope["start"], "locations": policy["locations"],
            "roles": [role["role_id"] for role in roles]}


def answer_adaptive(result, message):
    scope = result["scope"]
    policy = result["run"]["adaptive"]
    text = message.casefold()
    if UNSUPPORTED.search(text):
        return Reply("This saved proposal concerns anonymous role capacity and direct wages. Its recorded assumptions govern any supported comparison."), None
    percentages = re.findall(r"([+-]?\d+(?:\.\d+)?)\s*(?:%|percent\b)", text)
    if percentages and re.search(r"\b(?:demand|bookings?|arrivals|orders|transactions)\b", text):
        explicit = re.findall(r"\b\d{4}-\d\d-\d\d\b", text)
        weekdays = [i for i, name in enumerate(WEEKDAYS) if re.search(r"\b" + name + r"\b", text)]
        start, end = date.fromisoformat(scope["start"]), date.fromisoformat(scope["end"])
        dates = explicit or [(start + timedelta(days=i)).isoformat() for i in range((end-start).days+1)
                             if (start + timedelta(days=i)).weekday() in weekdays]
        if len(dates) != 1 or len(percentages) != 1:
            return Reply("Which single date and percent should the demand adjustment use?"), None
        change = float(percentages[0])
        if re.search(r"\b(?:decreas\w*|fell|lower|reduc\w*)\b", text):
            change = -abs(change)
        if not -100 <= change <= 1000:
            return Reply("Use a demand adjustment between −100% and +1,000%."), None
        return Reply("Review the dated demand adjustment against the approved parent before calculating."), {
            "kind": "adaptive_review", "mode": "rolling", "parent_run_id": result["run_id"],
            "demand_adjustment": {"day": dates[0], "percent": change},
        }
    if re.search(r"\b(?:tomorrow|yesterday|saturday|sunday|monday|tuesday|wednesday|thursday|friday)\b|\d{4}-\d\d-\d\d", text):
        return Reply("This saved proposal has a fixed date and location scope. Open its planning result to inspect individual dates."), None
    if REPLAN.search(text) or re.search(r"\b(?:cannot|can't|must not|at most)\b", text):
        if handoff := proposal_handoff(message, result["run_id"]):
            prompt, action = handoff
            if action:
                return Reply("Review the current approved parent, its commitments and the requested wage cap before calculating."), {
                    **action, "mode": "rolling", "parent_run_id": result["run_id"],
                }
            return prompt, action
    query = parse(message, policy["locations"], describe(result)["roles"])
    if query.problem or (query.location is not None and query.location != scope.get("location")) or query.role is not None:
        return Reply("The saved proposal covers its recorded location and role scope. Open the result to filter its staffing table."), None
    if not re.search(r"\b(?:compare|changed|cost|payroll|staff\w*|schedule|wages?|commitments?|shortages?|coverage|"
                     r"hours?|download|excel|results?|plan|budget|summary|append\w*|proposal)\b", text):
        return Reply("Ask about the saved proposal's wages, paid hours, commitments, coverage, or workbook."), None
    if re.search(r"\b(?:original|first)\b", text) and result.get("original_comparison") is None:
        return Reply("Open the saved plan to review its immediate-parent comparison and original lineage reference."), None
    summary = result["summary"]
    keys = ("estimated_labor_cost", "paid_hours", "uncovered_worker_slots")
    facts = [{"run_id": result["run_id"], "scope": scope, "metric": key, "unit": METRIC_UNITS[key], "value": summary[key]}
             for key in keys]
    wages = f"{summary['estimated_labor_cost']:,.4f}".rstrip("0")
    if len(wages.split(".")[-1]) < 2:
        wages = f"{summary['estimated_labor_cost']:,.2f}"
    lines = [f"For {scope['start']} through {scope['end']}, modeled direct wages are "
             f"${wages} for {number(summary['paid_hours'])} paid worker-hours. "
             f"The proposal has {number(summary['uncovered_worker_slots'])} uncovered worker-intervals."]
    if policy["protected_through"]:
        lines.append(f"The proposal retains commitments through {policy['protected_through']}.")
    if result.get("budget"):
        lines.append(f"Its hard direct-wage cap is ${result['budget']['limit_cents'] / 100:,.2f}.")
    comparison = result.get("original_comparison") if re.search(r"\b(?:original|first)\b", text) else (
        (result.get("revision") or {}).get("comparison"))
    blocks = []
    if comparison and re.search(r"\b(?:compare|changed|append\w*|original)\b", text):
        matched = comparison["matched"]
        metrics = {"modeled_wages": "Modeled wages (USD)", "paid_hours": "Paid worker-hours",
                   "shortage_worker_intervals": "Uncovered worker-intervals"}
        rows = [[label, matched["previous"][key], matched["updated"][key], matched["delta"][key]]
                for key, label in metrics.items()]
        baseline = "Original" if re.search(r"\b(?:original|first)\b", text) else "Parent"
        blocks.append({"type": "table", "title": "Matched operating periods",
                       "columns": ["Metric", baseline, "Proposal", "Change"], "rows": rows})
        blocks.append({"type": "table", "title": "Appended operating periods",
                       "columns": ["Metric", "Proposal"], "rows": [[label, comparison["appended"][key]]
                                                                   for key, label in metrics.items()]})
    return Reply(" ".join(lines), blocks=blocks, run_id=result["run_id"], scope=scope, facts=facts, downloadable=True,
                 download_url=result["download_url"], assumptions=policy, tools_used=["read_adaptive_plan"]), None

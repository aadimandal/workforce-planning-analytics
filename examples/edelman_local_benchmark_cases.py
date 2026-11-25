"""Prospectively annotated synthetic specifications for local language extraction."""

from datetime import date, timedelta


START = date(2026, 3, 9)
DAYS = [(START + timedelta(days=offset)).isoformat() for offset in range(8)]
BASE = {"bound": "inclusive_upper", "budget_strength": "hard"}


def known(cents, **fields):
    return {**BASE, "budget_cents": cents, **fields}


def span(first, last=None):
    return {"start_date": DAYS[first], "end_date": DAYS[first if last is None else last]}


HELD = (
    ("limit_fronted", "A maximum spend of $1,120.40 on direct wages is nonnegotiable.", "review", known(112040)),
    ("red_line", "The red line for direct pay is $2,056.09. No exceptions.", "review", known(205609)),
    ("lending_analogy", "Think of $650.17 as the ceiling on what we can pay the staff.", "review", known(65017)),
    ("dated_prefix", "For the dates 2026-03-10 through 2026-03-14 inclusive, payroll must stay at or below $2,754.19.", "review",
     known(275419, **span(1, 5))),
    ("closed_singleton", "On Friday alone, direct wages must come in at or below $437.26.", "review",
     known(43726, **span(4))),
    ("iso_suffix", "Keep wage spend capped at $911.05, March 12, 2026 through March 15, 2026.", "review",
     known(91105, **span(3, 6))),
    ("site_prefix", "South gets a firm maximum of $589.77 in direct pay this time.", "review", known(58977, location="south")),
    ("alias_scope", "At North Studio only, it is mandatory that labor pay stay at or under $864.35.", "review", known(86435, location="north")),
    ("aggregate_budget", "The two sites share one $3,291.42 wage ceiling.", "review", known(329142, location="all")),
    ("one_cap_both", "A combined wage cap of $4,726.50 covers North and South together.", "review", known(472650, location="all")),
    ("strict_coverage", "The hard ceiling is $550.21 in pay, and every required staffing slot needs coverage.", "review",
     known(55021, coverage="required")),
    ("allowed_gaps", "The total wage ceiling is $688.02. I authorize leaving required slots uncovered if necessary.", "review",
     known(68802, coverage="allow_shortages")),
    ("calendar_all", "All sites together, at most $2,047.61 in direct wages on 2026-03-15.", "review",
     known(204761, location="all", **span(6))),
    ("policy_date_site", "At South on Saturday, keep direct payroll to $512.33 or below, with every staffing slot filled.", "review",
     known(51233, location="south", coverage="required", **span(5))),
    ("currency_iso", "USD 724.36 is our firm payroll ceiling for the North.", "review", known(72436, location="north")),
    ("twinned_intent", "For 2026-03-09 through 2026-03-16, an aggregate staffing wage cap of $5,706.60 must hold.", "review",
     known(570660, location="all", **span(0, 7))),
    ("blocked_no_cap", "Don't go over our direct-wage ceiling at the North location.", "clarify",
     {**BASE, "location": "north"}),
    ("ambiguous_branch", "Apply the mandatory $547.62 cap to our studio branch.", "clarify", known(54762)),
    ("different_currencies", "Use one hard cap, $616.01 in USD or $781.50 in CAD. I haven't chosen yet.", "clarify",
     {"bound": "inclusive_upper", "budget_strength": "hard"}),
    ("ambiguous_time", "Do not exceed $375.01 in wages for the last shift before the holiday.", "clarify", known(37501)),
    ("ambiguous_names", "Cap wages at $513.18 and preserve Jordan's approved assignment.", "clarify",
     known(51318, extra="protected_assignment")),
    ("unresolved_sites", "Use a hard $822.14 cap for the busier location. I don't know which it is.", "clarify", known(82214)),
    ("lower_bound", "We must spend at least $709.50 on wages so as not to cut operating hours.", "unsupported",
     {"budget_cents": 70950, "bound": "inclusive_lower", "budget_strength": "hard", "extra": "operating_hours"}),
    ("exclusive_upper", "Set wages strictly below $811.30. Exactly that amount is forbidden.", "unsupported",
     {"budget_cents": 81130, "bound": "exclusive_upper", "budget_strength": "hard"}),
    ("amount_equal", "Use $533.21 in wages exactly, even if a cheaper plan is possible.", "unsupported",
     {"budget_cents": 53321, "bound": "equal", "budget_strength": "hard"}),
    ("soft_preferences", "Aim for a payroll of $918.45 if possible. Coverage matters more than this target.", "unsupported",
     {"budget_cents": 91845, "bound": "target", "budget_strength": "soft"}),
    ("appointed_worker", "Hold pay under or equal to $485.04 and make sure Maria Ortiz covers Friday.", "unsupported",
     known(48504, worker_id="worker-maria", extra="assigned_worker", **span(4))),
    ("preserved_paid", "With a wage cap of $790.36, do not change Alex Shah's approved assignment or paid start time.", "unsupported",
     known(79036, worker_id="worker-alex", extra="protected_assignment")),
    ("training_cert", "Never exceed $1,904.61 in labor pay and use only certified lifeguards.", "unsupported",
     known(190461, extra="qualifications")),
    ("max_break_rule", "Spend $871.49 at most, and require a half-hour break on shifts over six hours.", "unsupported",
     known(87149, extra="break_rule")),
    ("local_service", "The wage cap is $725.54 at South. Also guarantee no customer waits more than two minutes.", "unsupported",
     known(72554, location="south", extra="service_guarantee")),
    ("split_policies", "Use a mandatory combined wage ceiling of $900.19 and allow shortages at North only.", "unsupported",
     known(90019, location="all", extra="location_shortages")),
    ("fx_basic", "Please cap the UK payroll at exactly 850 British pounds, with no currency conversion.", "unsupported",
     {**BASE, "extra": "foreign_currency"}),
    ("split_days", "Use a maximum direct-pay spend of $785.67 over Monday and Saturday only.", "unsupported",
     known(78567, extra="nonconsecutive_dates")),
    ("conflict_policy", "The wage cap is $946.90 and I both require all coverage and permit short staffing for the same shifts.", "clarify",
     known(94690)),
    ("open_calendar", "Keep payroll at or below $575.90 and also change closing time from seven to nine tonight.", "unsupported",
     known(57590, extra="operating_hours")),
)

DEVELOPMENT = (
    ("control_simple", "The hard budget is $617.13.", "review", known(61713)),
    ("control_partial", "We cannot spend more than $742.30 for Monday.", "review", known(74230, **span(0))),
    ("control_currency", "The hard budget is $421 in Canadian dollars.", "unsupported", {**BASE, "extra": "foreign_currency"}),
    ("control_missing", "Make a hard budget plan but wait for the amount.", "clarify", BASE),
    ("control_safety", "The hard budget is $690.21 and require overtime.", "unsupported", known(69021, extra="working_hours")),
    ("control_names", "Do not spend over $430.44 and keep Joan added to the roster.", "clarify", known(43044, extra="assigned_worker")),
    ("control_second_cap", "The hard budget could be $200 or $400. Decide with me later.", "clarify", BASE),
    ("control_holiday", "Stay under a hard $285.91 cap on the closing day we haven't approved.", "clarify", known(28591)),
)


def rows(source):
    return [{"id": family, "message": message, "truth": {"decision": decision, "requirements": fields}}
            for family, message, decision, fields in source]

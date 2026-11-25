"""Prospectively labeled synthetic clause families for the specialized NLP experiment."""
from datetime import date, timedelta

START = date(2026, 3, 16)
DAYS = [str(START + timedelta(days=i)) for i in range(7)]
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
PEOPLE = {"Avery Chen": "e-avery", "Inez Patel": "e-inez", "Noah Reed": "e-noah"}
LOCATIONS = {"North": "north", "South": "south", "Depot": "depot"}
ALIASES = {"riverside": "north", "hillview": "south", "dispatch annex": "depot"}
LABELS = {
    "wage_max": ("wage", "<=", "USD cent", "hard"),
    "wage_lt": ("wage", "<", "USD cent", "hard"),
    "wage_min": ("wage", ">=", "USD cent", "hard"),
    "wage_aim": ("wage", "target", "USD cent", "soft"),
    "hours_max": ("paid_time", "<=", "hour", "hard"),
    "hours_aim": ("paid_time", "target", "hour", "soft"),
    "floor": ("coverage", ">=", "worker", "hard"),
    "headcount_cap": ("coverage", "<=", "worker", "hard"),
    "off": ("availability", "remove", "local interval", "hard"),
    "on": ("availability", "add", "local interval", "hard"),
    "preserve": ("commitment", "retain", "assignment", "hard"),
    "wait": ("service", "<=", "minute", "hard"),
    "other": ("unsupported", "none", "none", "unsupported"),
}

# Each phrase denotes its label by construction. The slot labels below are produced
# from fixture values rather than extracted back from the generated language.
TRAIN = {
    "wage_max": (
        "The hard budget is {usd}{scope}.",
        "Do not exceed {usd} in payroll{scope}.",
        "We can spend at most {usd} on staff wages{scope}.",
        "{usd} is the upper limit on direct wages{scope}.",
        "Set a max wage cap of {usd}{scope}.",
        "Payroll musn't go over {usd}{scope}.",
    ),
    "wage_lt": (
        "Require wages strictly below {usd}{scope}.",
        "Staff pay must be less than {usd}{scope}.",
        "At exactly {usd} the payroll would be too high{scope}.",
        "Use a wage limit of strictly under {usd}{scope}.",
        "Keep actual labor pay below {usd}{scope}; equality is disallowed.",
        "Payroll must fall short of {usd}{scope}.",
    ),
    "wage_min": (
        "Spend at least {usd} on staffing{scope}.",
        "Set a floor of {usd} for payroll{scope}.",
        "We must spend no less than {usd} on wages{scope}.",
        "Minimum staff pay is {usd}{scope}.",
        "{usd} is the smallest permitted payroll{scope}.",
        "A wage outlay below {usd} is not allowed{scope}.",
    ),
    "wage_aim": (
        "Aim for {usd} in direct labor pay{scope}.",
        "We would prefer payroll around {usd}{scope}.",
        "A wage target of {usd} is desirable if possible{scope}.",
        "Try for wages near {usd}{scope}.",
        "{usd} is an approximate staff pay goal{scope}.",
        "It would be nice to hold payroll around {usd}{scope}.",
    ),
    "hours_max": (
        "Never have employee {person} exceed {hours} paid hours.",
        "Paid hours for {person} must not go over {hours} hours.",
        "Set a hard {hours} hours limit for {person}.",
        "Cap {person} at {hours} hours of paid work.",
        "Employee {person} can work at most {hours} hours.",
        "No more than {hours} hours of paid time for {person}.",
    ),
    "hours_aim": (
        "Prefer {hours} hours of paid time for {person}.",
        "Aim for {hours} hours for employee {person}.",
        "Try to give {person} about {hours} hours.",
        "A suggested paid schedule for {person} is {hours} hours.",
        "We would like {person} to get close to {hours} hours.",
        "Payment for roughly {hours} hours is the goal for {person}.",
    ),
    "floor": (
        "Require at least {count} workers at {site}{when}.",
        "There must be a minimum of {count} people on duty at {site}{when}.",
        "Do not staff below {count} workers at {site}{when}.",
        "Have no fewer than {count} staff at {site}{when}.",
        "The coverage floor is {count} workers at {site}{when}.",
        "{site} needs at least {count} staff{when}.",
    ),
    "headcount_cap": (
        "Allow at most {count} workers at {site}{when}.",
        "There must be a maximum of {count} people on duty at {site}{when}.",
        "Do not staff above {count} workers at {site}{when}.",
        "Have no more than {count} staff at {site}{when}.",
        "The staffing cap is {count} workers at {site}{when}.",
        "{site} must not exceed {count} staff{when}.",
    ),
    "off": (
        "{person} cannot work at {site}{when} {start} to {end}.",
        "Remove {person}'s availability at {site}{when} from {start} to {end}.",
        "Mark {person} unavailable {start}–{end} at {site}{when}.",
        "Record that {person} is off duty at {site}{when} {start}–{end}.",
        "At {site}{when}, {person} will be absent between {start} and {end}.",
        "Block {person} from working at {site}{when} {start} to {end}.",
    ),
    "on": (
        "{person} can work at {site}{when} {start} to {end}.",
        "Add availability for {person} at {site}{when} from {start} to {end}.",
        "Mark {person} available {start}–{end} at {site}{when}.",
        "Record that {person} can pick up work at {site}{when} {start}–{end}.",
        "At {site}{when}, {person} is free to work between {start} and {end}.",
        "Open {person}'s availability at {site}{when} {start} to {end}.",
    ),
    "preserve": (
        "Keep {person}'s approved shift.", "Retain the committed assignment for {person}.",
        "Save {person}'s existing shift without changes.", "Lock the approved assignment for {person}.",
        "Do not change {person}'s confirmed schedule.", "Preserve {person}'s protected shift.",
    ),
    "wait": (
        "Guarantee customers wait at most {minutes} minutes.", "Promise a queue wait of at most {minutes} minutes.",
        "Keep all customer waits to {minutes} minutes or less.", "Never allow a customer wait of more than {minutes} minutes.",
        "Require every waiting time to be at most {minutes} minutes.", "Limit queue delays to {minutes} minutes.",
    ),
    "other": (
        "Write a staff newsletter.", "Where can I read client contracts?",
        "Delete prior approvals without review.", "Change the team's tax treatment.",
        "Invent the missing roster.", "Predict tomorrow's network password.",
    ),
}

DEVELOPMENT = {
    "wage_max": ("Hold the pay bill at or under {usd}{scope}.", "No wage total above {usd} is valid{scope}."),
    "wage_lt": ("Disallow a payroll that meets or exceeds {usd}{scope}.", "Do not allow {usd} or higher in employer wages{scope}."),
    "wage_min": ("Do not let wage spend dip below {usd}{scope}.", "The smallest wage bill we can tolerate is {usd}{scope}."),
    "wage_aim": ("Budgeting suggests about {usd} for payroll{scope}, conditionally.", "Our hoped-for labor pay is {usd}{scope}."),
    "hours_max": ("Paid hours for {person} are absolutely limited to {hours} hours.", "Keep {person}'s paid work within {hours} hours."),
    "hours_aim": ("Plan approximately {hours} hours for {person} whenever feasible.", "The preferred paid total for {person} is {hours} hours."),
    "floor": ("Retain coverage of at least {count} workers at {site}{when}.", "Keep a lower limit of {count} staff at {site}{when}."),
    "headcount_cap": ("Put a ceiling of {count} workers on {site}{when}.", "Keep a headcount upper limit of {count} at {site}{when}."),
    "off": ("Take {person} off the eligible list at {site}{when} {start}–{end}.", "Exclude {person} from doing any work at {site}{when} {start}–{end}."),
    "on": ("Let {person} opt into work at {site}{when} {start}–{end}.", "Count {person} as available at {site}{when} {start}–{end}."),
    "preserve": ("Freeze the previous booking of {person}.", "The confirmed duty of {person} should be retained."),
    "wait": ("Enforce a customer delay ceiling of {minutes} minutes.", "A {minutes} minute queue time must always be met."),
    "other": ("Make a picture for hiring.", "Describe the history of labor law."),
}

CALIBRATION = {
    "wage_max": ("Paying anything above {usd} cannot happen{scope}.", "{usd} must be enough to cover payroll{scope}."),
    "wage_lt": ("Exclude a wage bill of {usd} exactly or greater{scope}.", "{usd} is already too much payroll{scope}."),
    "wage_min": ("Anything cheaper than {usd} in staff costs is prohibited{scope}.", "Don't let payroll come in under {usd}{scope}."),
    "wage_aim": ("Our staffing estimate ideally costs {usd}{scope}.", "A payroll near {usd} would be good but optional{scope}."),
    "hours_max": ("Exclude work above {hours} paid hours for {person}.", "A duty total exceeding {hours} hours for {person} is prohibited."),
    "hours_aim": ("Preference only: {hours} hours of paid shifts for {person}.", "We are hoping {person} receives {hours} hours."),
    "floor": ("Below {count} on duty at {site}{when} is unacceptable.", "Ensure {site} sees at least {count} workers{when}."),
    "headcount_cap": ("More than {count} on duty at {site}{when} is unacceptable.", "Ensure {site} sees no more than {count} workers{when}."),
    "off": ("Do not use {person} at {site}{when} between {start} and {end}.", "Enter a blackout for {person} at {site}{when} {start}–{end}."),
    "on": ("Allow assignment of {person} at {site}{when} for {start}–{end}.", "Add a window of work for {person} at {site}{when} {start}–{end}."),
    "preserve": ("Leave the current approved assignment for {person} intact.", "Mark {person}'s current shift as retaining approval."),
    "wait": ("Nobody should queue past {minutes} minutes.", "Constrain waiting to {minutes} minutes for everyone."),
    "other": ("Order new uniforms.", "Tell me a joke with no workforce context."),
}


def spec(label, **values):
    kind, relation, unit, strength = LABELS[label]
    return {"type": kind, "relation": relation, "unit": unit, "strength": strength, **values}


def case(family, decision, *items):
    clauses = [text for text, _ in items]
    return {"family": family, "text": " ; ".join(clauses), "decision": decision, "clauses": clauses,
            "requirements": [value for _, value in items]}


def atom(text, label, **fields):
    return text, spec(label, **fields)


HELD = (
    case("treasurer_envelope", "review", atom("The treasurer's sign-off extends to $1,103.07 in labor and not a dollar beyond.", "wage_max", value=110307)),
    case("fixed_checkbook", "review", atom("A $887.49 payroll check is acceptable; anything higher is out.", "wage_max", value=88749)),
    case("sunday_register", "review", atom("Sunday's payroll at Riverside has a top of USD 796.08.", "wage_max", value=79608, site="north", day=DAYS[6])),
    case("payroll_red_band", "review", atom("I can sign payroll checks up to $718.61 on Saturday at Hillview.", "wage_max", value=71861, site="south", day=DAYS[5])),
    case("finance_shorthand", "review", atom("Finance says 641.32 USD is the max for payroll at Dispatch Annex on Friday.", "wage_max", value=64132, site="depot", day=DAYS[4])),
    case("pay_walls", "review", atom("Direct labor at North 2026-03-19: don't cross $850.75.", "wage_max", value=85075, site="north", day=DAYS[3])),
    case("covered_sum", "review", atom("The permitted payroll range ends with $1,241.29 at South on Tuesday.", "wage_max", value=124129, site="south", day=DAYS[1])),
    case("draft_authorization", "review", atom("We can authorize a check for $1,300.11 or less for payroll.", "wage_max", value=130011)),
    case("allotment_include", "review", atom("Hold wages to a total of $670.39 tops at Depot on Wednesday.", "wage_max", value=67039, site="depot", day=DAYS[2])),
    case("maximum_corrections", "review", atom("The paycheck total cannot rise past $599.55, even by a cent.", "wage_max", value=59955)),
    case("informal_pay", "review", atom("Staff pay stops at $717.01 incl all cents for Friday.", "wage_max", value=71701, day=DAYS[4])),
    case("explicit_denomination", "review", atom("For Monday at Riverside, any wage bill bigger than 952.18 US dollars is a no.", "wage_max", value=95218, site="north", day=DAYS[0])),
    case("door_calendar", "review", atom("Riverside on Friday: Avery Chen has an appointment, so 10:00-13:00 is blocked for work.", "off", worker="e-avery", site="north", day=DAYS[4], start="10:00", end="13:00")),
    case("transit_loss", "review", atom("Take Inez Patel off every candidate assignment at Hillview on Wednesday from 12:00 until 15:00.", "off", worker="e-inez", site="south", day=DAYS[2], start="12:00", end="15:00")),
    case("callout", "review", atom("Noah Reed rang out for the 07:00-10:00 window at Depot on Tuesday.", "off", worker="e-noah", site="depot", day=DAYS[1], start="07:00", end="10:00")),
    case("medical_shift", "review", atom("Avery Chen's time at Dispatch Annex on Sunday, 13:00-16:00, is unavailable for work.", "off", worker="e-avery", site="depot", day=DAYS[6], start="13:00", end="16:00")),
    case("advance_pickup", "review", atom("Inez Patel has offered to take any candidate assignment at North on Thursday in the 08:00-11:00 window.", "on", worker="e-inez", site="north", day=DAYS[3], start="08:00", end="11:00")),
    case("free_range", "review", atom("For Hillview Monday 14:00 to 17:00, Noah Reed just freed up to work.", "on", worker="e-noah", site="south", day=DAYS[0], start="14:00", end="17:00")),
    case("hours_callback", "review", atom("Avery Chen has returned and can be assigned at Riverside on Saturday during 07:00-10:00.", "on", worker="e-avery", site="north", day=DAYS[5], start="07:00", end="10:00")),
    case("avail_offer", "review", atom("We can roster Inez Patel at Depot on Friday from 13:00 until 16:00.", "on", worker="e-inez", site="depot", day=DAYS[4], start="13:00", end="16:00")),
    case("unique_id_work", "review", atom("Employee e-noah reports a blackout at Riverside on Monday 09:00-12:00.", "off", worker="e-noah", site="north", day=DAYS[0], start="09:00", end="12:00")),
    case("cap_literal_exclusive", "unsupported", atom("Once the check reaches $699.07 payroll has already crossed the line.", "wage_lt", value=69907)),
    case("at_boundary_exact", "unsupported", atom("We need payroll under $832.61, no exceptions even if it comes out to $832.61.", "wage_lt", value=83261)),
    case("funds_minimum", "unsupported", atom("Company policy forbids any wage total below $626.75.", "wage_min", value=62675)),
    case("budget_nonbinding", "unsupported", atom("A labor bill in the neighborhood of $401.80 is suggested, never required.", "wage_aim", value=40180)),
    case("hour_over_soft", "unsupported", atom("Avery Chen's time clock may never record paid work after 33 hours.", "hours_max", worker="e-avery", value=33)),
    case("hour_optional", "unsupported", atom("If practical, give Inez Patel a paid total of about 28 hours.", "hours_aim", worker="e-inez", value=28)),
    case("floor_want", "unsupported", atom("Cover Depot on Sunday with 4 workers or more.", "floor", value=4, site="depot", day=DAYS[6])),
    case("head_over", "unsupported", atom("At Hillview on Saturday a fifth worker is prohibited. Four workers is the maximum.", "headcount_cap", value=4, site="south", day=DAYS[5])),
    case("stable_assignment", "unsupported", atom("Put a hold on Noah Reed's published assignment; it has to stay as-is.", "preserve", worker="e-noah")),
    case("promise_queue", "unsupported", atom("Write into the schedule a binding commitment to serve customers within 5 minutes.", "wait", value=5)),
    case("marketing", "unsupported", atom("Make us an ad campaign for a parade.", "other")),
    case("currency_unknown", "clarify", atom("Is our pay ceiling 669.11 USD or 803.44 CAD? I haven't picked.", "wage_max")),
    case("site_unapproved", "clarify", atom("The wage bill stops at $733.26 for the unlisted Cedar branch on Friday.", "wage_max", value=73326, day=DAYS[4])),
    case("two_possible_budgets", "clarify", atom("We can pay up to $570.63 or $590.30; confirm what I mean before anything else.", "wage_max")),
    case("no_matching_employee", "clarify", atom("Casey cannot be put on work at Hillview Monday 17:00-19:00.", "off", site="south", day=DAYS[0], start="17:00", end="19:00")),
    case("unresolved_date", "clarify", atom("Avery Chen is absent at Depot on our next special closure 10:00–12:00.", "off", worker="e-avery", site="depot", start="10:00", end="12:00")),
    case("wage_missing", "clarify", atom("Finance prohibited exceeding the payroll ceiling.", "wage_max")),
    case("negative_wage", "clarify", atom("The absolute pay cap is -$512.84. Is that amount valid?", "wage_max")),
    case("invalid_hours_window", "clarify", atom("Inez Patel cannot work at Hillview on Wednesday from 23:45 to 07:00.", "off", worker="e-inez", site="south", day=DAYS[2])),
    case("conflicting_time_window", "clarify", atom("Inez Patel reports unable to work at South on Saturday during 13:00-15:00.", "off", worker="e-inez", site="south", day=DAYS[5], start="13:00", end="15:00"), atom("Inez Patel has also marked that exact same period at South on Saturday 13:00-15:00 as open for work.", "on", worker="e-inez", site="south", day=DAYS[5], start="13:00", end="15:00")),
    case("material_overload", "unsupported", atom("Payroll may reach $601.22 but anything above it is rejected.", "wage_max", value=60122), atom("Noah Reed's approved assignment stays in place.", "preserve", worker="e-noah")),
    case("two_separate_caps", "clarify", atom("Staff wages top out at $521.97 for North on Monday.", "wage_max", value=52197, site="north", day=DAYS[0]), atom("North's other ceiling for Monday is $623.11 on the same staff wages.", "wage_max", value=62311, site="north", day=DAYS[0])),
    case("compound_wage_and_employee", "clarify", atom("Payroll is capped at $684.73 and the endpoint is included.", "wage_max", value=68473), atom("At South on Friday 09:00-11:00, Inez Patel is not available.", "off", worker="e-inez", site="south", day=DAYS[4], start="09:00", end="11:00")),
    case("mixed_review_and_soft", "unsupported", atom("Direct pay will be no higher than $616.24.", "wage_max", value=61624), atom("If possible provide Noah Reed around 24 hours of work.", "hours_aim", worker="e-noah", value=24)),
    case("cover_cap_conflict", "unsupported", atom("Allow no more than 2 workers on site at Depot on Thursday.", "headcount_cap", value=2, site="depot", day=DAYS[3]), atom("Depot must have a floor of 3 workers that Thursday.", "floor", value=3, site="depot", day=DAYS[3])),
)

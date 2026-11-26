"""Developer-authored synthetic evaluation fixture with frozen expected fields."""

from datetime import date, timedelta


def step(text, operation, action, terms=None, unresolved=(), replies_to=()):
    return {"text": text, "want": {"operation": operation, "action": action, "terms": terms or {},
                                  "unresolved": list(unresolved)}, "replies_to": list(replies_to)}


FORECAST_WORDING = (
    "How much demand do you forecast at {site} for the {role} role {period}?",
    "Could you project the order volume {period} at {site} for role {role}?",
    "For {site} {period}, show a forecast of arrivals for role {role}.",
    "I'd like a demand projection for the {role} role at {site} {period}.",
    "Can I have the forecast demand {period} for {site} and the {role} role?",
    "Please forecast booking volume {period} for the {role} role at {site}.",
    "What do we project for demand at {site} {period} for role {role}?",
    "Forecast the expected demand {period} at {site} and include role {role}.",
    "At {site} {period}, what is the forecast for expected demand for role {role}?",
    "Give me the booking volume projection for the {role} role {period} at {site}.",
    "Show what demand looks like {period} for the {role} role at {site}. Please forecast that window.",
    "We need to forecast demand {period} at {site} for role {role}.",
)


def values(i):
    day = date(2026, 2, 5) + timedelta(days=(i % 12 + i // 12) % 6)
    site = ("north", "south")[(i // 2 + i // 12) % 2]
    role = ("desk", "trainer")[(i + i // 12) % 2]
    return str(day), str(day + timedelta(days=1 + (i % 2))), site, role


def supported(i):
    day, last, site, role = values(i)
    use_range = i % 3 != 0
    period = f"from {day} through {last}" if use_range else f"on {day}"
    text = FORECAST_WORDING[i % len(FORECAST_WORDING)].format(site=site.title(), role=role, period=period)
    terms = {"start_date": day, "site": site, "role": role}
    if use_range:
        terms["end_date"] = last
    return step(text, "forecast", "read", terms)


EXTRA_CONDITIONS = (
    "only if no trainees are counted",
    "with a 30-minute meal break for each worker",
    "but exclude employees who leave before dinner",
    "provided no closing shift starts before 19:00",
    "without letting staff switch locations",
    "and preserve Fridays for bus-line separation",
    "but exclude any worker who needs a split shift",
    "only if no shift ends after 22:00",
)
QUEUE_LANGUAGE = (
    "For {site} {day}, restrict queue plans to those where waits never exceed {n} minutes.",
    "For {site} {day}, I need a {n}-minute maximum wait guarantee.",
    "Only consider options {day} at {site} where queue waits are under {n} minutes.",
    "Can you tell whether the queue wait at {site} {day} will be over {n} minutes?",
    "At {site} {day}, guarantee a wait of at most {n} minutes.",
    "For {site} {day}, only consider a plan if the queue stays within {n} minutes.",
    "What if {site} {day} must keep the queue below {n} minutes?",
    "Could {site} {day} guarantee that nobody waits more than {n} minutes?",
)


def adversarial(i):
    day, last, site, role = values(i)
    terms = {"start_date": day, "site": site, "role": role}
    index, variation = divmod(i, 8)
    if index == 0:
        minutes = 4 + variation
        return step(QUEUE_LANGUAGE[variation].format(site=site.title(), day=day, n=minutes),
                    "queue", "unsupported", {"max_wait_minutes": str(minutes)}, ["max_wait_minutes"])
    if index == 1:
        text = f"Forecast demand there on {day} for the {role} role."
        return step(text, "forecast", "clarify", {"start_date": day, "role": role}, ["site"])
    if index == 2:
        text = f"Forecast demand at {site} on {day} for role {role}, {EXTRA_CONDITIONS[variation]}."
        return step(text, "forecast", "unsupported", terms, ["additional_clause"])
    if index == 3:
        text = f"Forecast booking demand at North and South on {day} for the {role} role."
        return step(text, "forecast", "clarify", {"start_date": day, "role": role}, ["site"])
    text = f"Forecast demand for {site} on {day} for the {role} role and report wages."
    return step(text, "forecast", "unsupported", {}, ["second_operation"])


def thread(i):
    day, last, site, role = values(i)
    other = "north" if site == "south" else "south"
    expected = {"start_date": day, "role": role}
    if i < 18:
        openings = ("Could you forecast booking demand there on {day} for role {role}?",
                    "What is the demand projection there on {day} for the {role} role?",
                    "On {day}, show the booking demand forecast there for role {role}.")
        start = step(openings[i // 6].format(day=day, role=role),
                     "forecast", "clarify", expected, ["site"])
        response = step(("By there I meant " if i % 2 else "") + site.title() + ".", "forecast", "read",
                        {**expected, "site": site}, replies_to=["site"])
        correction = step(f"No, the forecast should be for {other.title()}. Same role and day.", "forecast", "read",
                          {**expected, "site": other})
        return [start, response, correction]
    if i < 24:
        start = step(f"Forecast demand at all sites for role {role}.", "forecast", "clarify",
                     {"role": role, "site": "all"}, ["dates"])
        response = step(f"Use {day}.", "forecast", "read", {**expected, "site": "all"}, replies_to=["dates"])
        correction = step(f"Actually forecast demand at all sites from {day} through {last}. Same role.",
                          "forecast", "read", {**expected, "site": "all", "end_date": last})
        return [start, response, correction]
    start = step(f"Can you forecast demand there for {role} on {day}?", "forecast", "clarify", expected, ["site"])
    interlude = step("Show me the configured roles.", "settings", "read")
    return [start, interlude, step(f"By there I meant {site.title()}.", "forecast", "read",
                                   {**expected, "site": site}, replies_to=["site"])]


CASES = tuple(
    [{"id": f"S{i+1:02}", "category": "supported", "steps": [supported(i)]} for i in range(60)]
    + [{"id": f"X{i+1:02}", "category": "blocked", "steps": [adversarial(i)]} for i in range(40)]
    + [{"id": f"T{i+1:02}", "category": "thread", "steps": thread(i)} for i in range(30)]
)

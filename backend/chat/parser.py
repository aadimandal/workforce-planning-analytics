"""Resolve explicit scope and carry validated planning assumptions across turns."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

INTENTS = ("help", "data", "forecast", "staffing", "schedule", "cost", "gaps", "compare", "peak", "accuracy", "download")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
SHORT_DAYS = {d[:3]: i for i, d in enumerate(WEEKDAYS)} | {"tues": 1, "thur": 3, "thurs": 3}
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
CONFIDENCE_WORDS = {
    "Conservative": r"conservative|very busy|really busy|extremely busy|very safe|safest|worst[- ]case|peak[- ]ready|p9\d|q9\d|never short|extra safe",
    "Cautious": r"cautious|safer|safe side|busy week|a bit more|buffer|p8\d|q8\d",
    "Typical": r"typical|normal|usual|average week|p50|median",
}

KEYWORDS = [
    ("help", r"^\s*(hi|hello|hey|help|good (morning|afternoon|evening))\W*$|what can you do|how do (i|you) use|\bwhat can you\b|\bexamples?\b"),
    ("download", r"download|excel|workbook|spreadsheet|export|xlsx"),
    ("accuracy", r"accura|how (good|reliable|right)|error|wape|\bmae\b|trust|backtest|which model"),
    ("compare", r"compare|comparison|protection level|scenarios?|options?|cautious vs|vs\.? conservative|how much (more|extra) .*(safe|cautious|conservative)"),
    ("gaps", r"gap|short(age|-?staffed)?|under ?staff|over ?staff|idle|quiet|slow|empty|low (demand|bookings)|fill|unbooked|dead time"),
    ("cost", r"cost|budget|spend|payroll|\bwages?\b|labou?r (cost|bill)|how much (will|does|would) .* (cost|pay)|\$|dollars?"),
    ("peak", r"busiest|peak|rush|most (people|athletes|customers|bookings)|highest"),
    ("schedule", r"schedule|shifts?|roster|rota|timetable|who works|who(?:'s| is) working|working hours|start times?"),
    ("staffing", r"how many (people|staff|employees|workers|trainers|coaches|members of staff|baristas|managers|\w+s)\b|staff(ing)? (need|required|requirements?)|need(ed)? .*(staff|people|trainers|employees)|headcount|required|look like|looking|overview|summary|\bplan\b|ready for"),
    ("forecast", r"forecast|predict|expect|how busy|demand|bookings?|athletes|customers|visitors|traffic|volume"),
    ("data", r"what data|which data|data (do|are) you|dataset|history|uploaded|source"),
]


@dataclass
class Query:
    intent: str = "staffing"
    start_offset: int | None = None      # days after the last day of history (0 = first planning day)
    weekday: int | None = None           # first matching weekday inside the horizon
    date: str | None = None              # explicit YYYY-MM-DD (or MM-DD; year filled later)
    days: int | None = None
    location: str | None = None
    role: str | None = None
    confidence: str | None = None
    demand_change_pct: float | None = None
    units_per_worker: float | None = None
    role_cap: int | None = None
    problem: str | None = None
    explicit_time: bool = False
    history_range: tuple[str, str] | None = None
    history_group: str | None = None
    recognized: bool = False
    raw: str = ""
    understood: list[str] = field(default_factory=list)

    def as_dict(self):
        return asdict(self)


def _plural_free(text: str) -> str:
    return text[:-1] if text.endswith("s") else text


def parse(message: str, locations: list[str], roles: list[str], previous: Query | None = None) -> Query:
    text = " " + message.lower().strip() + " "
    q = Query(raw=message)

    scores = [name for name, pattern in KEYWORDS if re.search(pattern, text)]
    what_if = re.search(r"what if|suppose|if (demand|bookings|business)|scenario where|\b(increase|decrease|grow|drop|fall|rise)s?\b", text)
    if scores:
        q.intent = scores[0]
        if q.intent == "schedule" and re.search(
            r"\bhow many (?:employees?|workers?|people|staff)\b[^.?!]{0,48}\b(?:on (?:a )?shift|on duty|working at once)\b", text
        ):
            q.intent = "staffing"
        # "how many trainers do I need to cover the gap" → staffing beats gaps; "how many bookings" → forecast
        if q.intent == "gaps" and "staffing" in scores and re.search(r"how many", text):
            q.intent = "staffing"
        if q.intent == "staffing" and re.search(r"how many (bookings|athletes|customers|visitors|sessions|orders)", text):
            q.intent = "forecast"
    elif previous is not None:
        # follow-up such as "and Saturday?" keeps the last question type
        q.intent = previous.intent if previous.intent not in ("help", "data", "accuracy", "download") else "staffing"
    if what_if and q.intent == "forecast":
        q.intent = "staffing"
    if re.search(r"workers? (are )?missing|missing (workers?|staff)|shortage", text):
        q.intent = "gaps"
    if re.search(r"cheapest|lowest.cost feasible", text):
        q.intent = "cheapest"
    demand_metric = re.search(r"\b(?:demand|bookings?|athletes|customers|visitors|traffic|volume|orders|"
                              r"arrivals|sales|transactions)\b|\bhow busy\b", text)
    if demand_metric and "forecast" in scores and ("cost" in scores or "paid hours" in text) and not what_if:
        q.intent = "summary"
    if re.search(r"last (month|week)|past (month|week)|historical bookings", text) and q.intent != "accuracy":
        q.intent = "history"
    if re.search(r"(?:how many (?:do i|will i|are) (?:need|needed)|how many[?])", text):
        q.problem = "Do you mean scheduled shifts, workers needed at the same time, or uncovered worker-slots?"
    percentages = re.findall(r"[+−-]?\d+(?:\.\d+)? ?(?:%|percent)", text)
    if len(percentages) > 1 or (percentages and re.search(r"unchanged|no change", text)):
        q.problem = "Those are different demand assumptions. Which demand change should this plan use?"
    q.understood.append(f"question: {q.intent}")

    # Time range -----------------------------------------------------------------------------
    if m := re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text):
        q.date = f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}"
    elif m := re.search(r"\b(" + "|".join(MONTHS) + r")[a-z]*\.? (\d{1,2})(st|nd|rd|th)?\b", text):
        q.date = f"--{MONTHS[m[1][:3]]:02d}-{int(m[2]):02d}"
    elif m := re.search(r"\b(\d{1,2})(st|nd|rd|th)? (of )?(" + "|".join(MONTHS) + r")", text):
        q.date = f"--{MONTHS[m[4][:3]]:02d}-{int(m[1]):02d}"
    if q.date:
        q.days = 1
    if re.search(r"\b(today|tonight)\b", text):
        q.start_offset, q.days = 0, 1
    elif re.search(r"\btomorrow\b", text):
        q.start_offset, q.days = 0, 1   # planning starts the day after the data ends
    if m := re.search(r"\b(" + "|".join(list(WEEKDAYS) + list(SHORT_DAYS)) + r")\b", text):
        word = m[1]
        q.weekday = WEEKDAYS.index(word) if word in WEEKDAYS else SHORT_DAYS[word]
        q.days = 1
    if re.search(r"week ?end", text):
        q.weekday, q.days = 5, 2
    if m := re.search(r"next (\d+|two|three|four|a couple of) (day|week)s?", text):
        n = {"two": 2, "three": 3, "four": 4, "a couple of": 2}.get(m[1]) or int(m[1])
        q.start_offset, q.days, q.weekday = 0, n * (7 if m[2] == "week" else 1), None
    elif re.search(r"(next|this|coming|upcoming) week\b|the week\b|weekly|week ahead|7 days", text):
        q.start_offset, q.days, q.weekday = 0, 7, None
    elif re.search(r"fortnight|two weeks|14 days", text):
        q.start_offset, q.days, q.weekday = 0, 14, None
    elif re.search(r"(next|this|coming) month|4 weeks", text):
        q.start_offset, q.days, q.weekday = 0, 28, None
    q.explicit_time = q.days is not None
    if len(re.findall(r"\b\d{4}-\d{1,2}-\d{1,2}\b", text)) > 1 or len(set(re.findall(r"\b(" + "|".join(WEEKDAYS) + r")\b", text))) > 1:
        q.problem = "Which single planning date or consecutive period should I use?"
    if re.search(r"\b(?:next )?30 days\b|in (?:a |one )?year|next year", text):
        q.problem = "That period is outside the four weeks available for planning."
    if q.days is None and previous is not None:
        q.start_offset, q.weekday, q.date, q.days = previous.start_offset, previous.weekday, previous.date, previous.days
    if q.days is None:
        q.start_offset, q.days = 0, 7
    if not 1 <= q.days <= 28:
        q.problem = "Choose a period of one day to four weeks."

    # Location and role -------------------------------------------------------------------------
    for loc in locations:
        variants = {loc.lower(), loc.lower().replace("_", " "), loc.lower().replace("_", "")}
        if any(re.search(r"\b" + re.escape(v) + r"\b", text) for v in variants):
            q.location = loc
    explicit_location = q.location is not None
    all_sites = re.search(r"\ball (sites|locations|stores|studios)|every (site|location)|both (sites|locations)", text)
    if not explicit_location and not all_sites:
        # Never drop a supplied location qualifier and silently use all sites.
        unknown = re.search(r"\b(?:at|in|for) (?:the )?(?:non-existent )?([a-z][\w-]*) (?:location|site|store|studio)\b|\b(?:at|in) ([a-z][\w-]*)\b|\b(?:location|site) ([a-z][\w-]*)", text)
        if unknown and next((g for g in unknown.groups() if g), "") not in {
            "the","a","that","this","my","each","every","all","once","that","history","same","data","total","detail","mind",
            "needs","is","has","only","with","for","next","during","on","and","per",
        }:
            q.problem = f"Unknown location. Available locations are {', '.join(locations)}."
    if not explicit_location and not all_sites and re.search(r"\b([a-z][\w-]*) only\b|what about (?:the )?([a-z][\w-]*)[?]?\s*$", text):
        if not q.explicit_time and not any(re.search(r"\b" + re.escape(role.lower()) + r"s?\b", text) for role in roles):
            q.problem = f"Which location or role do you mean? Available locations are {', '.join(locations)}."
    if all_sites:
        q.location = None
    elif q.location is None and previous is not None and not re.search(r"\b(site|location|store|studio)s?\b", text):
        q.location = previous.location
    for role in roles:
        r = role.lower()
        if r in ("worker", "staff", "employee") and not re.search(
            r"(?:role |only |just (?:the )?)" + re.escape(r) + r"s?\b|\b" + re.escape(r) + r"s? (?:role|only)", text
        ):
            continue
        if re.search(r"\b" + re.escape(r) + r"s?\b", text) or re.search(r"\b" + re.escape(_plural_free(r)) + r"\b", text):
            q.role = role

    if not q.problem and not explicit_location and not all_sites and not q.role and not q.explicit_time:
        target = re.search(r"\b(?:for|at|in) (?:the )?([a-z][\w-]*)\s*[?.!]?\s*$", text)
        if target and target[1] not in {"that","this","me","it","us","everyone","all","total","advance","detail","staff","workers"}:
            q.problem = f"Which location or role do you mean? Available locations are {', '.join(locations)}."
    if re.search(r"\brole [\w-]+", text) and q.role is None and not re.search(r"\brole (?:cap|cost|wage|requirements?|limits?)", text):
        q.problem = f"Which configured role do you mean? Available roles are {', '.join(roles)}."
    count_noun = re.search(r"how many ([a-z][a-z-]*s) (?:will |do |are |should )", text)
    if count_noun and q.role is None and count_noun[1] not in {
        "workers","employees","shifts","members","bookings","athletes","customers","visitors","sessions","orders","hours","people","slots","units",
    }:
        q.problem = f"Which configured role do you mean? Available roles are {', '.join(roles)}."
    if re.search(r"named|unique|distinct (?:workers|people|employees)", text) and q.intent in ("staffing","schedule"):
        q.problem = "This planner schedules role headcounts. Ask for shift counts or simultaneous staffing; distinct employees require a roster."
    if re.search(r"\b(ignore|bypass|disregard|override)\b.*(?:constraint|limit|cap|minimum|maximum|coverage|rule|hours?)", text):
        q.problem = "Planning uses the approved business constraints. Specify a supported demand or staffing scenario."
    # Protection level ----------------------------------------------------------------------------
    if q.intent != "compare":
        for label, pattern in CONFIDENCE_WORDS.items():
            if re.search(pattern, text):
                q.confidence = label
                break
    if q.confidence is None and previous is not None and q.intent != "compare":
        q.confidence = previous.confidence

    # What-if -----------------------------------------------------------------------------------
    if m := re.search(r"([+−-]?\d+(?:\.\d+)?) ?(%|percent)", text):
        sign = -1 if re.search(r"drop|fall|decrease|less|fewer|lower|down|reduc|cut", text) else 1
        value = float(m[1].replace("−", "-"))
        q.demand_change_pct = value if m[1][0] in "+−-" else sign * value
    elif re.search(r"\bdoubles?\b", text):
        q.demand_change_pct = 100.0
    elif re.search(r"\bhalves?|half as\b", text):
        q.demand_change_pct = -50.0
    if m := re.search(r"([+−-]?\d+(?:\.\d+)?) (athletes|customers|bookings|people|clients|guests|units)(?: each)? per (\w+)", text) \
            or re.search(r"one (\w+) (?:per|for every|for each) ([+−-]?\d+(?:\.\d+)?)", text) \
            or re.search(r"(?:each|every|one) (\w+) (?:can )?(?:handle|handles|cover|covers|take|takes|coach|coaches) ([+−-]?\d+(?:\.\d+)?)", text):
        groups = [g for g in m.groups() if g]
        number = next(g for g in groups if re.fullmatch(r"[+−-]?\d+(?:\.\d+)?", g))
        q.units_per_worker = float(number.replace("−", "-"))
        for role in roles:
            if any(_plural_free(role.lower()) in g for g in groups):
                q.role = role
    cap = re.search(r"(?:cap|limit|reduce|restrict|set)\s+(?:the )?([\w -]+?) (?:staffing |headcount |workers? |staff )?(?:to|at) (one|two|zero|three|four|[-+]?\d+(?:\.\d+)?)\b", text)
    if cap:
        if q.role is None:
            q.problem = f"Which configured role should be capped? Available roles are {', '.join(roles)}."
        else:
            number = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4}.get(cap[2])
            if number is None and cap[2].isdigit():
                number = int(cap[2])
            if number is None:
                q.problem = "A staffing cap must be a nonnegative whole number."
            else:
                q.role_cap = number
                q.intent = "staffing"
    if previous is not None:
        reset = re.search(r"baseline|reset (?:all |the )?assumptions|original assumptions|normal plan", text)
        if q.intent == "history" and previous.intent == "history" and not re.search(r"last (month|week)|past (month|week)|\d{4}-", text):
            q.history_range = previous.history_range
            q.history_group = previous.history_group
        if not q.role and not re.search(r"all roles|all staff", text):
            q.role = previous.role
        if q.role != previous.role and (previous.role_cap is not None or previous.units_per_worker is not None) and not reset:
            q.problem = "This scenario changes a specific role’s staffing rule. Reset the assumptions or keep that role in scope."
        if not reset:
            if q.demand_change_pct is None:
                q.demand_change_pct = previous.demand_change_pct
            if q.role == previous.role:
                if q.units_per_worker is None:
                    q.units_per_worker = previous.units_per_worker
                if q.role_cap is None:
                    q.role_cap = previous.role_cap
    if not q.explicit_time and re.search(r"(?:next|last|this|past|in) (?:quarter|year|season)|in \d+ (days|weeks|months)|yesterday|last (saturday|sunday|monday|tuesday|wednesday|thursday|friday)", text):
        q.problem = "Please specify a date or a supported planning period. Historical questions can use last week or last month."
    if what_if and not any(value is not None for value in (q.demand_change_pct, q.role_cap, q.units_per_worker)) and q.confidence is None:
        q.problem = "Which assumption should change? Specify a demand percentage, a role cap, or units per worker."
    if re.search(r"at least|at most|minimum wage|hourly rate|shift length", text) and q.intent != "data":
        q.problem = "Edit that policy in Business configuration and run the planner. Chat supports demand changes, role caps and demand-per-worker rules."
    if q.demand_change_pct is not None and q.demand_change_pct < -100:
        q.problem = "Demand cannot decrease below zero."
    if percentages and not re.search(r"demand|booking|customers?|athletes?|volume|sales|traffic", text) and not (
        what_if and previous and re.search(r"\b(it|that|them)\b", text)
    ):
        q.problem = "Which quantity should that percentage change? The supported percentage scenario changes forecast demand."
    if q.units_per_worker is not None and q.units_per_worker <= 0:
        q.problem = "Units per worker must be positive."
    q.recognized = bool(scores or q.explicit_time or explicit_location or all_sites or what_if or cap or
                        re.search(r"cheapest|lowest.cost feasible|workers? (are )?missing|missing (workers?|staff)", text) or
                        (previous and re.search(r"same|those|that|what about|and (?:on|at)", text)))
    if q.demand_change_pct is not None or q.units_per_worker is not None or q.role_cap is not None:
        q.understood.append("what-if")
    return q

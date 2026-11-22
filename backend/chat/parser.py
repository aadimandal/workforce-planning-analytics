"""Turn a manager's question into a structured planning query.

The local parser is rule based and runs on this server. An optional language
model parser (see `llm.py`) produces the same `Query`; it only ever sees the
question text, never the business data.
"""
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
    ("cost", r"cost|budget|spend|payroll|labou?r (cost|bill)|how much (will|does|would) .* (cost|pay)|\$|dollars?"),
    ("peak", r"busiest|peak|rush|most (people|athletes|customers|bookings)|highest"),
    ("schedule", r"schedule|shifts?|roster|rota|timetable|who works|working hours|start times?"),
    ("staffing", r"how many (people|staff|employees|workers|trainers|coaches|members of staff|baristas|managers|\w+s)\b|staff(ing)? (need|required)|need(ed)? .*(staff|people|trainers|employees)|headcount|required|look like|looking|overview|summary|\bplan\b|ready for"),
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
    elif re.search(r"(next|this|coming) month|30 days|4 weeks", text):
        q.start_offset, q.days, q.weekday = 0, 28, None
    if q.days is None and q.date is None and q.weekday is None and q.start_offset is None and previous is not None and not scores:
        pass
    if q.days is None and previous is not None:
        q.start_offset, q.weekday, q.date, q.days = previous.start_offset, previous.weekday, previous.date, previous.days
    if q.days is None:
        q.start_offset, q.days = 0, 7
    q.days = max(1, min(int(q.days), 28))

    # Location and role -------------------------------------------------------------------------
    for loc in locations:
        variants = {loc.lower(), loc.lower().replace("_", " "), loc.lower().replace("_", "")}
        if any(re.search(r"\b" + re.escape(v) + r"\b", text) for v in variants):
            q.location = loc
    if re.search(r"\ball (sites|locations|stores|studios)|every (site|location)|both", text):
        q.location = None
    elif q.location is None and previous is not None and not re.search(r"\b(site|location|store|studio)s?\b", text):
        q.location = previous.location
    for role in roles:
        r = role.lower()
        if re.search(r"\b" + re.escape(r) + r"s?\b", text) or re.search(r"\b" + re.escape(_plural_free(r)) + r"\b", text):
            q.role = role

    # Protection level ----------------------------------------------------------------------------
    if q.intent != "compare":
        for label, pattern in CONFIDENCE_WORDS.items():
            if re.search(pattern, text):
                q.confidence = label
                break
    if q.confidence is None and previous is not None and not scores:
        q.confidence = previous.confidence

    # What-if -----------------------------------------------------------------------------------
    if m := re.search(r"(\d+(?:\.\d+)?) ?(%|percent)", text):
        sign = -1 if re.search(r"drop|fall|decrease|less|fewer|lower|down|reduc|cut", text) else 1
        q.demand_change_pct = sign * float(m[1])
    elif re.search(r"\bdoubles?\b", text):
        q.demand_change_pct = 100.0
    elif re.search(r"\bhalves?|half as\b", text):
        q.demand_change_pct = -50.0
    if m := re.search(r"(\d+(?:\.\d+)?) (athletes|customers|bookings|people|clients|guests|units)(?: each)? per (\w+)", text) \
            or re.search(r"one (\w+) (?:per|for every|for each) (\d+(?:\.\d+)?)", text) \
            or re.search(r"(?:each|every|one) (\w+) (?:can )?(?:handle|handles|cover|covers|take|takes|coach|coaches) (\d+(?:\.\d+)?)", text):
        groups = [g for g in m.groups() if g]
        number = next(g for g in groups if re.fullmatch(r"\d+(?:\.\d+)?", g))
        q.units_per_worker = float(number)
        for role in roles:
            if any(_plural_free(role.lower()) in g for g in groups):
                q.role = role
    if (q.demand_change_pct is not None or q.units_per_worker is not None) and (what_if or q.intent in ("staffing", "cost", "forecast")):
        q.understood.append("what-if")
    elif previous is not None and not scores:
        q.demand_change_pct, q.units_per_worker = previous.demand_change_pct, previous.units_per_worker
    return q

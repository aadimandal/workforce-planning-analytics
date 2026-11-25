"""Resolve a deliberately limited availability request into a local review."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import re
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .answers import Reply


NAME = r"(?:[\w.'’\-]+(?: [\w.'’\-]+){0,5}?)"
DAY = r"(?:\d{4}-\d{2}-\d{2}|today|tomorrow|next week|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
TIME = r"(?:[01]\d|2[0-3]):[0-5]\d"
DAY_NAMES = ('monday','tuesday','wednesday','thursday','friday','saturday','sunday')
ABSENCE = re.compile(
    rf"(?P<name>{NAME}) (?:(?:cannot|can['’]t) work|"
    rf"(?:is|will be) (?:unavailable|(?:going )?on vacation|away|taking vacation)) (?:on )?(?P<day>{DAY})"
    rf"(?: from (?P<start>{TIME}) (?:to|through) (?P<end>{TIME}))?"
    r"(?: at (?P<location>[\w][\w _\-]{0,60}))?", re.I,
)
WINDOW = re.compile(rf"(?P<name>{NAME}) can work (?:on )?(?P<day>{DAY}) from (?P<start>{TIME}) (?:to|through) (?P<end>{TIME})"
                    r"(?: at (?P<location>[\w][\w _\-]{0,60}))?", re.I)
WEEKENDS = re.compile(rf"(?P<name>{NAME}) is only available on weekends(?: now)?(?: from (?P<day>\d{{4}}-\d{{2}}-\d{{2}}))?", re.I)
CHANGE_CUE = re.compile(r"\b(?:cannot|can['’]t) work\b|\b(?:is|are|will be) (?:unavailable|(?:going )?on vacation|away|only available)\b"
                        r"|\bcan work (?:an? additional|an? extra|on |today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d{4}-)"
                        r"|\b(?:availability change|change (?:their |the )?availability|move the affected shifts)\b", re.I)
UNRESOLVED_NAMES = re.compile(r"\b(?:employees?|workers?|staff|people|someone|anyone|everyone|they|he|she|and|or)\b", re.I)
IDENTITY = re.compile(r"(?:employee|worker) id (?P<id>[A-Za-z0-9][A-Za-z0-9_.-]{0,63})", re.I)


@dataclass(frozen=True)
class ChangeIntent:
    name: str
    operation: str
    start: datetime
    end: datetime
    location_id: str | None = None

    def payload(self):
        identity = {'employee_name': self.name}
        if match := IDENTITY.fullmatch(self.name):
            identity = {'worker_id': match['id']}
        return {**identity, 'operation':self.operation,
                'start':self.start.isoformat(timespec='minutes'),'end':self.end.isoformat(timespec='minutes'),
                'location_id':self.location_id}


def availability_request(message):
    return bool(CHANGE_CUE.search(message))


def scoped_dates(date_text, start, end, today):
    word = date_text.casefold()
    if word in DAY_NAMES:
        matches = [start+timedelta(days=offset) for offset in range((end-start).days+1)
                   if (start+timedelta(days=offset)).weekday()==DAY_NAMES.index(word)]
        if len(matches)!=1:
            raise ValueError('Enter the exact date in YYYY-MM-DD. This roster does not have exactly one matching weekday.')
        return matches[0],matches[0]
    if word=='next week':
        monday = today+timedelta(days=7-today.weekday())
        return monday,monday+timedelta(days=6)
    if word in {'today','tomorrow'}:
        day = today+timedelta(days=word=='tomorrow')
        return day,day
    day = date.fromisoformat(word)
    return day,day


def resolve_location(location, choices):
    normalized = re.sub(r'[-_\s]+', ' ', location).casefold()
    matches = [choice for choice in choices if re.sub(r'[-_\s]+', ' ', choice).casefold() == normalized]
    if len(matches) != 1:
        raise ValueError('Choose a location from the selected roster.')
    return matches[0]


def interpret_availability(message, context, *, today=None):
    text = message.strip().rstrip('.?!').strip()
    start,end = map(date.fromisoformat,(context['start_date'],context['end_date']))
    today = today or datetime.now(ZoneInfo(context['timezone'])).date()
    absent, extra, weekends = ABSENCE.fullmatch(text), WINDOW.fullmatch(text), WEEKENDS.fullmatch(text)
    if not any((absent,extra,weekends)):
        raise ValueError('Give one employee and one change. For added availability, include the exact date and start and end times. Review any assignment release separately.')
    if absent:
        first,last = scoped_dates(absent['day'],start,end,today)
        location = resolve_location(absent['location'], context['locations']) if absent['location'] else None
        if absent['start'] and first != last:
            raise ValueError('Enter one exact date for a partial-day absence.')
        begin = datetime.combine(first, time.fromisoformat(absent['start']) if absent['start'] else time())
        finish = (datetime.combine(first, time.fromisoformat(absent['end'])) if absent['end'] else
                  datetime.combine(last + timedelta(days=1), time()))
        change = ChangeIntent(absent['name'], 'unavailable', begin, finish, location)
    elif extra:
        first,last = scoped_dates(extra['day'],start,end,today)
        if first!=last:
            raise ValueError('Enter one exact date for the additional hours.')
        location = extra['location']
        choices = context['locations']
        if location:
            location = resolve_location(location, choices)
        elif len(choices)==1:
            location = choices[0]
        else:
            raise ValueError('Specify the location for the added hours.')
        change = ChangeIntent(extra['name'],'available',datetime.combine(first,time.fromisoformat(extra['start'])),
                              datetime.combine(first,time.fromisoformat(extra['end'])),location)
    else:
        first = date.fromisoformat(weekends['day']) if weekends['day'] else max(start,today)
        change = ChangeIntent(weekends['name'],'weekends_only',datetime.combine(first,time()),datetime.combine(end+timedelta(days=1),time()))
    if not IDENTITY.fullmatch(change.name) and UNRESOLVED_NAMES.search(change.name):
        raise ValueError('Which employee should this review use? Enter one employee name at a time.')
    if change.start.date()<start or change.end>datetime.combine(end+timedelta(days=1),time()) or change.start>=change.end:
        raise ValueError(f'Use a valid period inside the selected roster, {start} through {end} in {context["timezone"]}.')
    return change


def availability_reply(service, workspace, token, parent, message):
    if not parent:
        return Reply('Open the current approved employee roster and choose Ask about this roster. Then give the employee and availability change.'), {'mode':'workforce'}
    change = None
    try:
        context = service.context(workspace,token,parent)
        if ';' in message:
            clauses = list(re.finditer(r'(?:^|;)([^;]*)', message))
            if not 2 <= len(clauses) <= 20:
                raise ValueError('Use 2 to 20 separate employee availability statements.')
            changes = []
            source_spans = {}
            for match in clauses:
                raw = match[1]
                clause = raw.strip()
                absence = ABSENCE.fullmatch(clause.rstrip('.?!').strip())
                if not absence or not IDENTITY.fullmatch(absence['name']) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', absence['day']):
                    raise ValueError('For a combined absence review, give one employee ID and one exact YYYY-MM-DD date per clause. Separate clauses with semicolons.')
                item = interpret_availability(clause, context).payload()
                start = match.start(1) + len(raw) - len(raw.lstrip())
                source_spans[item['worker_id']] = (start, start + len(clause))
                changes.append(item)
            review = service.propose_batch(workspace, token, {'parent_schedule_id':parent,'changes':changes},
                                           source_statement=message, source_spans=source_spans)
        else:
            change = interpret_availability(message,context).payload()
            review = service.propose(workspace, token, {'parent_schedule_id':parent,**change}, source_statement=message)
    except ValueError as error:
        return Reply(str(error)),None
    except HTTPException as error:
        details = error.detail
        if isinstance(details,dict) and details.get('code')=='ambiguous_employee' and change:
            action = {'mode':'availability','parent_schedule_id':parent,'change':change,'candidates':details['candidates']}
            return Reply('More than one employee matches. Choose the employee before reviewing the change.'),action
        return Reply(details.get('message','The availability review could not be opened.') if isinstance(details,dict) else str(details)),None
    return Reply('Review the proposed availability and its impact on the approved roster. Confirming availability preserves every approved assignment. A separate review is required for any release.'),\
        {'mode':'availability','parent_schedule_id':parent,'review_id':review['id']}

"""Resolve calendar and historical periods against their explicit reference dates."""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo

import pandas as pd

from planning_calendar import is_closed_date


ISO_DATE = re.compile(r'\b\d{4}-\d{1,2}-\d{1,2}\b')
ISO_RANGE = re.compile(r'(\b\d{4}-\d{1,2}-\d{1,2}\b)\s+(?:to|through|until|and)\s+(\b\d{4}-\d{1,2}-\d{1,2}\b)', re.I)
CHRISTMAS = re.compile(r'\b(?:christmas|xmas)(?:\s+of)?(?:\s+(\d{4}))?(?:\s+week)?(?:\s+(\d{4}))?\b', re.I)
MONTH_NUMBER = {name: index for index, name in enumerate(
    ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'), 1)}
NAMED_MONTH = re.compile(
    r'\b(?:for|during|in)\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|'
    r'aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b(?:[ ,]+(\d{4})(?!\d))?', re.I)
MONTH_DAY = re.compile(r'\s+\d{1,2}(?!\d)')


def history_mode(message: str) -> str | None:
    if re.search(r'\b(?:last|previous|prior) calendar week\b', message, re.I):
        return 'calendar_week'
    if re.search(r'\b(?:latest|last|most recent|past) (?:seven|7) (?:observed |historical )?days\b', message, re.I):
        return 'observed_days'
    if re.search(r'\b(?:current|latest|this) (?:(?:partial|incomplete)(?: historical)?|observed|historical) week\b|\bweek to date\b', message, re.I):
        return 'partial_week'
    if re.search(r'\b(?:last|past) week\b|\b(?:last|most recent|latest) complete (?:historical |observed )?week\b', message, re.I):
        return 'complete_week'
    if re.search(r'\b(?:last|past) month\b', message, re.I):
        return 'complete_month'
    if re.search(r'\b(?:history|historical|observed|actual bookings|past demand)\b', message, re.I) and ISO_DATE.search(message):
        return 'dated_history'
    if re.search(r'\b(?:historical bookings|past demand|observed demand)\b', message, re.I):
        return 'historical'
    return None


def calendar_today(planner) -> date:
    zone = planner.config.get('timezone')
    return datetime.now(ZoneInfo(zone) if zone else timezone.utc).date()


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def parse_date(value: str) -> date:
    parts = [int(part) for part in value.split('-')]
    return date(*parts)


def named_month_window(message: str) -> tuple[date, date] | None:
    match = NAMED_MONTH.search(message)
    if match is None:
        return None
    if match[2] is None:
        if MONTH_DAY.match(message[match.end():]):
            return None  # The explicit day stays with the normal date parser.
        raise ValueError(f'Which year should I use for {match[1].capitalize()}? You can also enter an explicit date range.')
    year, month = int(match[2]), MONTH_NUMBER[match[1][:3].casefold()]
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


@dataclass(frozen=True)
class HistoryWindow:
    start: date
    end: date
    reference: date
    mode: str
    problem: str | None = None

    @property
    def label(self) -> str:
        return {
            'calendar_week': 'the last calendar week',
            'observed_days': 'the latest seven observed dates',
            'partial_week': 'the historical week through the latest observation',
            'complete_week': 'the most recent complete historical week',
            'complete_month': 'the last complete historical month',
            'dated_history': 'the requested historical dates',
            'historical': 'the recent historical period',
        }[self.mode]


def resolve_history_window(planner, query, *, today: date | None = None) -> HistoryWindow:
    mode = history_mode(query.raw)
    locations = [query.location] if query.location else planner.locations
    source = planner.demand[planner.demand.location_id.astype(str).isin(locations)]
    dates_by_location = {
        str(loc): set(rows.bucket_start.dt.date)
        for loc, rows in source.groupby('location_id')
    }
    dates = sorted(set().union(*dates_by_location.values()))
    history_end = dates[-1] if dates else planner.history_end.date()
    reference = history_end
    try:
        specified = ISO_DATE.findall(query.raw)
        if specified:
            start, end = parse_date(specified[0]), parse_date(specified[-1])
            mode = 'dated_history'
        elif month := named_month_window(query.raw):
            start, end = month
            mode = 'dated_history'
        elif not mode and query.history_range:
            start, end = map(parse_date, query.history_range)
            mode = 'dated_history'
        elif mode == 'complete_week':
            end = history_end - timedelta(days=(history_end.weekday() + 1) % 7)
            start = end - timedelta(days=6)
        elif mode == 'calendar_week':
            reference = today or calendar_today(planner)
            end = monday(reference) - timedelta(days=1)
            start = end - timedelta(days=6)
        elif mode == 'observed_days':
            if len(dates) < 7:
                return HistoryWindow(history_end, history_end, reference, mode,
                                     'This selection has fewer than seven observed dates.')
            start, end = dates[-7], history_end
        elif mode == 'partial_week':
            start, end = monday(history_end), history_end
        elif mode == 'complete_month':
            end = history_end.replace(day=1) - timedelta(days=1)
            start = end.replace(day=1)
        else:
            mode = 'historical'
            start, end = max(dates[0], history_end - timedelta(days=27)) if dates else history_end, history_end
    except (ValueError, OverflowError) as error:
        detail = str(error) if str(error).startswith('Which year should I use') else 'Enter valid historical dates.'
        return HistoryWindow(history_end, history_end, reference, 'historical', detail)

    problem = None
    if start > end:
        problem = 'The first historical date must be on or before the last date.'
    elif not dates or end < dates[0] or start > history_end:
        problem = f'The requested period {start} to {end} is outside the available history through {history_end}.'
    elif mode in {'complete_week', 'calendar_week', 'complete_month', 'dated_history'}:
        missing_open_date = (start < dates[0] - timedelta(days=7) or end > history_end + timedelta(days=7)
                             or any(day not in dates_by_location.get(loc, set()) and not is_closed_date(day, planner.config, loc)
                                    for day in pd.date_range(start, end).date for loc in locations))
        if missing_open_date:
            problem = f'The requested period {start} to {end} is missing observed data on one or more operating dates.'
    return HistoryWindow(start, end, reference, mode, problem)


def forecast_date_window(planner, message: str, *, today: date | None = None) -> tuple[date, date] | None:
    if match := CHRISTMAS.search(message):
        if match.group(1) and match.group(2):
            raise ValueError('Which Christmas year should I use?')
        year = match.group(1) or match.group(2)
        reference = today or calendar_today(planner)
        christmas = date(int(year), 12, 25) if year else date(reference.year, 12, 25)
        if not year and christmas < reference:
            christmas = christmas.replace(year=christmas.year + 1)
        if re.search(r'\bweek\b', message, re.I):
            return monday(christmas), monday(christmas) + timedelta(days=6)
        return christmas, christmas
    if re.search(r'\b(?:next|coming) calendar week\b', message, re.I):
        start = monday(today or calendar_today(planner)) + timedelta(days=7)
        return start, start + timedelta(days=6)
    if match := ISO_RANGE.search(message):
        return parse_date(match[1]), parse_date(match[2])
    return named_month_window(message)

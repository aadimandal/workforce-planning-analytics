"""Read-only answers for a single authorized saved roster."""
import re

from backend.planning_runs import fingerprint

from .answers import Reply, number


QUESTION = re.compile(
    r"\s*(?:what (?:is|are) (?:the )?|what (?:does|did) (?:this|the) roster |show(?: me)? (?:the )?|review (?:the )?)?"
    r"(?:roster(?: summary)?|schedule summary|summary|cost|costs|wages|modeled wages|payroll|paid hours|coverage|shortages|"
    r"protected assignments|commitments|protected commitments|cost and paid hours|wages and paid hours|"
    r"modeled wages and shortages|overview|download(?: the)? (?:roster|workbook))[.?!]?\s*", re.I)


def describe_workforce(record):
    scope = record['schedule']['scope']
    return {'label':'the selected saved employee roster', 'history_end':'', 'plan_start':scope['start'],
            'plan_start_label':scope['start'], 'locations':[scope['location']] if scope.get('location') else [], 'roles':[]}


def answer_workforce(record, message):
    if not QUESTION.fullmatch(message):
        return Reply('Ask about this roster’s wages, paid hours, coverage, commitments, or workbook. Review individual assignments and any changes in Employee rosters.'), {'mode':'workforce'}
    schedule, result = record['schedule'], record['result']
    scope = schedule['scope']
    approval = schedule.get('approval')
    count = len(approval['protected_assignment_ids']) if approval else sum(item['protected'] for item in result['assignments'])
    wages = f"{result['estimated_labor_cost']:,.4f}".rstrip('0')
    if len(wages.split('.')[-1]) < 2:
        wages = f"{result['estimated_labor_cost']:,.2f}"
    text = (f"This {schedule['status']} employee roster covers {scope['start']} through {scope['end']}. "
            f"It has ${wages} in modeled wages, {number(result['paid_hours'])} paid hours and "
            f"{result['uncovered_worker_slots']} uncovered worker-intervals. It records {count} protected assignments.")
    reply = Reply(text, scope=scope, downloadable=True, download_url=schedule['download_url'], tools_used=['read_named_roster'])
    reply.source_evidence = {'kind':'saved employee roster', 'fingerprint':fingerprint(result), 'scope':scope,
                             'values':{key:result[key] for key in ('estimated_labor_cost','paid_hours','uncovered_worker_slots')},
                             'protected_assignments':count}
    return reply, {'mode':'workforce', 'schedule_id':schedule['id']}

"""Adapt persisted KSG schedules to the CPM calculation."""
from datetime import date

from .cpm import Activity, EVERY_DAY, Link, calculate
from .project_calendars import working_calendar


def work_duration(work):
    if getattr(work, 'planned_duration_days', None) is not None:
        return work.planned_duration_days
    return (work.end_date - work.start_date).days + 1


def analyze_schedule(data, start_date, calendars):
    calendars_by_id = {row.id: working_calendar(row) for row in calendars}
    activities = [Activity(
        task['id'], task['code'], task['duration_days'], calendars_by_id.get(task['calendar_id'], EVERY_DAY),
        task['constraint_type'], date.fromisoformat(task['constraint_date']).toordinal() if task['constraint_date'] else None,
    ) for task in data['tasks']]
    links = [Link(edge['from'], edge['to'], edge['kind'], edge['lag_days']) for edge in data['links']]
    start = start_date.toordinal()
    records, _ = calculate(activities, links, start)
    completion = max((date.fromisoformat(records[task.id]['early_finish']).toordinal()
                      + int(task.duration > 0) for task in activities), default=start)
    return {'tasks': records, 'duration_days': completion - start}

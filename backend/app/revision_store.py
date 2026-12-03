"""Capture graph versions independently of interaction recordings."""
import json
from hashlib import sha256

from sqlalchemy import func, select

from .models import Dependency, Progress, Project, ProjectCalendar, ResourceAssignment, ResourceUsage, ScheduleGraph, ScheduleRevision, WbsNode, Work
from .schedule_copy import PLANNED_FIELDS

LABELS = {
    'initial': 'Исходное состояние', 'project.create': 'Создан график', 'graph.edit': 'Изменена карточка графика',
    'task.create': 'Добавлена работа', 'task.update': 'Изменена работа', 'task.archive': 'Работа убрана из графика',
    'schedule.recalculate': 'Пересчитаны сроки', 'wbs.change': 'Изменена ИСР',
    'resource.change': 'Изменены назначения ресурсов', 'fact.change': 'Зафиксирован принятый факт',
    'dependency.edit': 'Изменены связи', 'restore': 'Восстановлена версия',
}
NODE_FIELDS = ('id', 'parent_id', 'code', 'name', 'position', 'archived_at')
ASSIGNMENT_FIELDS = ('id', 'work_id', 'resource_id', 'role_id', 'unit', 'unit_rate',
                     'intensity', 'planned_qty', 'actual_qty', 'remaining_qty')
USAGE_FIELDS = ('assignment_id', 'author_id', 'used_on', 'delta', 'rate_at_entry', 'created_at')
WORK_FIELDS = ('id', 'lineage_id', 'wbs_id', 'actual_start', 'actual_end', 'status', *PLANNED_FIELDS)


def values(row, fields):
    # Store dates and decimals losslessly. Other fields are strings, IDs or booleans.
    data = {}
    for field in fields:
        value = getattr(row, field)
        data[field] = value if value is None or isinstance(value, (str, bool, int, float, list)) else str(value)
    return data


def latest_revision(db, pid, graph):
    return db.scalar(select(ScheduleRevision).where(ScheduleRevision.project_id == pid,
                    ScheduleRevision.graph_id == graph).order_by(ScheduleRevision.ordinal.desc()).limit(1))


def current_state(db, pid, graph):
    settings = db.get(ScheduleGraph, graph) if graph else db.get(Project, pid)
    works = list(db.scalars(select(Work).where(Work.project_id == pid, Work.graph_id == graph,
                Work.archived.is_(False)).order_by(Work.id)))
    ids = {work.id for work in works}
    quantities = dict(db.execute(select(Progress.work_id, func.sum(Progress.delta)).where(
        Progress.project_id == pid, Progress.work_id.in_(ids)).group_by(Progress.work_id)).all()) if ids and graph is None else {}
    rows = []
    for work in works:
        row = values(work, WORK_FIELDS)
        quantity = quantities.get(work.id) if graph is None else work.reference_actual
        row['reference_actual'] = str(quantity) if quantity is not None else None
        rows.append(row)
    links = db.scalars(select(Dependency).where(Dependency.project_id == pid, Dependency.predecessor.in_(ids),
                       Dependency.successor.in_(ids)).order_by(Dependency.predecessor, Dependency.successor))
    nodes = db.scalars(select(WbsNode).where(WbsNode.project_id == pid, WbsNode.graph_id == graph)
                       .order_by(WbsNode.position, WbsNode.code, WbsNode.id))
    calendar_ids = {work.calendar_id for work in works if work.calendar_id}
    calendars = db.scalars(select(ProjectCalendar).where(ProjectCalendar.project_id == pid,
                            ProjectCalendar.id.in_(calendar_ids)).order_by(ProjectCalendar.id))
    assignments = list(db.scalars(select(ResourceAssignment).where(ResourceAssignment.work_id.in_(ids),
                            ResourceAssignment.archived_at.is_(None)).order_by(ResourceAssignment.id)))
    usage = db.scalars(select(ResourceUsage).where(ResourceUsage.assignment_id.in_([row.id for row in assignments]))
                        .order_by(ResourceUsage.used_on, ResourceUsage.created_at, ResourceUsage.id))
    attributes = values(settings, ('name', 'description', 'start_date', 'calculation_start'))
    attributes['folder'] = getattr(settings, 'folder', '')
    return {
        'schema_version': 1, 'settings': attributes,
        'works': rows, 'links': [values(link, ('predecessor', 'successor', 'kind', 'lag_days')) for link in links],
        'nodes': [values(node, NODE_FIELDS) for node in nodes],
        'calendars': [values(calendar, ('id', 'name', 'week_minutes', 'exceptions')) for calendar in calendars],
        'assignments': [values(row, ASSIGNMENT_FIELDS) for row in assignments],
        'usage': [values(row, USAGE_FIELDS) for row in usage],
    }


def capture_revision(db, pid, graph, user, action, *, label=None):
    db.flush()
    saved = current_state(db, pid, graph)
    fingerprint = sha256(json.dumps(saved, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if label is None:
        previous = latest_revision(db, pid, graph)
        if previous is not None and previous.fingerprint == fingerprint:
            return previous
    revision = ScheduleRevision(project_id=pid, graph_id=graph, author_id=user.id,
                                action=action, label=label or LABELS[action], fingerprint=fingerprint,
                                snapshot=saved)
    db.add(revision)
    db.flush()
    return revision


def seed_revision(db, pid, graph, user):
    if latest_revision(db, pid, graph) is None:
        capture_revision(db, pid, graph, user, 'initial')

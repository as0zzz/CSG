"""Focused KSG scheduling API and semantic black box. No screen/key recording."""
import json
from decimal import Decimal
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from uuid import UUID
from typing import Literal
from fastapi import APIRouter, Depends, Request, Query
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import select, func, or_
from sqlalchemy.dialects.postgresql import insert
from .db import session, Session
from .models import Work, Project, Dependency, Contractor, Membership, User, TraceSession, TraceEvent, AlertOccurrence, ScheduleGraph, Axis, Progress, Inspection, Remark, uid
from .schemas import Input
from .security import current, membership, contractor_only
from .services import fail, dump, event, amount
from .schedule_alerts import build_alerts, DELAY_THRESHOLD_PP
from .project_modules import can_manage_modules, modules_for
from .schedule_registry import REGISTRY_EDIT_ROLES, graph_code, graph_works, is_frozen_graph, resolve_graph
from .work_structure import resolve_wbs, structure_payload
from .cpm import CpmError, link_violation
from .project_calendars import default_calendar_id, project_calendars, resolve_calendar, working_calendar
from .schedule_timing import analyze_schedule, work_duration
from .resources import assignments_for
from .baselines import baseline_overlays
from .financials import apply_task_costs
from .revision_store import capture_revision, seed_revision
from .custom_fields import load_project_custom_fields

router = APIRouter(prefix='/api/projects/{pid}', tags=['КСГ и чёрный ящик'])


class PredecessorLink(Input):
    predecessor_id: str
    kind: Literal['FS', 'SS', 'FF', 'SF'] = 'FS'
    lag_days: int = Field(default=0, ge=-3650, le=3650, strict=True)


class TaskInput(Input):
    code: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=250)
    start_date: date
    duration_days: int = Field(ge=0, le=3650, strict=True)
    predecessor_ids: list[str] = Field(default_factory=list, max_length=200)
    predecessor_links: list[PredecessorLink] = Field(default_factory=list, max_length=200)
    version: int = Field(default=1, ge=1)
    section: str | None = Field(default=None, min_length=1, max_length=200)
    wbs_id: str | None = Field(default=None, min_length=1, max_length=36)
    calendar_id: str | None = Field(default=None, min_length=1, max_length=36)
    constraint_type: Literal['start_no_earlier', 'start_no_later', 'finish_no_earlier',
                             'finish_no_later', 'must_start', 'must_finish'] | None = None
    constraint_date: date | None = Field(default=None, ge=date(2000, 1, 1), le=date(2100, 1, 1))
    unit: Literal['м', 'м³', 'м²', 'шт', 'т'] | None = None
    volume: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=3, allow_inf_nan=False)
    axis_id: str | None = None
    pk_start: int | None = Field(default=None, ge=0, strict=True)
    pk_end: int | None = Field(default=None, ge=0, strict=True)


class VersionInput(Input):
    version: int


class RecalculateInput(Input):
    start_date: date = Field(ge=date(2000, 1, 1), le=date(2100, 1, 1))
    versions: dict[str, int]


class SessionInput(Input):
    id: UUID
    mode: Literal['human'] = 'human'
    label: str = Field(default='Рабочая сессия', max_length=150)
    view: dict = Field(default_factory=dict)


class ClientEventInput(Input):
    id: UUID
    seq: int = Field(ge=1)
    kind: str = Field(pattern=r'^[a-z][a-z_.]{1,60}$')
    action_id: UUID | None = None
    at: datetime
    payload: dict = Field(default_factory=dict)
    observation: dict = Field(default_factory=dict)
    result: dict = Field(default_factory=dict)


class BatchInput(Input):
    events: list[ClientEventInput] = Field(max_length=100)


def scrub(value, depth=0):
    """Defense in depth: never persist credentials or arbitrary keystrokes."""
    forbidden = {'password', 'token', 'cookie', 'secret', 'authorization', 'email', 'keys', 'keystrokes'}
    if depth > 8:
        return '[depth limit]'
    if isinstance(value, dict):
        return {str(k)[:100]: scrub(v, depth + 1) for k, v in list(value.items())[:100]
                if not any(word in str(k).lower() for word in forbidden)}
    if isinstance(value, list):
        return [scrub(v, depth + 1) for v in value[:200]]
    if isinstance(value, str):
        return value[:2000]
    return value


def snapshot(db, pid, user, *, detailed=False, graph=None):
    member = membership(db, user, pid)
    return project_snapshot(db, pid, member, detailed=detailed, graph=graph)


def project_snapshot(db, pid, member=None, *, detailed=False, graph=None):
    restricted = member is not None and contractor_only(member)
    query = graph_works(pid, graph).where(Work.archived.is_(False)).order_by(Work.code)
    if restricted:
        query = query.where(Work.contractor_id == member.contractor_id)
    works = list(db.scalars(query))
    ids = {w.id for w in works}
    links = list(db.scalars(select(Dependency).where(Dependency.project_id == pid,
                      Dependency.predecessor.in_(ids), Dependency.successor.in_(ids))))
    incoming = {work.id: [] for work in works}
    for link in links:
        incoming[link.successor].append(link)
    tasks = [{'id': w.id, 'code': w.code, 'title': w.title, 'start_date': w.start_date.isoformat(),
              'end_date': w.end_date.isoformat(), 'duration_days': work_duration(w),
              'predecessor_ids': [d.predecessor for d in incoming[w.id]], 'version': w.version} for w in works]
    data = {'schema_version': 1, 'project_id': pid, 'tasks': tasks,
            'links': [{'id': d.id, 'from': d.predecessor, 'to': d.successor} for d in links]}
    if not detailed:
        # Keep the existing behavior/JSONL snapshot contract unchanged.
        return data

    for edge, stored in zip(data['links'], links):
        edge.update(kind=stored.kind, lag_days=stored.lag_days)

    # Aggregate accepted volumes in one query, restricted to visible project works.
    if graph is not None:
        accepted = {work.id: work.reference_actual or 0 for work in works}
    else:
        accepted = dict(db.execute(select(Progress.work_id, func.sum(Progress.delta))
            .where(Progress.project_id == pid, Progress.work_id.in_(ids))
            .group_by(Progress.work_id)).all()) if ids else {}
    for task, work in zip(tasks, works):
        task.update(schedule_task_details(work, accepted.get(work.id, 0)))
        task['predecessor_links'] = [{'predecessor_id': link.predecessor, 'kind': link.kind, 'lag_days': link.lag_days}
                                     for link in incoming[work.id]]

    axes_query = select(Axis).where(Axis.project_id == pid)
    if restricted:
        axes_query = axes_query.where(Axis.id.in_({w.axis_id for w in works if w.axis_id}))
    axes = list(db.scalars(axes_query))
    data.update(schema_version=2,
                pk_start=min((a.start_m for a in axes), default=None),
                pk_end=max((a.end_m for a in axes), default=None),
                axes=[{'id': a.id, 'name': a.name, 'path': a.path, 'start_m': a.start_m, 'end_m': a.end_m} for a in axes],
                alerts=[], modules=[],
                capabilities={'accepted_progress': True, 'task_details_edit': True, 'alerts': False,
                              'modules': False, 'playback': not restricted,
                              'costs': False, 'resource_assignments': False})
    return data


def schedule_task_details(work, accepted_volume):
    """Project persisted construction data into the planner's read contract."""
    planned = float(work.planned)
    actual = float(accepted_volume or 0)
    return {
        'section': work.section,
        'wbs_id': getattr(work, 'wbs_id', None),
        'calendar_id': getattr(work, 'calendar_id', None),
        'constraint_type': getattr(work, 'constraint_type', None),
        'constraint_date': work.constraint_date.isoformat() if getattr(work, 'constraint_date', None) else None,
        'axis_id': work.axis_id if work.linear else None,
        'pk_start': work.start_m if work.linear else None,
        'pk_end': work.end_m if work.linear else None,
        'unit': work.unit,
        'volume': planned,
        'actual_volume': actual,
        'progress_pct': round(actual / planned * 100, 2) if planned > 0 else None,
        'status': work.status,
        'actual_start': work.actual_start.isoformat() if work.actual_start else None,
        'actual_end': work.actual_end.isoformat() if work.actual_end else None,
    }


def apply_task_details(db, pid, work, data, *, creating=False, graph=None):
    """Update planning metadata without changing accepted fact or historical evidence."""
    accepted = Decimal(0)
    if not creating:
        accepted = (work.reference_actual or Decimal(0)) if graph is not None else amount(db, work.id)
    previous = None if creating else schedule_task_details(work, accepted)
    planned = data.volume if data.volume is not None else work.planned
    unit = data.unit if data.unit is not None else work.unit
    if planned < accepted:
        fail('План меньше уже принятого объёма')
    if work.status == 'completed' and planned != accepted:
        fail('Для завершённой работы план должен совпадать с принятым объёмом')

    # Omitted geometry preserves existing values; explicit null axis means non-linear.
    geometry_fields = {'axis_id', 'pk_start', 'pk_end'} & data.model_fields_set
    axis_id = data.axis_id if 'axis_id' in geometry_fields else work.axis_id
    start = data.pk_start if 'pk_start' in geometry_fields else work.start_m
    end = data.pk_end if 'pk_end' in geometry_fields else work.end_m
    if geometry_fields:
        if axis_id is None:
            if start is not None or end is not None:
                fail('Для пикетажа выберите железнодорожную ось')
        else:
            axis = db.scalar(select(Axis).where(Axis.id == axis_id, Axis.project_id == pid))
            if not axis or start is None or end is None or not axis.start_m <= start <= end <= axis.end_m:
                fail('Диапазон пикетов должен находиться внутри оси проекта')

    geometry_changed = (axis_id, start, end) != (work.axis_id, work.start_m, work.end_m)
    if not creating and (geometry_changed or unit != work.unit):
        # Even a corrected-to-zero volume can have historical records.
        has_history = any(db.scalar(select(model.id).where(model.project_id == pid,
                          model.work_id == work.id).limit(1)) is not None
                          for model in (Progress, Inspection, Remark))
        if has_history or (graph is not None and work.reference_actual is not None):
            fail('Нельзя менять ось, пикетаж или единицу измерения работы с историей стройконтроля', 409)

    if data.section is not None:
        work.section = data.section
    work.planned, work.unit = planned, unit
    if geometry_fields:
        work.axis_id, work.start_m, work.end_m = axis_id, start, end
        work.linear = axis_id is not None
    return previous, schedule_task_details(work, accepted)


def topo(tasks, predecessors):
    order, visited, active = [], set(), set()
    def visit(node):
        if node in active:
            fail('Связь создаёт цикл. В сетевом графике не должно быть замкнутых цепочек.')
        if node in visited:
            return
        active.add(node)
        for before in predecessors.get(node, []):
            if before not in tasks:
                fail('Предшественник не найден в этом проекте')
            visit(before)
        active.remove(node)
        visited.add(node)
        order.append(node)
    for node in tasks:
        visit(node)
    return order


def trace_owner(db, user, pid, sid, admin=False):
    member = membership(db, user, pid)
    obj = db.get(TraceSession, sid)
    if not obj or obj.project_id != pid:
        fail('Сессия записи не найдена', 404)
    if obj.user_id != user.id and not (admin and 'ProjectAdmin' in member.roles):
        fail('Эта запись принадлежит другому пользователю', 403)
    return obj


def mutation_context(db, user, pid, request, roles=None, *, graph=None):
    membership(db, user, pid, roles or (REGISTRY_EDIT_ROLES if graph is not None else ['Planner']))
    db.scalar(select(Project).where(Project.id == pid).with_for_update(key_share=True))
    resolve_graph(db, pid, graph, edit=True)
    seed_revision(db, pid, graph, user)
    before = snapshot(db, pid, user, graph=graph)
    sid = request.headers.get('X-Trace-Session')
    if sid:
        trace = trace_owner(db, user, pid, sid)
        if trace.graph_id != graph:
            fail('Сессия записи относится к другому графику', 409)
    else:
        trace = TraceSession(project_id=pid, graph_id=graph, user_id=user.id, mode='api',
                             label='Прямое действие через API', initial_state=before)
        db.add(trace); db.flush()
    action_id = request.headers.get('X-Trace-Action')
    if action_id:
        try:
            action_id = str(UUID(action_id))
        except ValueError:
            fail('Некорректный идентификатор действия')
    return trace, action_id, before


def mutation_record(db, user, pid, context, kind, payload, result):
    trace, action_id, before = context
    db.flush()
    if trace.graph_id is not None:
        manifest = db.get(ScheduleGraph, trace.graph_id)
        manifest.updated_at = datetime.now(timezone.utc)
    after = snapshot(db, pid, user, graph=trace.graph_id)
    db.add(TraceEvent(session_id=trace.id, project_id=pid, user_id=user.id, origin='server',
                      kind=kind, action_id=action_id, payload=scrub(payload), result=result,
                      before=before, after=after, observation={}))
    if kind != 'project.create':
        capture_revision(db, pid, trace.graph_id, user, kind)


@router.get('/schedule')
def get_schedule(pid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    selected = resolve_graph(db, pid, graph)
    data = project_snapshot(db, pid, member, detailed=True, graph=graph)
    project = db.get(Project, pid)
    graph_settings = selected or project
    start = graph_settings.calculation_start or graph_settings.start_date
    calendars = project_calendars(db, pid)
    data['calculation_start'] = start.isoformat()
    data['calendars'] = [dump(calendar) for calendar in calendars]
    try:
        data['cpm'] = analyze_schedule(data, start, calendars)
    except CpmError as exc:
        data['cpm'] = {'tasks': {}, 'duration_days': None, 'error': str(exc)}
    by_id = {task['id']: task for task in data['tasks']}
    data['cpm']['conflicts'] = [{'from': edge['from'], 'to': edge['to']} for edge in data['links']
                              if link_violation(edge, by_id[edge['from']], by_id[edge['to']])]
    data.update(evaluate_alerts(project, data, datetime.now(timezone.utc)))
    assignments = assignments_for(db, pid, by_id)
    overlays = baseline_overlays(db, pid, graph, member)
    for task in data['tasks']:
        task['resource_assignments'] = assignments[task['id']]
        task['baseline_dates'] = overlays.get(task['id'], [])
    apply_task_costs(db, project, data['tasks'])
    data['modules'] = modules_for(db, pid, member)
    data['wbs'] = structure_payload(db, pid, graph, member)
    data['capabilities']['alerts'] = True
    data['capabilities']['alert_history'] = True
    data['capabilities']['modules'] = True
    data['capabilities']['module_settings_edit'] = can_manage_modules(member)
    data['capabilities']['schedule_registry'] = True
    data['capabilities']['schedule_registry_edit'] = can_manage_modules(member)
    frozen = is_frozen_graph(db, pid, graph)
    graph_open = selected is None or (selected.archived_at is None and not frozen)
    data['capabilities']['wbs_edit'] = can_manage_modules(member) and graph_open
    data['capabilities']['calendar_admin'] = 'ProjectAdmin' in member.roles
    data['capabilities']['resource_assignments'] = True
    data['capabilities']['resource_admin'] = 'ProjectAdmin' in member.roles
    data['capabilities']['baselines'] = True
    data['capabilities']['schedule_history'] = True
    data['capabilities']['history_edit'] = 'Planner' in member.roles if graph is None else can_manage_modules(member)
    data['capabilities']['costs'] = True
    data['capabilities']['custom_fields'] = True
    data['capabilities']['custom_fields_admin'] = 'ProjectAdmin' in member.roles or 'Planner' in member.roles
    data['capabilities']['layouts'] = True
    data['capabilities']['exchange'] = True
    data['custom_fields'] = load_project_custom_fields(db, pid)
    editable = 'Planner' in member.roles if selected is None else graph_open and can_manage_modules(member)
    return {**data, 'graph_id': graph, 'project': {'id': pid,
                              'name': selected.name if selected is not None else project.name,
                              'code': graph_code(selected) if selected is not None else project.code,
                              'start_date': (selected.start_date if selected is not None else project.start_date).isoformat(),
                              'pk_start': data['pk_start'], 'pk_end': data['pk_end']},
            'editable': editable}


def evaluate_alerts(project, data, checked_at):
    try:
        project_timezone = ZoneInfo(project.timezone)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        project_timezone = timezone.utc
    as_of = checked_at.astimezone(project_timezone).date()
    return {'alerts': build_alerts(project.id, data['tasks'], data['links'], as_of), 'alerts_meta': {
        'evaluated_on': as_of.isoformat(),
        'timezone': str(project_timezone),
        'mode': 'computed',
        'delay_threshold_pp': float(DELAY_THRESHOLD_PP),
        'progress_method': 'linear_calendar_days',
    }}


def contractor_work_ids(pid, member, graph=None):
    return select(Work.id).where(Work.project_id == pid, Work.graph_id == graph,
                                 Work.contractor_id == member.contractor_id)


def history_page(db, pid, member, before=None, *, graph=None):
    query = select(AlertOccurrence).where(AlertOccurrence.project_id == pid, AlertOccurrence.graph_id == graph)
    if contractor_only(member):
        visible = contractor_work_ids(pid, member, graph)
        query = query.where(AlertOccurrence.task_id.in_(visible),
                            or_(AlertOccurrence.related_task_id.is_(None),
                                AlertOccurrence.related_task_id.in_(visible)))
    if before is not None:
        query = query.where(AlertOccurrence.id < before)
    rows = list(db.scalars(query.order_by(AlertOccurrence.id.desc()).limit(51)))
    return {'items': [dump(row) for row in rows[:50]],
            'next_before': rows[49].id if len(rows) > 50 else None}


@router.get('/alerts/history')
def list_alert_history(pid: str, before: int | None = Query(None, ge=1), db=Depends(session), user=Depends(current),
                       graph: str | None = None):
    member = membership(db, user, pid)
    resolve_graph(db, pid, graph)
    return history_page(db, pid, member, before, graph=graph)


@router.post('/alerts/history/refresh')
def refresh_alert_history(pid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    # Serialize checks for a project and reconcile against its full schedule.
    # A contractor checking their view must not close another contractor's alerts.
    project = db.scalar(select(Project).where(Project.id == pid).with_for_update(key_share=True))
    resolve_graph(db, pid, graph)
    data = project_snapshot(db, pid, detailed=True, graph=graph)
    checked_at = datetime.now(timezone.utc)
    evaluated = evaluate_alerts(project, data, checked_at)
    active = {alert['id']: alert for alert in evaluated['alerts']}
    previous = {row.alert_id: row for row in db.scalars(select(AlertOccurrence).where(
        AlertOccurrence.project_id == pid, AlertOccurrence.graph_id == graph, AlertOccurrence.resolved_at.is_(None)))}
    for alert_id in previous.keys() - active.keys():
        previous[alert_id].resolved_at = checked_at
    for alert_id, alert in active.items():
        if alert_id not in previous:
            db.add(AlertOccurrence(project_id=pid, graph_id=graph, alert_id=alert_id, task_id=alert['task_id'],
                                   related_task_id=alert['related_task_id'], level=alert['level'],
                                   message=alert['message'], opened_at=checked_at))
    if contractor_only(member):
        visible = set(db.scalars(contractor_work_ids(pid, member, graph)))
        evaluated['alerts'] = [alert for alert in evaluated['alerts'] if alert['task_id'] in visible
                               and (alert['related_task_id'] is None or alert['related_task_id'] in visible)]
    db.flush()
    response = {**history_page(db, pid, member, graph=graph), **evaluated}
    db.commit()
    return response


def validate_task(db, pid, data, task_id=None, *, graph=None):
    tasks = list(db.scalars(graph_works(pid, graph)))
    ids = {w.id for w in tasks if not w.archived}
    if len(data.predecessor_ids) != len(set(data.predecessor_ids)):
        fail('Предшественники не должны повторяться')
    detail_ids = {edge.predecessor_id for edge in data.predecessor_links}
    if len(detail_ids) != len(data.predecessor_links) or not detail_ids.issubset(data.predecessor_ids):
        fail('Параметры связи должны относиться к выбранным предшественникам')
    if any(p not in ids or p == task_id for p in data.predecessor_ids):
        fail('Предшественник не существует в проекте или работа ссылается на себя')
    if any(w.code == data.code and w.id != task_id for w in tasks):
        fail('Код работы уже используется', 409)
    if not date(2000, 1, 1) <= data.start_date <= date(2100, 1, 1):
        fail('Дата начала должна находиться между 2000 и 2100 годом')
    preds = {w.id: [] for w in tasks}
    for d in db.scalars(select(Dependency).where(Dependency.project_id == pid)):
        if d.successor in preds and d.predecessor in ids:
            preds[d.successor].append(d.predecessor)
    if task_id:
        preds[task_id] = data.predecessor_ids
        topo(ids, preds)


def set_predecessors(db, pid, task_id, predecessors, user, settings=()):
    existing = {d.predecessor: d for d in db.scalars(select(Dependency).where(Dependency.successor == task_id, Dependency.project_id == pid))}
    requested = {edge.predecessor_id: edge for edge in settings}
    for predecessor, d in existing.items():
        if predecessor not in predecessors:
            event(db, user, pid, 'Удалена связь КСГ', d, dump(d))
            db.delete(d)
    db.flush()
    for predecessor in predecessors:
        details = requested.get(predecessor)
        if predecessor not in existing:
            obj = Dependency(project_id=pid, predecessor=predecessor, successor=task_id,
                             kind=details.kind if details else 'FS', lag_days=details.lag_days if details else 0)
            db.add(obj)
            event(db, user, pid, 'Добавлена связь КСГ', obj)
        elif details:
            obj = existing[predecessor]
            if (obj.kind, obj.lag_days) != (details.kind, details.lag_days):
                before = dump(obj)
                obj.kind, obj.lag_days = details.kind, details.lag_days
                event(db, user, pid, 'Изменена связь КСГ', obj, before)


def apply_timing(db, pid, work, data, *, creating=False):
    provided = data.model_fields_set
    calendar_id = (data.calendar_id if 'calendar_id' in provided
                   else default_calendar_id(db, pid) if creating else work.calendar_id)
    calendar = working_calendar(resolve_calendar(db, pid, calendar_id))
    constraint = data.constraint_type if 'constraint_type' in provided else work.constraint_type
    constraint_date = data.constraint_date if 'constraint_date' in provided else work.constraint_date
    if (constraint is None) != (constraint_date is None):
        fail('Укажите тип и дату ограничения')
    if creating or (data.start_date, data.duration_days, calendar_id) != (
            work.start_date, work_duration(work), work.calendar_id):
        start = data.start_date.toordinal()
        if not calendar.is_open(start):
            fail('Дата начала приходится на нерабочий день календаря работы')
        try:
            work.end_date = date.fromordinal(calendar.advance(start, max(0, data.duration_days - 1)))
        except CpmError as exc:
            fail(str(exc))
    work.start_date, work.planned_duration_days = data.start_date, data.duration_days
    work.calendar_id, work.constraint_type, work.constraint_date = calendar_id, constraint, constraint_date


class NewProjectInput(Input):
    name: str = Field(min_length=1, max_length=200)
    start_date: date


@router.post('/schedule/new-project')
def new_project(pid: str, data: NewProjectInput, request: Request, db=Depends(session), user=Depends(current),
                graph: str | None = None):
    context = mutation_context(db, user, pid, request, ['Planner', 'ProjectAdmin'], graph=graph)
    if not date(2000, 1, 1) <= data.start_date <= date(2100, 1, 1):
        fail('Некорректная дата начала')
    project = Project(code='KSG-' + uid()[:8], name=data.name, start_date=data.start_date,
                      end_date=data.start_date, demo_base_date=data.start_date)
    db.add(project); db.flush()
    db.add(Membership(project_id=project.id, user_id=user.id, roles=['Planner']))
    event(db, user, project.id, 'Создан график КСГ', project)
    capture_revision(db, project.id, None, user, 'project.create')
    mutation_record(db, user, pid, context, 'project.create', data.model_dump(mode='json'), {'ok': True, 'new_project_id': project.id})
    db.commit()
    return {**dump(project), 'roles': ['Planner']}


@router.post('/schedule/tasks')
def create_task(pid: str, data: TaskInput, request: Request, db=Depends(session), user=Depends(current),
                graph: str | None = None):
    context = mutation_context(db, user, pid, request, graph=graph)
    validate_task(db, pid, data, graph=graph)
    resolve_wbs(db, pid, graph, data.wbs_id)
    contractor = db.scalar(select(Contractor).where(Contractor.project_id == pid))
    if not contractor:
        contractor = Contractor(project_id=pid, name='Основной подрядчик')
        db.add(contractor); db.flush()
    work = Work(project_id=pid, graph_id=graph, wbs_id=data.wbs_id, code=data.code, title=data.title,
                responsible_id=user.id, contractor_id=contractor.id, linear=False,
                location='Контрольно-сетевой график', unit='шт', planned=Decimal(1),
                section='Основные работы', status='planned')
    apply_timing(db, pid, work, data, creating=True)
    _, details_after = apply_task_details(db, pid, work, data, creating=True)
    db.add(work); db.flush()
    set_predecessors(db, pid, work.id, data.predecessor_ids, user, data.predecessor_links)
    event(db, user, pid, 'Создана работа КСГ', work)
    mutation_record(db, user, pid, context, 'task.create', data.model_dump(mode='json'), {'task_id': work.id, 'ok': True, 'task_details_after': details_after})
    db.commit()
    return get_schedule(pid, db, user, graph)


@router.put('/schedule/tasks/{wid}')
def update_task(pid: str, wid: str, data: TaskInput, request: Request, db=Depends(session), user=Depends(current),
                graph: str | None = None):
    context = mutation_context(db, user, pid, request, graph=graph)
    work = db.scalar(graph_works(pid, graph).where(Work.id == wid, Work.archived.is_(False))
                     .with_for_update().execution_options(populate_existing=True))
    if not work:
        fail('Работа не найдена', 404)
    if work.version != data.version:
        fail('График уже изменился. Обновите его и повторите действие.', 409)
    validate_task(db, pid, data, wid, graph=graph)
    before = dump(work)
    if 'wbs_id' in data.model_fields_set and data.wbs_id != work.wbs_id:
        resolve_wbs(db, pid, graph, data.wbs_id)
    details_before, details_after = apply_task_details(db, pid, work, data, graph=graph)
    if 'wbs_id' in data.model_fields_set:
        work.wbs_id = data.wbs_id
        details_after['wbs_id'] = data.wbs_id
    work.code, work.title = data.code, data.title
    apply_timing(db, pid, work, data)
    details_after.update(calendar_id=work.calendar_id, constraint_type=work.constraint_type,
                         constraint_date=work.constraint_date.isoformat() if work.constraint_date else None)
    work.version += 1
    set_predecessors(db, pid, wid, data.predecessor_ids, user, data.predecessor_links)
    event(db, user, pid, 'Изменена работа КСГ', work, before)
    mutation_record(db, user, pid, context, 'task.update', data.model_dump(mode='json', exclude_unset=True), {'task_id': wid, 'ok': True, 'task_details_before': details_before, 'task_details_after': details_after})
    db.commit()
    return get_schedule(pid, db, user, graph)


@router.post('/schedule/tasks/{wid}/archive')
def archive_task(pid: str, wid: str, data: VersionInput, request: Request, db=Depends(session), user=Depends(current),
                 graph: str | None = None):
    context = mutation_context(db, user, pid, request, graph=graph)
    work = db.scalar(graph_works(pid, graph).where(Work.id == wid, Work.archived.is_(False))
                     .with_for_update().execution_options(populate_existing=True))
    if not work:
        fail('Работа не найдена', 404)
    if work.version != data.version:
        fail('Устаревшая версия работы', 409)
    before = dump(work)
    work.archived, work.version = True, work.version + 1
    event(db, user, pid, 'Работа убрана из КСГ', work, before)
    mutation_record(db, user, pid, context, 'task.archive', {'task_id': wid}, {'ok': True})
    db.commit()
    return get_schedule(pid, db, user, graph)


@router.post('/schedule/recalculate')
def recalculate(pid: str, data: RecalculateInput, request: Request, db=Depends(session), user=Depends(current),
                graph: str | None = None):
    context = mutation_context(db, user, pid, request, graph=graph)
    tasks = list(db.scalars(graph_works(pid, graph).where(Work.archived.is_(False))
                            .with_for_update().execution_options(populate_existing=True)))
    if {w.id: w.version for w in tasks} != data.versions:
        fail('Состав или версии работ изменились. Обновите график.', 409)
    snapshot_data = project_snapshot(db, pid, detailed=True, graph=graph)
    try:
        calculated = analyze_schedule(snapshot_data, data.start_date, project_calendars(db, pid))['tasks']
    except CpmError as exc:
        fail(str(exc))
    changed = 0
    for work in tasks:
        timing = calculated[work.id]
        start, end = date.fromisoformat(timing['early_start']), date.fromisoformat(timing['early_finish'])
        if (work.start_date, work.end_date) != (start, end):
            before = dump(work)
            work.start_date, work.end_date, work.version = start, end, work.version + 1
            event(db, user, pid, 'Рассчитаны сроки по связям КСГ', work, before)
            changed += 1
    graph_settings = resolve_graph(db, pid, graph) or db.get(Project, pid)
    graph_settings.calculation_start = data.start_date if data.start_date != graph_settings.start_date else None
    mutation_record(db, user, pid, context, 'schedule.recalculate', data.model_dump(mode='json'), {'ok': True, 'changed_tasks': changed})
    db.commit()
    return get_schedule(pid, db, user, graph)


@router.post('/recorder/sessions')
def create_session(pid: str, data: SessionInput, db=Depends(session), user=Depends(current), graph: str | None = None):
    membership(db, user, pid)
    resolve_graph(db, pid, graph)
    sid = str(data.id)
    existing = db.get(TraceSession, sid)
    if existing:
        trace_owner(db, user, pid, sid)
        if existing.graph_id != graph:
            fail('Сессия записи относится к другому графику', 409)
        return dump(existing)
    if len(json.dumps(data.view)) > 16000:
        fail('Слишком большой контекст интерфейса')
    obj = TraceSession(id=sid, project_id=pid, graph_id=graph, user_id=user.id, label=data.label,
                       mode=data.mode, initial_view=scrub(data.view), initial_state=snapshot(db, pid, user, graph=graph))
    db.add(obj)
    # ON CONFLICT makes concurrent tab reload/retry safe without creating a second session.
    values = {k: getattr(obj, k) for k in ('id', 'project_id', 'graph_id', 'user_id', 'label', 'mode', 'initial_view', 'initial_state')}
    db.expunge(obj)
    db.execute(insert(TraceSession).values(**values).on_conflict_do_nothing(index_elements=['id']))
    recorded = trace_owner(db, user, pid, sid)
    if recorded.graph_id != graph:
        fail('Сессия записи относится к другому графику', 409)
    db.commit()
    return dump(recorded)


@router.post('/recorder/sessions/{sid}/events')
def append_events(pid: str, sid: str, data: BatchInput, db=Depends(session), user=Depends(current)):
    trace_owner(db, user, pid, sid)
    acknowledged = []
    for item in data.events:
        if not item.at.tzinfo:
            fail('Время события должно содержать часовой пояс')
        if len(json.dumps(item.model_dump(mode='json'))) > 65536:
            fail('Размер одного события превышает 64 КБ')
        existing = db.get(TraceEvent, str(item.id))
        if existing and existing.session_id != sid:
            fail('Идентификатор события уже принадлежит другой сессии', 409)
        db.execute(insert(TraceEvent).values(id=str(item.id), session_id=sid, project_id=pid, user_id=user.id,
                    origin='client', kind=item.kind, action_id=str(item.action_id) if item.action_id else None,
                    client_seq=item.seq, client_at=item.at, payload=scrub(item.payload),
                    observation=scrub(item.observation), result=scrub(item.result)).on_conflict_do_nothing(index_elements=['id']))
        stored = db.get(TraceEvent, str(item.id))
        if stored.session_id != sid:
            fail('Идентификатор события уже принадлежит другой сессии', 409)
        acknowledged.append(str(item.id))
    db.commit()
    return {'acknowledged': acknowledged}


@router.get('/recorder/sessions')
def list_sessions(pid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    resolve_graph(db, pid, graph)
    query = select(TraceSession).where(TraceSession.project_id == pid, TraceSession.graph_id == graph)
    if 'ProjectAdmin' not in member.roles:
        query = query.where(TraceSession.user_id == user.id)
    objects = list(db.scalars(query.order_by(TraceSession.created_at.desc()).limit(100)))
    return [{k: v for k, v in {**dump(s), 'event_count': db.scalar(select(func.count()).select_from(TraceEvent).where(TraceEvent.session_id == s.id))}.items()
             if k not in ('initial_state', 'initial_view')} for s in objects]


@router.get('/recorder/sessions/{sid}/events')
def list_events(pid: str, sid: str, after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), db=Depends(session), user=Depends(current)):
    trace_owner(db, user, pid, sid, admin=True)
    rows = list(db.scalars(select(TraceEvent).where(TraceEvent.session_id == sid, TraceEvent.ordinal > after).order_by(TraceEvent.ordinal).limit(limit)))
    total = db.scalar(select(func.count()).select_from(TraceEvent).where(TraceEvent.session_id == sid))
    return {'items': [dump(e) for e in rows], 'total': total, 'cursor': rows[-1].ordinal if rows else after}


@router.get('/recorder/sessions/{sid}/export')
def export_session(pid: str, sid: str, db=Depends(session), user=Depends(current)):
    trace = trace_owner(db, user, pid, sid, admin=True)
    header = {'record_type': 'session', 'schema': 'aksg.behavior.v1', **dump(trace)}
    def lines():
        yield json.dumps(header, ensure_ascii=False) + '\n'
        with Session() as read:
            for item in read.scalars(select(TraceEvent).where(TraceEvent.session_id == sid).order_by(TraceEvent.ordinal)).yield_per(100):
                yield json.dumps({'record_type': 'event', 'schema': 'aksg.behavior.v1', **dump(item)}, ensure_ascii=False) + '\n'
    return StreamingResponse(lines(), media_type='application/x-ndjson', headers={'Content-Disposition': f'attachment; filename="ksg-session-{sid}.jsonl"'})


def playback_query(db, pid, user, *columns, graph=None):
    member = membership(db, user, pid)
    if contractor_only(member):
        fail('Нет доступа к истории графика', 403)
    resolve_graph(db, pid, graph)
    query = select(*columns).join(TraceSession, TraceSession.id == TraceEvent.session_id).where(
        TraceEvent.project_id == pid,
        TraceSession.graph_id == graph,
        TraceEvent.origin == 'server',
        func.json_typeof(TraceEvent.after) == 'object',
    )
    if 'ProjectAdmin' not in member.roles:
        query = query.where(TraceEvent.user_id == user.id)
    return query


def playback_summary(event):
    return {'id': event.id, 'timestamp': event.received_at.timestamp(), 'action': event.kind}


@router.get('/playback/snapshots')
def list_playback_snapshots(pid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    query = playback_query(db, pid, user, TraceEvent.id, TraceEvent.received_at, TraceEvent.kind, graph=graph)
    rows = db.execute(query.order_by(TraceEvent.ordinal.desc()).limit(100)).all()
    return [playback_summary(row) for row in reversed(rows)]


@router.get('/playback/snapshots/{sid}')
def get_playback_snapshot(pid: str, sid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    query = playback_query(db, pid, user, TraceEvent.id, TraceEvent.received_at,
                           TraceEvent.kind, TraceEvent.after, graph=graph)
    row = db.execute(query.where(TraceEvent.id == sid)).one_or_none()
    if row is None:
        fail('Снимок не найден', 404)
    return {**playback_summary(row), 'tasks': row.after['tasks'], 'links': row.after['links']}

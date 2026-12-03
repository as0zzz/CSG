"""Immutable baseline capture, assignment to BP-1..3 and date comparison."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select

from .db import session
from .finance_math import budget_for, money
from .models import Project, ProjectCalendar, ResourceAssignment, ScheduleBaseline, ScheduleGraph, Work, now
from .schedule_registry import GraphCopy, clone_graph, graph_works, lock_registry, resolve_graph
from .schemas import Input
from .security import contractor_only, current, membership
from .services import dump, event, fail

router = APIRouter(prefix='/api/projects/{pid}/baselines', tags=['Базовые планы'])


class BaselineInput(Input):
    name: str = Field(min_length=1, max_length=200)
    source: str | None = Field(default=None, min_length=1, max_length=36)
    attach_original: bool = False
    slot: int | None = Field(default=None, ge=1, le=3)


class BaselineSelection(Input):
    version: int = Field(ge=1)
    slot: int | None = Field(ge=1, le=3)


class BaselineRemoval(Input):
    version: int = Field(ge=1)
    archive_graph: bool = False


def scope_baselines(pid, graph):
    return select(ScheduleBaseline).where(ScheduleBaseline.project_id == pid, ScheduleBaseline.graph_id == graph,
                                          ScheduleBaseline.ended_at.is_(None))


def active_baselines(db, pid, graph):
    query = scope_baselines(pid, graph).order_by(ScheduleBaseline.slot.asc().nulls_last(), ScheduleBaseline.created_at.desc())
    return list(db.scalars(query))


def scoped_works(db, pid, graph, member, *, archived=False):
    query = graph_works(pid, graph)
    if not archived:
        query = query.where(Work.archived.is_(False))
    if contractor_only(member):
        query = query.where(Work.contractor_id == member.contractor_id)
    return list(db.scalars(query.order_by(Work.code, Work.id)))


def visible_baseline_tasks(baseline, member):
    tasks = baseline.snapshot['tasks']
    if contractor_only(member):
        return [task for task in tasks if task['contractor_id'] == member.contractor_id]
    return tasks


def summary(row, count=None):
    return {'id': row.id, 'name': row.name, 'source_name': row.source_name, 'slot': row.slot, 'version': row.version,
            'created_at': row.created_at.isoformat(), 'work_count': len(row.snapshot['tasks']) if count is None else count}


def budget_by_work(db, works):
    amounts = {wid: [] for wid in works}
    if amounts:
        query = select(ResourceAssignment.work_id, ResourceAssignment.planned_qty, ResourceAssignment.unit_rate).where(
            ResourceAssignment.work_id.in_(amounts), ResourceAssignment.archived_at.is_(None))
        for wid, quantity, rate in db.execute(query):
            amounts[wid].append((quantity, rate))
    return {wid: budget_for(rows) for wid, rows in amounts.items()}


def snapshot_graph(db, pid, graph):
    works = list(db.scalars(graph_works(pid, graph).where(Work.archived.is_(False)).order_by(Work.code)))
    budgets = budget_by_work(db, [work.id for work in works])
    calendars = {row.id: {'week_minutes': row.week_minutes, 'exceptions': row.exceptions}
        for row in db.scalars(select(ProjectCalendar).where(ProjectCalendar.project_id == pid,
                              ProjectCalendar.id.in_({work.calendar_id for work in works if work.calendar_id})))}
    tasks = []
    for work in works:
        budget = budgets[work.id]
        tasks.append({
            'work_id': work.id, 'lineage_id': work.lineage_id or work.id, 'contractor_id': work.contractor_id,
            'code': work.code, 'title': work.title, 'start': work.start_date.isoformat(), 'finish': work.end_date.isoformat(),
            'milestone': work.planned_duration_days == 0, 'planned_volume': str(work.planned), 'unit': work.unit,
            'budget': str(budget) if budget is not None else None, 'calendar_id': work.calendar_id,
        })
    return {'tasks': tasks, 'calendars': calendars}


def compare_matches(past, works):
    # First reserve every stable identity match, then pair older copies by code.
    by_origin = {row.lineage_id or row.id: row for row in works}
    by_code = {row.code: row for row in works}
    direct = {task['work_id']: by_origin[task['lineage_id']] for task in past if task['lineage_id'] in by_origin}
    used = {row.id for row in direct.values()}
    pairs = []
    for task in past:
        work = direct.get(task['work_id'])
        if work is not None:
            pairs.append((task, work, 'identity'))
        else:
            fallback = by_code.get(task['code'])
            if fallback is not None and fallback.id not in used:
                used.add(fallback.id)
                pairs.append((task, fallback, 'code'))
            else:
                pairs.append((task, None, None))
    pairs.extend((None, row, None) for row in works if row.id not in used)
    return pairs


def compare_rows(db, baseline, works, member):
    budgets = budget_by_work(db, [work.id for work in works])
    result = []
    for before, current, match in compare_matches(visible_baseline_tasks(baseline, member), works):
        forecast_start = current.start_date.isoformat() if current else None
        forecast_finish = current.end_date.isoformat() if current else None
        actual_start = current.actual_start.isoformat() if current and current.actual_start else None
        actual_finish = current.actual_end.isoformat() if current and current.actual_end else None
        finish = actual_finish or forecast_finish
        old_budget = Decimal(before['budget']) if before and before['budget'] is not None else None
        budget = budgets[current.id] if current else None
        start = actual_start or forecast_start
        result.append({
            'work_id': current.id if current else None, 'baseline_work_id': before['work_id'] if before else None,
            'code': current.code if current else before['code'], 'title': current.title if current else before['title'],
            'status': 'matched' if match else 'added' if current else 'removed', 'match': match,
            'baseline_start': before['start'] if before else None, 'baseline_finish': before['finish'] if before else None,
            'forecast_start': forecast_start, 'forecast_finish': forecast_finish, 'actual_start': actual_start, 'actual_finish': actual_finish,
            'start_delta': (date.fromisoformat(start) - date.fromisoformat(before['start'])).days if match else None,
            'finish_delta': (date.fromisoformat(finish) - date.fromisoformat(before['finish'])).days if match else None,
            'baseline_budget': money(old_budget), 'current_budget': money(budget),
            'budget_delta': money(budget - old_budget) if budget is not None and old_budget is not None else None,
        })
    return result


def baseline_overlays(db, pid, graph, member):
    rows = list(db.scalars(scope_baselines(pid, graph).where(ScheduleBaseline.slot.is_not(None))
                          .order_by(ScheduleBaseline.slot)))
    if not rows:
        return {}
    works = scoped_works(db, pid, graph, member)
    overlays = {}
    for row in rows:
        for task, work, _ in compare_matches(visible_baseline_tasks(row, member), works):
            if task is not None and work is not None:
                overlays.setdefault(work.id, []).append({
                    'slot': row.slot, 'name': row.name, 'start': task['start'], 'finish': task['finish'],
                })
    return overlays


def find_baseline(db, pid, graph, bid):
    row = db.scalar(scope_baselines(pid, graph).where(ScheduleBaseline.id == bid))
    if row is None:
        fail('Базовый план не найден у этого графика', 404)
    return row


def check_version(row, version):
    if row.version != version:
        fail('Базовый план изменился. Обновите список', 409)


def clear_slot(db, user, pid, graph, row_id, slot):
    if slot is None:
        return
    previous = db.scalar(scope_baselines(pid, graph).where(ScheduleBaseline.slot == slot,
                                                          ScheduleBaseline.id != row_id))
    if previous is not None:
        before = summary(previous)
        previous.slot = None
        previous.version += 1
        event(db, user, pid, 'Снято назначение базового плана', previous, before, after=summary(previous))


@router.get('')
def list_baselines(pid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    resolve_graph(db, pid, graph)
    return [summary(row, len(visible_baseline_tasks(row, member))) for row in active_baselines(db, pid, graph)]


@router.post('', status_code=201)
def create_baseline(pid: str, data: BaselineInput, db=Depends(session), user=Depends(current), graph: str | None = None):
    project = lock_registry(db, pid, user, ['Planner'] if graph is None else ('Planner', 'ProjectAdmin'))
    resolve_graph(db, pid, graph, edit=True)
    source_id = graph if data.source is None else None if data.source == 'primary' else data.source
    source = resolve_graph(db, pid, source_id)
    source_settings = source or project
    if data.attach_original and (source is None or source_id == graph):
        fail('Можно прикрепить оригинал только отдельного графика этого проекта')
    if data.attach_original and active_baselines(db, pid, source_id):
        fail('Сначала открепите базовые планы исходного графика', 409)
    if data.attach_original:
        resolve_graph(db, pid, source_id, edit=True)
        frozen_id = source_id
    else:
        copy = clone_graph(db, pid, user, source_id, GraphCopy(name=data.name,
            start_date=source_settings.start_date, include_fact=True,
            folder=source.folder if source else '', description=source_settings.description))
        frozen_id = copy['id']
    snapshot = snapshot_graph(db, pid, frozen_id)
    clear_slot(db, user, pid, graph, '', data.slot)
    row = ScheduleBaseline(project_id=pid, graph_id=graph, frozen_graph_id=frozen_id,
                           source_name=source_settings.name, name=data.name, slot=data.slot,
                           snapshot=snapshot, author_id=user.id)
    db.add(row)
    db.flush()
    result = summary(row)
    event(db, user, pid, 'Зафиксирован базовый план', row, after=result)
    db.commit()
    return result


@router.patch('/{bid}/slot')
def select_baseline(pid: str, bid: str, data: BaselineSelection, db=Depends(session), user=Depends(current), graph: str | None = None):
    lock_registry(db, pid, user, ['Planner'] if graph is None else ('Planner', 'ProjectAdmin'))
    resolve_graph(db, pid, graph, edit=True)
    row = find_baseline(db, pid, graph, bid)
    check_version(row, data.version)
    clear_slot(db, user, pid, graph, row.id, data.slot)
    before = summary(row)
    row.slot, row.version = data.slot, row.version + 1
    result = summary(row)
    event(db, user, pid, 'Назначен слот базового плана', row, before, after=result)
    db.commit()
    return result


@router.post('/{bid}/detach')
def remove_baseline(pid: str, bid: str, data: BaselineRemoval, db=Depends(session), user=Depends(current), graph: str | None = None):
    lock_registry(db, pid, user, ['Planner'] if graph is None else ('Planner', 'ProjectAdmin'))
    resolve_graph(db, pid, graph, edit=True)
    row = find_baseline(db, pid, graph, bid)
    check_version(row, data.version)
    before = summary(row)
    row.slot, row.ended_at, row.version = None, now(), row.version + 1
    if data.archive_graph:
        frozen = db.get(ScheduleGraph, row.frozen_graph_id)
        frozen.archived_at, frozen.version = row.ended_at, frozen.version + 1
    event(db, user, pid, 'Базовый план откреплён' if not data.archive_graph else 'Базовый план архивирован',
          row, before, after={'graph_archived': data.archive_graph})
    db.commit()
    return {'ok': True}


@router.get('/{bid}/compare')
def compare_baseline(pid: str, bid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    resolve_graph(db, pid, graph)
    row = find_baseline(db, pid, graph, bid)
    return compare_rows(db, row, scoped_works(db, pid, graph, member), member)

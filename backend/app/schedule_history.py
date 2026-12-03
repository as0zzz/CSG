"""List stored versions and reconstruct a historical plan as a working graph."""
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import select

from .baselines import compare_matches, scoped_works
from .db import session
from .models import Dependency, ProjectCalendar, ResourceAssignment, ResourceUsage, ScheduleRevision, WbsNode, Work, uid
from .revision_store import capture_revision
from .schedule_registry import GraphAttributes, REGISTRY_EDIT_ROLES, add_graph, graph_code, lock_registry, resolve_graph
from .schemas import Input
from .security import contractor_only, current, membership
from .services import event, fail

router = APIRouter(prefix='/api/projects/{pid}/schedule-history', tags=['История версий графика'])


class VersionName(Input):
    name: str = Field(min_length=1, max_length=200)


def version_query(pid, graph):
    return select(ScheduleRevision).where(ScheduleRevision.project_id == pid, ScheduleRevision.graph_id == graph)


def get_version(db, pid, graph, version_id):
    row = db.scalar(version_query(pid, graph).where(ScheduleRevision.id == version_id))
    if row is None:
        fail('Версия не найдена в этом графике', 404)
    return row


def visible_works(row, member):
    works = row.snapshot['works']
    if contractor_only(member):
        return [work for work in works if work['contractor_id'] == member.contractor_id]
    return works


def version_info(row, member):
    return {'id': row.id, 'ordinal': row.ordinal, 'label': row.label, 'action': row.action,
            'created_at': row.created_at.isoformat(), 'work_count': len(visible_works(row, member))}


@router.get('')
def list_versions(pid: str, before: int | None = Query(None, ge=1), db=Depends(session),
                  user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    resolve_graph(db, pid, graph)
    query = version_query(pid, graph)
    if before is not None:
        query = query.where(ScheduleRevision.ordinal < before)
    rows = list(db.scalars(query.order_by(ScheduleRevision.ordinal.desc()).limit(51)))
    return {'items': [version_info(row, member) for row in rows[:50]],
            'next_before': rows[49].ordinal if len(rows) > 50 else None}


@router.get('/{rid}')
def show_version(pid: str, rid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    resolve_graph(db, pid, graph)
    saved = get_version(db, pid, graph, rid)
    current_works = scoped_works(db, pid, graph, member)
    historical = [{**work, 'work_id': work['id'], 'lineage_id': work['lineage_id'] or work['id']}
                  for work in visible_works(saved, member)]
    rows = []
    for past, work, _ in compare_matches(historical, current_works):
        dates = (past['start_date'], past['end_date']) if past is not None else (None, None)
        current_dates = (work.start_date.isoformat(), work.end_date.isoformat()) if work is not None else (None, None)
        status = 'added' if past is None else 'removed' if work is None else 'changed' if dates != current_dates else 'same'
        if status == 'same' and (past['code'], past['title']) != (work.code, work.title):
            status = 'changed'
        rows.append({'id': work.id if work else past['id'], 'code': work.code if work else past['code'],
                     'title': work.title if work else past['title'], 'saved_start': dates[0], 'saved_finish': dates[1],
                     'current_start': current_dates[0], 'current_finish': current_dates[1], 'status': status})
    return {**version_info(saved, member), 'works': rows}


@router.post('', status_code=201)
def save_version(pid: str, data: VersionName, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid, ['Planner'] if graph is None else REGISTRY_EDIT_ROLES)
    lock_registry(db, pid, user)
    resolve_graph(db, pid, graph)
    row = capture_revision(db, pid, graph, user, 'checkpoint', label=data.name)
    output = version_info(row, member)
    event(db, user, pid, 'Сохранена контрольная версия графика', row, after=output)
    db.commit()
    return output


def map_calendars(db, pid, saved, ordinal):
    source = {row.id: row for row in db.scalars(select(ProjectCalendar).where(ProjectCalendar.project_id == pid))}
    names = {row.name.casefold() for row in source.values()}
    mapping = {}
    for calendar in saved:
        existing = source.get(calendar['id'])
        if existing and existing.archived_at is None and (existing.week_minutes, existing.exceptions) == (
                calendar['week_minutes'], calendar['exceptions']):
            mapping[calendar['id']] = existing.id
            continue
        prefix = f"{calendar['name'][:112]} · версия {ordinal}"
        name, index = prefix, 1
        while name.casefold() in names:
            index += 1
            name = f'{prefix} ({index})'
        names.add(name.casefold())
        copy = ProjectCalendar(id=uid(), project_id=pid, name=name, week_minutes=calendar['week_minutes'],
                               exceptions=calendar['exceptions'], is_default=False)
        db.add(copy)
        mapping[calendar['id']] = copy.id
    return mapping


def restore_snapshot(db, pid, graph, saved, ordinal):
    calendars = map_calendars(db, pid, saved['calendars'], ordinal)
    nodes = {item['id']: uid() for item in saved['nodes']}
    for item in saved['nodes']:
        db.add(WbsNode(id=nodes[item['id']], project_id=pid, graph_id=graph, parent_id=nodes.get(item['parent_id']),
                       name=item['name'], code=item['code'], position=item['position'],
                       archived_at=datetime.fromisoformat(item['archived_at']) if item.get('archived_at') else None))
    db.flush()
    works = {item['id']: uid() for item in saved['works']}
    copied_fields = ('code', 'title', 'section', 'contractor_id', 'responsible_id', 'axis_id', 'linear',
                     'start_m', 'end_m', 'location', 'unit', 'planned_duration_days', 'constraint_type', 'status')
    for item in saved['works']:
        attributes = {key: item[key] for key in copied_fields}
        attributes.update({
            key: date.fromisoformat(item[key]) if item[key] else None
            for key in ('start_date', 'end_date', 'constraint_date', 'actual_start', 'actual_end')
        })
        attributes.update(planned=Decimal(item['planned']),
                          reference_actual=Decimal(item['reference_actual']) if item['reference_actual'] is not None else None)
        db.add(Work(id=works[item['id']], project_id=pid, graph_id=graph, lineage_id=item['lineage_id'] or item['id'],
                    wbs_id=nodes.get(item['wbs_id']), calendar_id=calendars.get(item['calendar_id']), **attributes))
    db.flush()
    for item in saved['links']:
        db.add(Dependency(project_id=pid, predecessor=works[item['predecessor']], successor=works[item['successor']],
                          kind=item['kind'], lag_days=item['lag_days']))
    assignments = {item['id']: uid() for item in saved['assignments']}
    for item in saved['assignments']:
        rates = {key: Decimal(item[key]) if item[key] is not None else None for key in (
            'unit_rate', 'intensity', 'planned_qty', 'actual_qty', 'remaining_qty')}
        db.add(ResourceAssignment(id=assignments[item['id']], work_id=works[item['work_id']], resource_id=item['resource_id'],
                                  role_id=item['role_id'], unit=item['unit'], **rates))
    db.flush()
    for item in saved['usage']:
        db.add(ResourceUsage(assignment_id=assignments[item['assignment_id']], author_id=item['author_id'],
                             used_on=date.fromisoformat(item['used_on']), delta=Decimal(item['delta']),
                             rate_at_entry=Decimal(item['rate_at_entry']) if item['rate_at_entry'] is not None else None,
                             created_at=datetime.fromisoformat(item['created_at'])))
    db.flush()


@router.post('/{rid}/restore', status_code=201)
def restore_version(pid: str, rid: str, data: VersionName, db=Depends(session), user=Depends(current),
                    graph: str | None = None):
    lock_registry(db, pid, user, ['Planner'] if graph is None else REGISTRY_EDIT_ROLES)
    resolve_graph(db, pid, graph)
    revision = get_version(db, pid, graph, rid)
    saved = revision.snapshot
    attributes = saved['settings']
    target = add_graph(db, pid, user, GraphAttributes(name=data.name, folder=attributes.get('folder', ''),
                      start_date=date.fromisoformat(attributes['start_date']), description=attributes['description']))
    target.calculation_start = date.fromisoformat(attributes['calculation_start']) if attributes['calculation_start'] else None
    restore_snapshot(db, pid, target.id, saved, revision.ordinal)
    capture_revision(db, pid, target.id, user, 'restore')
    event(db, user, pid, 'График восстановлен из версии', target, reason=f'Версия №{revision.ordinal}')
    result = {'id': target.id, 'code': graph_code(target), 'name': target.name, 'work_count': len(saved['works'])}
    db.commit()
    return result

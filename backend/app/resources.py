"""Project resource directories and audited work assignments."""
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends
from pydantic import Field, model_validator
from sqlalchemy import func, select

from .db import session
from .models import ProjectResource, ResourceAssignment, ResourceRole, ResourceUsage, Work, now
from .project_calendars import resolve_calendar
from .resource_math import quantity_for, scheduled_minutes
from .revision_store import capture_revision, seed_revision
from .schedule_registry import REGISTRY_EDIT_ROLES, graph_works, lock_registry, resolve_graph
from .schemas import Input
from .security import contractor_only, current, membership
from .services import dump, event, fail

router = APIRouter(prefix='/api/projects/{pid}/resources', tags=['Ресурсы проекта'])
Identifier = Annotated[str, Field(min_length=1, max_length=36)]
Rate = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4, allow_inf_nan=False)]
Quantity = Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=4, allow_inf_nan=False)]


class DirectoryEntry(Input):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    parent_id: Identifier | None = None
    calendar_id: Identifier | None = None
    rate: Rate | None = None
    intensity: Rate | None = None


class Version(Input):
    version: int = Field(ge=1)


class RoleEdit(DirectoryEntry, Version):
    pass


class ResourceInput(DirectoryEntry):
    kind: Literal['labor', 'equipment', 'material', 'quantity', 'cost']
    unit: str = Field(default='', max_length=25)
    role_id: Identifier | None = None
    capacity: Rate | None = None


class ResourceEdit(ResourceInput, Version):
    pass


class AssignInput(Input):
    resource_id: Identifier | None = None
    role_id: Identifier | None = None

    @model_validator(mode='after')
    def one_target(self):
        if (self.resource_id is None) == (self.role_id is None):
            raise ValueError('Выберите один ресурс или одну роль')
        return self


class AssignmentEdit(Version):
    intensity: Rate | None = None
    unit_rate: Rate | None = None
    planned_qty: Quantity | None = None
    remaining_qty: Quantity | None = None
    actual_qty: Quantity | None = None
    used_on: date | None = None


def directory_rows(db, pid, model):
    return list(db.scalars(select(model).where(model.project_id == pid, model.archived_at.is_(None))
                           .order_by(model.code)))


def catalog(db, pid):
    return {'resources': [dump(row) for row in directory_rows(db, pid, ProjectResource)],
            'roles': [dump(row) for row in directory_rows(db, pid, ResourceRole)]}


def directory_entry(db, pid, model, item_id):
    if item_id is None:
        return None
    row = db.scalar(select(model).where(model.project_id == pid, model.id == item_id, model.archived_at.is_(None)))
    if row is None:
        fail('Запись справочника недоступна в этом проекте', 404)
    return row


def save_directory_entry(db, user, pid, model, data, item_id=None):
    lock_registry(db, pid, user, ['ProjectAdmin'])
    row = directory_entry(db, pid, model, item_id)
    if row is not None and row.version != data.version:
        fail('Запись справочника изменилась. Обновите список', 409)
    reserved_id = db.scalar(select(model.id).where(model.project_id == pid, func.lower(model.code) == data.code.lower()))
    if reserved_id is not None and reserved_id != item_id:
        fail('Этот код уже существует в справочнике', 409)
    resolve_calendar(db, pid, data.calendar_id)
    if model is ProjectResource:
        directory_entry(db, pid, ResourceRole, data.role_id)
        if row is not None and (row.unit, row.kind) != (data.unit, data.kind):
            if db.scalar(select(ResourceAssignment.id).where(ResourceAssignment.resource_id == row.id,
                         ResourceAssignment.archived_at.is_(None)).limit(1)):
                fail('У назначенного ресурса нельзя менять тип или единицу измерения', 409)
    parent = directory_entry(db, pid, model, data.parent_id)
    while parent is not None:
        if parent.id == item_id:
            fail('Родитель не может находиться в собственной ветви', 409)
        parent = directory_entry(db, pid, model, parent.parent_id)
    values = data.model_dump(exclude={'version'})
    if row is None:
        row = model(project_id=pid, **values)
        db.add(row)
        event(db, user, pid, 'Создана запись справочника ресурсов', row)
    else:
        before = dump(row)
        for key, value in values.items():
            setattr(row, key, value)
        row.version += 1
        event(db, user, pid, 'Изменена запись справочника ресурсов', row, before)
    result = dump(row)
    db.commit()
    return result


def archive_directory_entry(db, user, pid, model, item_id, data):
    lock_registry(db, pid, user, ['ProjectAdmin'])
    row = directory_entry(db, pid, model, item_id)
    if row.version != data.version:
        fail('Запись справочника изменилась. Обновите список', 409)
    target = ResourceAssignment.resource_id if model is ProjectResource else ResourceAssignment.role_id
    if db.scalar(select(ResourceAssignment.id).where(target == item_id, ResourceAssignment.archived_at.is_(None)).limit(1)):
        fail('Сначала снимите активные назначения с работ', 409)
    if db.scalar(select(model.id).where(model.parent_id == item_id, model.archived_at.is_(None)).limit(1)):
        fail('Сначала перенесите дочерние записи', 409)
    if model is ResourceRole and db.scalar(select(ProjectResource.id).where(ProjectResource.role_id == item_id,
                                          ProjectResource.archived_at.is_(None)).limit(1)):
        fail('Сначала назначьте связанным ресурсам другую роль', 409)
    before = dump(row)
    row.archived_at, row.version = now(), row.version + 1
    event(db, user, pid, 'Запись справочника ресурсов перемещена в архив', row, before)
    result = dump(row)
    db.commit()
    return result


@router.get('/catalog')
def list_catalog(pid: str, db=Depends(session), user=Depends(current)):
    membership(db, user, pid)
    return catalog(db, pid)


@router.post('/roles', status_code=201)
def create_role(pid: str, data: DirectoryEntry, db=Depends(session), user=Depends(current)):
    return save_directory_entry(db, user, pid, ResourceRole, data)


@router.patch('/roles/{rid}')
def update_role(pid: str, rid: str, data: RoleEdit, db=Depends(session), user=Depends(current)):
    return save_directory_entry(db, user, pid, ResourceRole, data, rid)


@router.post('/roles/{rid}/archive')
def archive_role(pid: str, rid: str, data: Version, db=Depends(session), user=Depends(current)):
    return archive_directory_entry(db, user, pid, ResourceRole, rid, data)


@router.post('/items', status_code=201)
def create_resource(pid: str, data: ResourceInput, db=Depends(session), user=Depends(current)):
    return save_directory_entry(db, user, pid, ProjectResource, data)


@router.patch('/items/{rid}')
def update_resource(pid: str, rid: str, data: ResourceEdit, db=Depends(session), user=Depends(current)):
    return save_directory_entry(db, user, pid, ProjectResource, data, rid)


@router.post('/items/{rid}/archive')
def archive_resource(pid: str, rid: str, data: Version, db=Depends(session), user=Depends(current)):
    return archive_directory_entry(db, user, pid, ProjectResource, rid, data)


def find_work(db, pid, graph, wid, member, *, lock=False):
    query = graph_works(pid, graph).where(Work.id == wid, Work.archived.is_(False))
    if contractor_only(member):
        query = query.where(Work.contractor_id == member.contractor_id)
    if lock:
        query = query.with_for_update(key_share=True)
    work = db.scalar(query)
    if work is None:
        fail('Работа не найдена в этом графике', 404)
    return work


def target_settings(resource, role):
    directory = resource or role
    return {
        'name': directory.name, 'code': directory.code, 'kind': resource.kind if resource else 'role',
        'resource_calendar_id': directory.calendar_id or (role.calendar_id if role else None),
        'capacity': resource.capacity if resource else None,
    }


def assignment_payload(row, resource, role, has_usage):
    return {**dump(row), **target_settings(resource, role), 'has_usage': has_usage,
            'forecast_qty': row.actual_qty + row.remaining_qty}


def assignments_for(db, pid, works):
    result = {work_id: [] for work_id in works}
    if not result:
        return result
    query = select(ResourceAssignment, ProjectResource).outerjoin(ProjectResource).where(
        ResourceAssignment.work_id.in_(result), ResourceAssignment.archived_at.is_(None)
    ).order_by(ResourceAssignment.id)
    rows = db.execute(query).all()
    if not rows:
        return result
    role_ids = {row.role_id or (resource.role_id if resource else None) for row, resource in rows}
    roles = {role.id: role for role in db.scalars(select(ResourceRole).where(ResourceRole.project_id == pid, ResourceRole.id.in_(role_ids)))}
    has_usage = set(db.scalars(select(ResourceUsage.assignment_id)
        .where(ResourceUsage.assignment_id.in_([row.id for row, _ in rows])).distinct()))
    for row, resource in rows:
        role = roles.get(row.role_id or (resource.role_id if resource else None))
        result[row.work_id].append(assignment_payload(row, resource, role, row.id in has_usage))
    return result


def planned_for_work(db, work, intensity):
    calendar = resolve_calendar(db, work.project_id, work.calendar_id)
    minutes = scheduled_minutes(work.start_date, work.end_date, calendar, milestone=work.planned_duration_days == 0)
    return quantity_for(minutes, intensity)


def assignment_scope(db, pid, graph, wid, user):
    project = lock_registry(db, pid, user, REGISTRY_EDIT_ROLES if graph is not None else ['Planner'])
    selected = resolve_graph(db, pid, graph, edit=True)
    work = find_work(db, pid, graph, wid, membership(db, user, pid), lock=True)
    seed_revision(db, pid, graph, user)
    return project, selected, work


def existing_assignment(db, wid, aid, data):
    row = db.scalar(select(ResourceAssignment).where(ResourceAssignment.id == aid,
                    ResourceAssignment.work_id == wid, ResourceAssignment.archived_at.is_(None)))
    if row is None:
        fail('Назначение ресурса не найдено у этой работы', 404)
    if row.version != data.version:
        fail('Назначение изменилось. Обновите данные', 409)
    return row


def assignment_result(db, pid, graph, wid, user):
    if graph is not None:
        graph.updated_at = now()
    result = assignments_for(db, pid, [wid])[wid]
    capture_revision(db, pid, graph.id if graph is not None else None, user, 'resource.change')
    db.commit()
    return result


@router.get('/works/{wid}/assignments')
def list_assignments(pid: str, wid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    resolve_graph(db, pid, graph)
    find_work(db, pid, graph, wid, member)
    return assignments_for(db, pid, [wid])[wid]


def choose_rate(value, inherited, default=None):
    return value if value is not None else inherited if inherited is not None else default


@router.post('/works/{wid}/assignments', status_code=201)
def create_assignment(pid: str, wid: str, data: AssignInput, db=Depends(session), user=Depends(current), graph: str | None = None):
    _, selected, work = assignment_scope(db, pid, graph, wid, user)
    resource = directory_entry(db, pid, ProjectResource, data.resource_id)
    role = directory_entry(db, pid, ResourceRole, resource.role_id if resource else data.role_id)
    if db.scalar(select(ResourceAssignment.id).where(ResourceAssignment.work_id == wid,
                  ResourceAssignment.resource_id == data.resource_id, ResourceAssignment.role_id == data.role_id,
                  ResourceAssignment.archived_at.is_(None))):
        fail('Этот ресурс или роль уже назначены на работу', 409)
    intensity = choose_rate(resource.intensity if resource else None, role.intensity if role else None, Decimal(1))
    unit_rate = choose_rate(resource.rate if resource else None, role.rate if role else None)
    quantity = planned_for_work(db, work, intensity)
    row = ResourceAssignment(work_id=wid, resource_id=data.resource_id, role_id=data.role_id,
                             unit=resource.unit if resource else 'ч', intensity=intensity, unit_rate=unit_rate,
                             planned_qty=quantity, remaining_qty=quantity)
    db.add(row)
    event(db, user, pid, 'Назначен ресурс на работу', row)
    return assignment_result(db, pid, selected, wid, user)


def project_zone(project):
    try:
        return ZoneInfo(project.timezone)
    except (ZoneInfoNotFoundError, TypeError, ValueError):
        return timezone.utc


def project_today(project):
    return datetime.now(project_zone(project)).date()


def usage_entries(db, aid):
    return list(db.scalars(select(ResourceUsage).where(ResourceUsage.assignment_id == aid)
                           .order_by(ResourceUsage.used_on, ResourceUsage.created_at)))


def add_usage(db, user, row, entries, used_on, delta):
    days = {used_on: delta}
    for entry in entries:
        days[entry.used_on] = days.get(entry.used_on, Decimal(0)) + entry.delta
    balance = Decimal(0)
    for day in sorted(days):
        balance += days[day]
        if balance < 0:
            fail('На выбранную дату корректировка сделает фактический расход отрицательным')
    usage = ResourceUsage(assignment_id=row.id, author_id=user.id, used_on=used_on,
                          delta=delta, rate_at_entry=row.unit_rate)
    db.add(usage)


@router.patch('/works/{wid}/assignments/{aid}')
def update_assignment(pid: str, wid: str, aid: str, data: AssignmentEdit,
                      db=Depends(session), user=Depends(current), graph: str | None = None):
    project, selected, work = assignment_scope(db, pid, graph, wid, user)
    row = existing_assignment(db, wid, aid, data)
    fields = data.model_fields_set
    entries = usage_entries(db, aid)
    plan_edit = ((data.intensity is not None and data.intensity != row.intensity)
                 or ('unit_rate' in fields and data.unit_rate != row.unit_rate)
                 or (data.planned_qty is not None and data.planned_qty != row.planned_qty))
    if plan_edit and (work.status != 'planned' or work.actual_start is not None or entries):
        fail('Для начатой работы или назначения с фактом редактируются факт и остаток', 409)
    before = dump(row)
    previous_plan = row.planned_qty
    if data.intensity is not None and data.intensity != row.intensity:
        row.intensity = data.intensity
        row.planned_qty = planned_for_work(db, work, data.intensity)
    if data.planned_qty is not None:
        row.planned_qty = data.planned_qty
    if 'unit_rate' in fields:
        row.unit_rate = data.unit_rate
    delta = (data.actual_qty - row.actual_qty) if data.actual_qty is not None else Decimal(0)
    if delta or (data.actual_qty is not None and data.used_on is not None and not entries):
        add_usage(db, user, row, entries, data.used_on or project_today(project), delta)
        row.actual_qty = data.actual_qty
    if data.remaining_qty is not None:
        row.remaining_qty = data.remaining_qty
    elif delta or row.planned_qty != previous_plan:
        row.remaining_qty = max(Decimal(0), row.remaining_qty + row.planned_qty - previous_plan - delta)
    row.version += 1
    event(db, user, pid, 'Изменено назначение ресурса', row, before)
    return assignment_result(db, pid, selected, wid, user)


@router.post('/works/{wid}/assignments/{aid}/archive')
def archive_assignment(pid: str, wid: str, aid: str, data: Version,
                       db=Depends(session), user=Depends(current), graph: str | None = None):
    _, selected, _ = assignment_scope(db, pid, graph, wid, user)
    row = existing_assignment(db, wid, aid, data)
    if row.actual_qty or db.scalar(select(ResourceUsage.id).where(ResourceUsage.assignment_id == aid).limit(1)):
        fail('Назначение с историей фактического расхода нельзя удалить', 409)
    before = dump(row)
    row.archived_at, row.version = now(), row.version + 1
    event(db, user, pid, 'Снято назначение ресурса', row, before)
    return assignment_result(db, pid, selected, wid, user)

"""Project working-week and exception settings."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import Field, model_validator
from sqlalchemy import select

from .cpm import EVERY_DAY, WorkingCalendar
from .db import session
from .models import ProjectCalendar, ProjectResource, ResourceRole, Work, now
from .schedule_registry import frozen_graph_ids, lock_registry
from .schemas import Input
from .security import current, membership
from .services import dump, event, fail

router = APIRouter(prefix='/api/projects/{pid}/calendars', tags=['Календари'])
Minutes = Annotated[int, Field(ge=0, le=1440, strict=True)]


class ExceptionInput(Input):
    date: date
    minutes: Minutes


class CalendarInput(Input):
    name: str = Field(min_length=1, max_length=150)
    week_minutes: list[Minutes] = Field(min_length=7, max_length=7)
    exceptions: list[ExceptionInput] = Field(default_factory=list, max_length=1000)
    is_default: bool = False

    @model_validator(mode='after')
    def validate_days(self):
        if not any(self.week_minutes):
            raise ValueError('Укажите хотя бы один рабочий день недели')
        if len({item.date for item in self.exceptions}) != len(self.exceptions):
            raise ValueError('Даты исключений должны отличаться')
        return self


class CalendarEdit(CalendarInput):
    version: int = Field(ge=1)


class CalendarArchive(Input):
    version: int = Field(ge=1)
    reassign: bool = False
    replacement_id: str | None = Field(default=None, min_length=1, max_length=36)


def project_calendars(db, pid):
    return list(db.scalars(select(ProjectCalendar).where(ProjectCalendar.project_id == pid,
                ProjectCalendar.archived_at.is_(None)).order_by(ProjectCalendar.name)))


def working_calendar(row):
    if row is None:
        return EVERY_DAY
    return WorkingCalendar([day for day, minutes in enumerate(row.week_minutes) if minutes > 0],
        {date.fromisoformat(item['date']).toordinal(): item['minutes'] > 0 for item in row.exceptions})


def resolve_calendar(db, pid, cid):
    if cid is None:
        return None
    obj = db.scalar(select(ProjectCalendar).where(ProjectCalendar.id == cid, ProjectCalendar.project_id == pid,
                                                   ProjectCalendar.archived_at.is_(None)))
    if obj is None:
        fail('Календарь недоступен в этом проекте', 404)
    return obj


def default_calendar_id(db, pid):
    return db.scalar(select(ProjectCalendar.id).where(ProjectCalendar.project_id == pid,
                      ProjectCalendar.is_default.is_(True), ProjectCalendar.archived_at.is_(None)))


def check_calendar_name(db, pid, name, calendar_id=None):
    # Archived calendars retain their identity and references in the audit log.
    peers = db.scalars(select(ProjectCalendar).where(ProjectCalendar.project_id == pid))
    if any(item.id != calendar_id and item.name.casefold() == name.casefold() for item in peers):
        fail('Календарь с таким названием уже есть', 409)


def unset_previous_default(db, pid, user, calendar_id=None):
    old = resolve_calendar(db, pid, default_calendar_id(db, pid))
    if old is not None and old.id != calendar_id:
        before = dump(old)
        old.is_default, old.version = False, old.version + 1
        event(db, user, pid, 'Изменён календарь по умолчанию', old, before)


@router.get('')
def list_calendars(pid: str, db=Depends(session), user=Depends(current)):
    membership(db, user, pid)
    return [dump(row) for row in project_calendars(db, pid)]


@router.post('', status_code=201)
def create_calendar(pid: str, data: CalendarInput, db=Depends(session), user=Depends(current)):
    lock_registry(db, pid, user, ['ProjectAdmin'])
    check_calendar_name(db, pid, data.name)
    if data.is_default:
        unset_previous_default(db, pid, user)
    row = ProjectCalendar(project_id=pid, **data.model_dump(mode='json'))
    db.add(row)
    event(db, user, pid, 'Создан рабочий календарь', row)
    db.commit()
    return dump(row)


@router.patch('/{cid}')
def update_calendar(pid: str, cid: str, data: CalendarEdit, db=Depends(session), user=Depends(current)):
    lock_registry(db, pid, user, ['ProjectAdmin'])
    row = resolve_calendar(db, pid, cid)
    if row.version != data.version:
        fail('Календарь изменился. Обновите список', 409)
    check_calendar_name(db, pid, data.name, cid)
    if data.is_default:
        unset_previous_default(db, pid, user, cid)
    before = dump(row)
    for key, value in data.model_dump(mode='json', exclude={'version'}).items():
        setattr(row, key, value)
    row.version += 1
    event(db, user, pid, 'Изменён рабочий календарь', row, before)
    db.commit()
    return dump(row)


@router.post('/{cid}/archive')
def archive_calendar(pid: str, cid: str, data: CalendarArchive, db=Depends(session), user=Depends(current)):
    lock_registry(db, pid, user, ['ProjectAdmin'])
    row = resolve_calendar(db, pid, cid)
    if row.version != data.version:
        fail('Календарь изменился. Обновите список', 409)
    linked = [
        row for model in (Work, ProjectResource, ResourceRole)
        for row in db.scalars(select(model).where(model.project_id == pid, model.calendar_id == cid).with_for_update())
    ]
    if linked and not data.reassign:
        fail('Календарь используется. Укажите замену для работ, ресурсов и ролей', 409)
    if data.reassign:
        if data.replacement_id == cid:
            fail('Выберите другой календарь')
        frozen = set(db.scalars(frozen_graph_ids(pid)))
        if any(isinstance(item, Work) and item.graph_id in frozen for item in linked):
            fail('Календарь закреплён в базовом плане. Сначала открепите этот план', 409)
        resolve_calendar(db, pid, data.replacement_id)
        for item in linked:
            before = dump(item)
            item.calendar_id, item.version = data.replacement_id, item.version + 1
            event(db, user, pid, 'Назначен заменяющий календарь', item, before)
    before = dump(row)
    row.archived_at, row.is_default, row.version = now(), False, row.version + 1
    event(db, user, pid, 'Рабочий календарь перемещён в архив', row, before)
    db.commit()
    return dump(row)

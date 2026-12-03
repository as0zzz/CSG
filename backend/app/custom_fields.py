"""Project custom field groups, typed field definitions, and validated per-work values."""
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import delete, select

from .custom_field_validation import validate_field_value
from .db import session
from .models import CustomField, CustomFieldGroup, CustomFieldValue, Work, uid
from .schemas import Input
from .security import current, membership
from .services import event, fail

router = APIRouter(prefix='/api/projects/{pid}/custom-fields', tags=['Пользовательские поля'])

FIELD_TYPES = ('text', 'number', 'date', 'boolean', 'select')
FIELD_ADMIN_ROLES = ['Planner', 'ProjectAdmin']


class GroupInput(Input):
    name: str = Field(min_length=1, max_length=120)
    position: int = Field(default=0, ge=0, le=10000)


class FieldInput(Input):
    code: str = Field(min_length=1, max_length=64, pattern=r'^[A-Za-z0-9_.-]+$')
    name: str = Field(min_length=1, max_length=120)
    field_type: str = Field(pattern=r'^(text|number|date|boolean|select)$')
    group_id: str | None = None
    options: list[str] = Field(default_factory=list)
    required: bool = False
    position: int = Field(default=0, ge=0, le=10000)


class FieldValuesInput(Input):
    values: dict[str, Any] = Field(default_factory=dict)


def serialize_group(row: CustomFieldGroup) -> dict:
    return {'id': row.id, 'name': row.name, 'position': row.position}


def serialize_field(row: CustomField) -> dict:
    return {
        'id': row.id,
        'group_id': row.group_id,
        'code': row.code,
        'name': row.name,
        'field_type': row.field_type,
        'options': list(row.options or []),
        'required': row.required,
        'position': row.position,
    }


def load_project_custom_fields(db, pid: str) -> dict:
    groups = list(db.scalars(
        select(CustomFieldGroup).where(CustomFieldGroup.project_id == pid).order_by(CustomFieldGroup.position, CustomFieldGroup.name)
    ))
    fields = list(db.scalars(
        select(CustomField).where(CustomField.project_id == pid).order_by(CustomField.position, CustomField.name)
    ))
    raw_values = list(db.scalars(
        select(CustomFieldValue).where(CustomFieldValue.project_id == pid)
    ))
    values_by_work: dict[str, dict[str, Any]] = {}
    for item in raw_values:
        values_by_work.setdefault(item.work_id, {})[item.field_id] = item.value
    return {
        'groups': [serialize_group(g) for g in groups],
        'fields': [serialize_field(f) for f in fields],
        'values': values_by_work,
    }


@router.get('')
def list_custom_fields(pid: str, db=Depends(session), user=Depends(current)):
    membership(db, user, pid)
    return load_project_custom_fields(db, pid)


@router.post('/groups', status_code=201)
def create_group(pid: str, data: GroupInput, db=Depends(session), user=Depends(current)):
    membership(db, user, pid, FIELD_ADMIN_ROLES)
    if db.scalar(select(CustomFieldGroup).where(CustomFieldGroup.project_id == pid, CustomFieldGroup.name == data.name.strip())):
        fail('Группа с таким названием уже существует', 409)
    row = CustomFieldGroup(id=uid(), project_id=pid, name=data.name.strip(), position=data.position)
    db.add(row)
    db.flush()
    out = serialize_group(row)
    event(db, user, pid, 'Создана группа пользовательских полей', row, after=out)
    db.commit()
    return out


@router.patch('/groups/{gid}')
def update_group(pid: str, gid: str, data: GroupInput, db=Depends(session), user=Depends(current)):
    membership(db, user, pid, FIELD_ADMIN_ROLES)
    row = db.scalar(select(CustomFieldGroup).where(CustomFieldGroup.project_id == pid, CustomFieldGroup.id == gid))
    if row is None:
        fail('Группа не найдена', 404)
    conflict = db.scalar(select(CustomFieldGroup).where(
        CustomFieldGroup.project_id == pid, CustomFieldGroup.name == data.name.strip(), CustomFieldGroup.id != gid
    ))
    if conflict:
        fail('Группа с таким названием уже существует', 409)
    before = serialize_group(row)
    row.name = data.name.strip()
    row.position = data.position
    out = serialize_group(row)
    event(db, user, pid, 'Обновлена группа пользовательских полей', row, before=before, after=out)
    db.commit()
    return out


@router.delete('/groups/{gid}', status_code=204)
def delete_group(pid: str, gid: str, db=Depends(session), user=Depends(current)):
    membership(db, user, pid, FIELD_ADMIN_ROLES)
    row = db.scalar(select(CustomFieldGroup).where(CustomFieldGroup.project_id == pid, CustomFieldGroup.id == gid))
    if row is None:
        fail('Группа не найдена', 404)
    before = serialize_group(row)
    db.delete(row)
    event(db, user, pid, 'Удалена группа пользовательских полей', row, before=before)
    db.commit()


@router.post('/fields', status_code=201)
def create_field(pid: str, data: FieldInput, db=Depends(session), user=Depends(current)):
    membership(db, user, pid, FIELD_ADMIN_ROLES)
    if db.scalar(select(CustomField).where(CustomField.project_id == pid, CustomField.code == data.code)):
        fail('Поле с таким кодом уже существует', 409)
    if data.group_id is not None:
        if db.scalar(select(CustomFieldGroup).where(CustomFieldGroup.project_id == pid, CustomFieldGroup.id == data.group_id)) is None:
            fail('Указанная группа не найдена', 404)
    options = [opt.strip() for opt in data.options if opt.strip()]
    if data.field_type == 'select' and not options:
        fail('Для списочного поля необходимо указать варианты выбора', 422)
    row = CustomField(
        id=uid(),
        project_id=pid,
        group_id=data.group_id,
        code=data.code,
        name=data.name.strip(),
        field_type=data.field_type,
        options=options if data.field_type == 'select' else [],
        required=data.required,
        position=data.position,
    )
    db.add(row)
    db.flush()
    out = serialize_field(row)
    event(db, user, pid, 'Создано пользовательское поле', row, after=out)
    db.commit()
    return out


@router.patch('/fields/{fid}')
def update_field(pid: str, fid: str, data: FieldInput, db=Depends(session), user=Depends(current)):
    membership(db, user, pid, FIELD_ADMIN_ROLES)
    row = db.scalar(select(CustomField).where(CustomField.project_id == pid, CustomField.id == fid))
    if row is None:
        fail('Пользовательское поле не найдено', 404)
    if db.scalar(select(CustomField).where(CustomField.project_id == pid, CustomField.code == data.code, CustomField.id != fid)):
        fail('Поле с таким кодом уже существует', 409)
    if data.group_id is not None:
        if db.scalar(select(CustomFieldGroup).where(CustomFieldGroup.project_id == pid, CustomFieldGroup.id == data.group_id)) is None:
            fail('Указанная группа не найдена', 404)
    options = [opt.strip() for opt in data.options if opt.strip()]
    if data.field_type == 'select' and not options:
        fail('Для списочного поля необходимо указать варианты выбора', 422)
    before = serialize_field(row)
    row.code = data.code
    row.name = data.name.strip()
    row.group_id = data.group_id
    row.field_type = data.field_type
    row.options = options if data.field_type == 'select' else []
    row.required = data.required
    row.position = data.position
    out = serialize_field(row)
    event(db, user, pid, 'Обновлено пользовательское поле', row, before=before, after=out)
    db.commit()
    return out


@router.delete('/fields/{fid}', status_code=204)
def delete_field(pid: str, fid: str, db=Depends(session), user=Depends(current)):
    membership(db, user, pid, FIELD_ADMIN_ROLES)
    row = db.scalar(select(CustomField).where(CustomField.project_id == pid, CustomField.id == fid))
    if row is None:
        fail('Пользовательское поле не найдено', 404)
    before = serialize_field(row)
    db.execute(delete(CustomFieldValue).where(CustomFieldValue.field_id == fid))
    db.delete(row)
    event(db, user, pid, 'Удалено пользовательское поле', row, before=before)
    db.commit()


@router.put('/works/{wid}')
def set_work_custom_fields(pid: str, wid: str, data: FieldValuesInput, db=Depends(session), user=Depends(current)):
    membership(db, user, pid, ['Planner'])
    work = db.scalar(select(Work).where(Work.project_id == pid, Work.id == wid, Work.archived.is_(False)))
    if work is None:
        fail('Работа не найдена', 404)
    fields = {f.id: f for f in db.scalars(select(CustomField).where(CustomField.project_id == pid))}
    existing = {
        v.field_id: v
        for v in db.scalars(select(CustomFieldValue).where(CustomFieldValue.project_id == pid, CustomFieldValue.work_id == wid))
    }
    before = {fid: v.value for fid, v in existing.items()}
    for fid, raw_val in data.values.items():
        field = fields.get(fid)
        if field is None:
            fail('Пользовательское поле не найдено в проекте', 404)
        normalized = validate_field_value(field, raw_val)
        current_row = existing.get(fid)
        if normalized is None:
            if current_row is not None:
                db.delete(current_row)
                existing.pop(fid, None)
        elif current_row is None:
            row = CustomFieldValue(id=uid(), project_id=pid, field_id=fid, work_id=wid, value=normalized)
            db.add(row)
            existing[fid] = row
        else:
            current_row.value = normalized
    after = {fid: v.value for fid, v in existing.items()}
    event(db, user, pid, 'Обновлены значения пользовательских полей', work, before=before, after=after)
    db.commit()
    return {'work_id': wid, 'values': after}

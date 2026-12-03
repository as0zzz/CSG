"""Per-user saved table layouts (columns, widths, filters, grouping, sorting)."""
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select, update

from .db import session
from .models import UserLayout, now, uid
from .schemas import Input
from .security import current, membership
from .services import fail

router = APIRouter(prefix='/api/projects/{pid}/layouts', tags=['Пользовательские макеты'])


class LayoutInput(Input):
    name: str = Field(min_length=1, max_length=120)
    is_default: bool = False
    config: dict[str, Any] = Field(default_factory=dict)


def serialize_layout(row: UserLayout) -> dict:
    return {
        'id': row.id,
        'name': row.name,
        'is_default': row.is_default,
        'config': row.config or {},
        'updated_at': row.updated_at.isoformat(),
    }


@router.get('')
def list_layouts(pid: str, db=Depends(session), user=Depends(current)):
    membership(db, user, pid)
    rows = list(db.scalars(
        select(UserLayout)
        .where(UserLayout.project_id == pid, UserLayout.user_id == user.id)
        .order_by(UserLayout.is_default.desc(), UserLayout.name)
    ))
    return [serialize_layout(row) for row in rows]


@router.post('', status_code=201)
def create_layout(pid: str, data: LayoutInput, db=Depends(session), user=Depends(current)):
    membership(db, user, pid)
    name = data.name.strip()
    if db.scalar(select(UserLayout).where(UserLayout.project_id == pid, UserLayout.user_id == user.id, UserLayout.name == name)):
        fail('Макет с таким названием уже существует', 409)
    if data.is_default:
        db.execute(
            update(UserLayout)
            .where(UserLayout.project_id == pid, UserLayout.user_id == user.id)
            .values(is_default=False)
        )
    row = UserLayout(
        id=uid(),
        project_id=pid,
        user_id=user.id,
        name=name,
        is_default=data.is_default,
        config=data.config,
        updated_at=now(),
    )
    db.add(row)
    db.commit()
    return serialize_layout(row)


@router.patch('/{lid}')
def update_layout(pid: str, lid: str, data: LayoutInput, db=Depends(session), user=Depends(current)):
    membership(db, user, pid)
    row = db.scalar(select(UserLayout).where(
        UserLayout.project_id == pid, UserLayout.user_id == user.id, UserLayout.id == lid
    ))
    if row is None:
        fail('Макет не найден', 404)
    name = data.name.strip()
    if db.scalar(select(UserLayout).where(
        UserLayout.project_id == pid, UserLayout.user_id == user.id, UserLayout.name == name, UserLayout.id != lid
    )):
        fail('Макет с таким названием уже существует', 409)
    if data.is_default:
        db.execute(
            update(UserLayout)
            .where(UserLayout.project_id == pid, UserLayout.user_id == user.id, UserLayout.id != lid)
            .values(is_default=False)
        )
    row.name = name
    row.is_default = data.is_default
    row.config = data.config
    row.updated_at = now()
    db.commit()
    return serialize_layout(row)


@router.delete('/{lid}', status_code=204)
def delete_layout(pid: str, lid: str, db=Depends(session), user=Depends(current)):
    membership(db, user, pid)
    row = db.scalar(select(UserLayout).where(
        UserLayout.project_id == pid, UserLayout.user_id == user.id, UserLayout.id == lid
    ))
    if row is None:
        fail('Макет не найден', 404)
    db.delete(row)
    db.commit()

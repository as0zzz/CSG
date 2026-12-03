"""Project module registry and configuration."""
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends
from pydantic import Field, StrictBool, model_validator
from sqlalchemy import select

from .db import session
from .models import Project, ProjectModule
from .schemas import Input
from .security import current, membership
from .services import dump, event, fail

router = APIRouter(prefix='/api/projects/{pid}/modules', tags=['Модули проекта'])
MODULE_EDIT_ROLES = ('Planner', 'ProjectAdmin')
CATALOG = {
    'mod_ksg': ('Контрольно-сетевой график (КСГ)', 'ksg', True, True),
    'mod_blackbox': ('Чёрный ящик (Запись поведения)', 'telemetry', True, True),
    'mod_cv': ('Компьютерное зрение (CV)', 'cv', False, False),
    'mod_gnss': ('GNSS-трекинг техники', 'gnss', False, False),
    'mod_reports': ('Формирование отчётов', 'reports', False, False),
}
PROTOCOL_SCHEMES = {
    'REST': {'http', 'https'},
    'RTSP': {'rtsp', 'rtsps'},
    'WebSocket': {'ws', 'wss'},
    'MQTT': {'mqtt', 'mqtts'},
    'Webhook': {'http', 'https'},
}


class ModuleConfig(Input):
    source_mode: Literal['url', 'file', 'catalog']
    endpoint: str = Field(default='', max_length=1500)
    protocol: Literal['REST', 'RTSP', 'WebSocket', 'MQTT', 'Webhook'] = 'REST'
    file_name: str = Field(default='', max_length=200)

    @model_validator(mode='after')
    def validate_source(self):
        if self.source_mode in ('url', 'catalog') and not self.endpoint:
            raise ValueError('Укажите адрес подключения')
        if self.source_mode == 'file' and not self.file_name.lower().endswith('.json'):
            raise ValueError('Выберите манифест JSON')
        if self.endpoint:
            try:
                address = urlsplit(self.endpoint)
                address.port
            except ValueError as exc:
                raise ValueError('Некорректный адрес подключения') from exc
            if (address.scheme not in PROTOCOL_SCHEMES[self.protocol] or not address.hostname
                    or address.username is not None or any(char.isspace() for char in self.endpoint)):
                raise ValueError('Укажите адрес выбранного протокола без имени пользователя и пароля')
        return self


class ModuleInput(Input):
    name: str = Field(min_length=1, max_length=150)
    kind: Literal['cv', 'gnss', 'telemetry', 'reports', 'custom']
    description: str = Field(default='', max_length=500)
    config: ModuleConfig


class ModuleSetting(Input):
    enabled: StrictBool


def can_manage_modules(member):
    return bool(set(member.roles).intersection(MODULE_EDIT_ROLES))


def module_payload(module_id, name, kind, enabled, locked, description='', config=None):
    return {'id': module_id, 'name': name, 'kind': kind, 'enabled': enabled, 'locked': locked,
            'status': 'active' if locked else 'pending', 'description': description, 'config': config or {}}


def stored_payload(row, manage):
    description = row.description if manage else ''
    config = row.config if manage else None
    return module_payload(row.catalog_key or row.id, row.name, row.kind, row.enabled, False, description, config)


def modules_for(db, pid, member):
    rows = list(db.scalars(select(ProjectModule).where(ProjectModule.project_id == pid).order_by(ProjectModule.name)))
    overrides = {row.catalog_key: row for row in rows if row.catalog_key}
    manage = can_manage_modules(member)
    return [
        stored_payload(overrides[key], manage) if key in overrides else module_payload(key, *entry)
        for key, entry in CATALOG.items()
    ] + [stored_payload(row, manage) for row in rows if not row.catalog_key]


def lock_settings(db, pid, user):
    member = membership(db, user, pid, MODULE_EDIT_ROLES)
    db.scalar(select(Project.id).where(Project.id == pid).with_for_update(key_share=True))
    return member


@router.get('')
def list_modules(pid: str, db=Depends(session), user=Depends(current)):
    return modules_for(db, pid, membership(db, user, pid))


@router.post('', status_code=201)
def create_module(pid: str, data: ModuleInput, db=Depends(session), user=Depends(current)):
    member = lock_settings(db, pid, user)
    for existing in modules_for(db, pid, member):
        if existing['name'].casefold() == data.name.casefold():
            fail('Модуль с таким названием уже есть в проекте', 409)
    row = ProjectModule(project_id=pid, enabled=True, **data.model_dump())
    db.add(row)
    event(db, user, pid, 'Зарегистрирован модуль', row)
    response = stored_payload(row, True)
    db.commit()
    return response


@router.patch('/{mid}')
def update_module(pid: str, mid: str, data: ModuleSetting, db=Depends(session), user=Depends(current)):
    lock_settings(db, pid, user)
    if mid in CATALOG:
        name, kind, default_enabled, locked = CATALOG[mid]
        if locked:
            fail('Этот модуль входит в ядро проекта', 409)
        row = db.scalar(select(ProjectModule).where(ProjectModule.project_id == pid, ProjectModule.catalog_key == mid))
        if row is None:
            if default_enabled == data.enabled:
                return module_payload(mid, name, kind, default_enabled, locked)
            row = ProjectModule(project_id=pid, catalog_key=mid, name=name, kind=kind, enabled=data.enabled)
            db.add(row)
            event(db, user, pid, 'Изменено состояние модуля', row, {'enabled': default_enabled})
    else:
        row = db.scalar(select(ProjectModule).where(ProjectModule.id == mid, ProjectModule.project_id == pid))
        if row is None:
            fail('Модуль не найден в этом проекте', 404)
    if row.enabled != data.enabled:
        before = dump(row)
        row.enabled = data.enabled
        event(db, user, pid, 'Изменено состояние модуля', row, before)
    response = stored_payload(row, True)
    db.commit()
    return response

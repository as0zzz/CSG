from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import String, Date, DateTime, ForeignKey, JSON, Numeric, Boolean, Integer, UniqueConstraint, BigInteger, Identity, Index, CheckConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base


def uid():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc)


class Entity:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)


class User(Entity, Base):
    __tablename__ = 'users'
    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    password: Mapped[str]


class Project(Entity, Base):
    __tablename__ = 'projects'
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default='')
    start_date: Mapped[datetime] = mapped_column(Date)
    calculation_start: Mapped[datetime | None] = mapped_column(Date)
    end_date: Mapped[datetime] = mapped_column(Date)
    timezone: Mapped[str] = mapped_column(default='Europe/Moscow')
    archived: Mapped[bool] = mapped_column(default=False)
    demo_base_date: Mapped[datetime] = mapped_column(Date)


class Contractor(Entity, Base):
    __tablename__ = 'contractors'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    name: Mapped[str]


class Membership(Entity, Base):
    __tablename__ = 'memberships'
    __table_args__ = (UniqueConstraint('project_id', 'user_id'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    roles: Mapped[list] = mapped_column(JSON)
    contractor_id: Mapped[str | None] = mapped_column(ForeignKey('contractors.id'))


class Axis(Entity, Base):
    __tablename__ = 'axes'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    name: Mapped[str]
    path: Mapped[str]
    start_m: Mapped[int]
    end_m: Mapped[int]


class ScheduleGraph(Entity, Base):
    __tablename__ = 'schedule_graphs'
    __table_args__ = (UniqueConstraint('project_id', 'number'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    number: Mapped[int]
    name: Mapped[str]
    folder: Mapped[str] = mapped_column(default='')
    description: Mapped[str] = mapped_column(default='')
    start_date: Mapped[datetime] = mapped_column(Date)
    calculation_start: Mapped[datetime | None] = mapped_column(Date)
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(default=1)


class ProjectCalendar(Entity, Base):
    __tablename__ = 'project_calendars'
    __table_args__ = (
        UniqueConstraint('project_id', 'name'),
        Index('uq_project_default_calendar', 'project_id', unique=True,
              postgresql_where=text('is_default AND archived_at IS NULL')),
    )
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    name: Mapped[str]
    week_minutes: Mapped[list[int]] = mapped_column(JSON)
    exceptions: Mapped[list[dict]] = mapped_column(JSON, default=list)
    is_default: Mapped[bool] = mapped_column(default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(default=1)


class WbsNode(Entity, Base):
    __tablename__ = 'wbs_nodes'
    __table_args__ = (
        Index('ix_wbs_nodes_scope', 'project_id', 'graph_id', 'parent_id', 'position'),
        Index('uq_wbs_sibling_code', 'project_id', text("coalesce(graph_id, '')"),
              text("coalesce(parent_id, '')"), 'code', unique=True),
    )
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    graph_id: Mapped[str | None] = mapped_column(ForeignKey('schedule_graphs.id'))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('wbs_nodes.id'))
    code: Mapped[str]
    name: Mapped[str]
    position: Mapped[int]
    version: Mapped[int] = mapped_column(default=1)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Work(Entity, Base):
    __tablename__ = 'works'
    __table_args__ = (
        Index('uq_works_primary_graph_code', 'project_id', 'code', unique=True,
              postgresql_where=text('graph_id IS NULL')),
        UniqueConstraint('graph_id', 'code', name='uq_works_graph_code'),
    )
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    graph_id: Mapped[str | None] = mapped_column(ForeignKey('schedule_graphs.id'))
    lineage_id: Mapped[str | None] = mapped_column(String(36))
    wbs_id: Mapped[str | None] = mapped_column(ForeignKey('wbs_nodes.id'), index=True)
    calendar_id: Mapped[str | None] = mapped_column(ForeignKey('project_calendars.id'), index=True)
    planned_duration_days: Mapped[int | None]
    constraint_type: Mapped[str | None]
    constraint_date: Mapped[datetime | None] = mapped_column(Date)
    reference_actual: Mapped[float | None] = mapped_column(Numeric(14, 3))
    code: Mapped[str]
    title: Mapped[str]
    section: Mapped[str] = mapped_column(default='Основные работы')
    contractor_id: Mapped[str] = mapped_column(ForeignKey('contractors.id'))
    responsible_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    linear: Mapped[bool] = mapped_column(default=True)
    axis_id: Mapped[str | None] = mapped_column(ForeignKey('axes.id'))
    start_m: Mapped[int | None]
    end_m: Mapped[int | None]
    location: Mapped[str] = mapped_column(default='')
    start_date: Mapped[datetime] = mapped_column(Date)
    end_date: Mapped[datetime] = mapped_column(Date)
    actual_start: Mapped[datetime | None] = mapped_column(Date)
    actual_end: Mapped[datetime | None] = mapped_column(Date)
    unit: Mapped[str]
    planned: Mapped[float] = mapped_column(Numeric(14, 3))
    status: Mapped[str] = mapped_column(default='planned')
    version: Mapped[int] = mapped_column(default=1)
    archived: Mapped[bool] = mapped_column(default=False)


class Dependency(Entity, Base):
    __tablename__ = 'dependencies'
    __table_args__ = (UniqueConstraint('predecessor', 'successor'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    predecessor: Mapped[str] = mapped_column(ForeignKey('works.id'))
    successor: Mapped[str] = mapped_column(ForeignKey('works.id'))
    kind: Mapped[str] = mapped_column(String(2), default='FS', server_default='FS')
    lag_days: Mapped[int] = mapped_column(default=0, server_default='0')


class ResourceRole(Entity, Base):
    __tablename__ = 'resource_roles'
    __table_args__ = (UniqueConstraint('project_id', 'code'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('resource_roles.id'))
    calendar_id: Mapped[str | None] = mapped_column(ForeignKey('project_calendars.id'))
    code: Mapped[str]
    name: Mapped[str]
    rate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    intensity: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(default=1)


class ProjectResource(Entity, Base):
    __tablename__ = 'project_resources'
    __table_args__ = (UniqueConstraint('project_id', 'code'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('project_resources.id'))
    calendar_id: Mapped[str | None] = mapped_column(ForeignKey('project_calendars.id'))
    role_id: Mapped[str | None] = mapped_column(ForeignKey('resource_roles.id'))
    code: Mapped[str]
    name: Mapped[str]
    kind: Mapped[str]
    unit: Mapped[str]
    rate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    intensity: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    capacity: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(default=1)


class ResourceAssignment(Entity, Base):
    __tablename__ = 'resource_assignments'
    __table_args__ = (
        CheckConstraint('(resource_id IS NULL) <> (role_id IS NULL)', name='ck_assignment_one_target'),
        Index('uq_assignment_resource', 'work_id', 'resource_id', unique=True,
              postgresql_where=text('archived_at IS NULL AND resource_id IS NOT NULL')),
        Index('uq_assignment_role', 'work_id', 'role_id', unique=True,
              postgresql_where=text('archived_at IS NULL AND role_id IS NOT NULL')),
    )
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), index=True)
    resource_id: Mapped[str | None] = mapped_column(ForeignKey('project_resources.id'), index=True)
    role_id: Mapped[str | None] = mapped_column(ForeignKey('resource_roles.id'), index=True)
    unit: Mapped[str]
    unit_rate: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    intensity: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    planned_qty: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    actual_qty: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=Decimal(0))
    remaining_qty: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(default=1)


class ResourceUsage(Entity, Base):
    __tablename__ = 'resource_usage'
    __table_args__ = (Index('ix_resource_usage_assignment_date', 'assignment_id', 'used_on'),)
    assignment_id: Mapped[str] = mapped_column(ForeignKey('resource_assignments.id'))
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    used_on: Mapped[datetime] = mapped_column(Date)
    delta: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    rate_at_entry: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ScheduleBaseline(Entity, Base):
    __tablename__ = 'schedule_baselines'
    __table_args__ = (
        CheckConstraint('slot IS NULL OR slot BETWEEN 1 AND 3', name='ck_baseline_slot'),
        Index('uq_baseline_active_slot', 'project_id', text("coalesce(graph_id, '')"), 'slot',
              unique=True, postgresql_where=text('ended_at IS NULL AND slot IS NOT NULL')),
        Index('uq_baseline_frozen_graph', 'frozen_graph_id',
              unique=True, postgresql_where=text('ended_at IS NULL')),
    )
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    graph_id: Mapped[str | None] = mapped_column(ForeignKey('schedule_graphs.id'))
    frozen_graph_id: Mapped[str] = mapped_column(ForeignKey('schedule_graphs.id'))
    source_name: Mapped[str]
    name: Mapped[str]
    slot: Mapped[int | None]
    snapshot: Mapped[dict] = mapped_column(JSON)
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(default=1)


class ScheduleRevision(Entity, Base):
    __tablename__ = 'schedule_revisions'
    __table_args__ = (Index('ix_schedule_revision_scope', 'project_id', 'graph_id', 'ordinal'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    graph_id: Mapped[str | None] = mapped_column(ForeignKey('schedule_graphs.id'))
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    ordinal: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    label: Mapped[str]
    action: Mapped[str]
    fingerprint: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)


class Equipment(Entity, Base):
    __tablename__ = 'equipment'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    contractor_id: Mapped[str] = mapped_column(ForeignKey('contractors.id'))
    name: Mapped[str]
    inventory: Mapped[str]
    axis_id: Mapped[str] = mapped_column(ForeignKey('axes.id'))
    sim_state: Mapped[str] = mapped_column(default='stopped')
    sim_step: Mapped[int] = mapped_column(default=0)


class Camera(Entity, Base):
    __tablename__ = 'cameras'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    equipment_id: Mapped[str] = mapped_column(ForeignKey('equipment.id'))
    name: Mapped[str]
    available: Mapped[bool] = mapped_column(default=True)


class Point(Entity, Base):
    __tablename__ = 'points'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    equipment_id: Mapped[str] = mapped_column(ForeignKey('equipment.id'))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    latitude: Mapped[float]
    longitude: Mapped[float]
    offset_m: Mapped[int]
    source: Mapped[str] = mapped_column(default='simulated')


class Media(Entity, Base):
    __tablename__ = 'media'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    camera_id: Mapped[str | None] = mapped_column(ForeignKey('cameras.id'))
    name: Mapped[str]
    content_type: Mapped[str]
    size: Mapped[int]
    key: Mapped[str] = mapped_column(unique=True)
    checksum: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration: Mapped[float | None]
    source: Mapped[str] = mapped_column(default='uploaded')
    contractor_visible: Mapped[bool] = mapped_column(default=False)
    archived: Mapped[bool] = mapped_column(default=False)


class Inspection(Entity, Base):
    __tablename__ = 'inspections'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'))
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    start_m: Mapped[int | None]
    end_m: Mapped[int | None]
    outcome: Mapped[str]
    reason: Mapped[str] = mapped_column(default='')
    comment: Mapped[str] = mapped_column(default='')
    proposed: Mapped[float] = mapped_column(Numeric(14, 3), default=0)
    materials: Mapped[list] = mapped_column(JSON, default=list)
    previous_id: Mapped[str | None] = mapped_column(ForeignKey('inspections.id'))


class Progress(Entity, Base):
    __tablename__ = 'progress'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'))
    inspection_id: Mapped[str | None] = mapped_column(ForeignKey('inspections.id'), unique=True)
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    delta: Mapped[float] = mapped_column(Numeric(14, 3))
    reason: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Remark(Entity, Base):
    __tablename__ = 'remarks'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'))
    inspection_id: Mapped[str | None] = mapped_column(ForeignKey('inspections.id'))
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    responsible_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    start_m: Mapped[int | None]
    end_m: Mapped[int | None]
    title: Mapped[str]
    due_date: Mapped[datetime] = mapped_column(Date)
    status: Mapped[str] = mapped_column(default='open')
    replies: Mapped[list] = mapped_column(JSON, default=list)


class Audit(Entity, Base):
    __tablename__ = 'audit'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str]
    entity_id: Mapped[str]
    entity_type: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(default='')
    inspection_id: Mapped[str | None]


class ProjectModule(Entity, Base):
    __tablename__ = 'project_modules'
    __table_args__ = (
        UniqueConstraint('project_id', 'catalog_key'),
        UniqueConstraint('project_id', 'name'),
    )
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    catalog_key: Mapped[str | None]
    name: Mapped[str]
    kind: Mapped[str]
    enabled: Mapped[bool]
    description: Mapped[str] = mapped_column(default='')
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class AlertOccurrence(Base):
    __tablename__ = 'alert_occurrences'
    __table_args__ = (
        Index('ix_alert_occurrences_project_history', 'project_id', 'id'),
        Index('uq_alert_occurrences_active', 'project_id', 'alert_id', unique=True,
              postgresql_where=text('resolved_at IS NULL')),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    graph_id: Mapped[str | None] = mapped_column(ForeignKey('schedule_graphs.id'))
    alert_id: Mapped[str] = mapped_column(String(64))
    task_id: Mapped[str] = mapped_column(String(36))
    related_task_id: Mapped[str | None] = mapped_column(String(36))
    level: Mapped[str]
    message: Mapped[str]
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TraceSession(Entity, Base):
    __tablename__ = 'trace_sessions'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    graph_id: Mapped[str | None] = mapped_column(ForeignKey('schedule_graphs.id'))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    label: Mapped[str] = mapped_column(default='Рабочая сессия')
    mode: Mapped[str] = mapped_column(default='human')
    initial_state: Mapped[dict] = mapped_column(JSON)
    initial_view: Mapped[dict] = mapped_column(JSON, default=dict)


class TraceEvent(Entity, Base):
    __tablename__ = 'trace_events'
    __table_args__ = (Index('ix_trace_session_order', 'session_id', 'ordinal'),)
    ordinal: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    session_id: Mapped[str] = mapped_column(ForeignKey('trace_sessions.id'))
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    client_seq: Mapped[int | None]
    action_id: Mapped[str | None]
    origin: Mapped[str]
    kind: Mapped[str]
    client_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    observation: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)


class CustomFieldGroup(Entity, Base):
    __tablename__ = 'custom_field_groups'
    __table_args__ = (UniqueConstraint('project_id', 'name'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    name: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(default=0)


class CustomField(Entity, Base):
    __tablename__ = 'custom_fields'
    __table_args__ = (UniqueConstraint('project_id', 'code'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    group_id: Mapped[str | None] = mapped_column(ForeignKey('custom_field_groups.id', ondelete='SET NULL'))
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(120))
    field_type: Mapped[str] = mapped_column(String(24))
    options: Mapped[list] = mapped_column(JSON, default=list)
    required: Mapped[bool] = mapped_column(default=False)
    position: Mapped[int] = mapped_column(default=0)


class CustomFieldValue(Entity, Base):
    __tablename__ = 'custom_field_values'
    __table_args__ = (UniqueConstraint('field_id', 'work_id'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    field_id: Mapped[str] = mapped_column(ForeignKey('custom_fields.id', ondelete='CASCADE'), index=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id', ondelete='CASCADE'), index=True)
    value: Mapped[dict | str | int | float | bool | None] = mapped_column(JSON)


class UserLayout(Entity, Base):
    __tablename__ = 'user_layouts'
    __table_args__ = (UniqueConstraint('project_id', 'user_id', 'name'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    name: Mapped[str] = mapped_column(String(120))
    is_default: Mapped[bool] = mapped_column(default=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

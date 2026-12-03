"""Extend the scheduling contract with calendars, constraints and typed links."""
import sqlalchemy as sa
from alembic import op
from app.models import ProjectCalendar

revision = '007'
down_revision = '006'


def upgrade():
    bind = op.get_bind()
    ProjectCalendar.__table__.create(bind=bind, checkfirst=True)
    inspector = sa.inspect(bind)
    for table in ('projects', 'schedule_graphs'):
        if 'calculation_start' not in {column['name'] for column in inspector.get_columns(table)}:
            op.add_column(table, sa.Column('calculation_start', sa.Date))
    if 'calendar_id' not in {column['name'] for column in inspector.get_columns('works')}:
        op.add_column('works', sa.Column('calendar_id', sa.String(36), sa.ForeignKey('project_calendars.id')))
        op.create_index('ix_works_calendar_id', 'works', ['calendar_id'])
        op.add_column('works', sa.Column('planned_duration_days', sa.Integer))
        op.add_column('works', sa.Column('constraint_type', sa.String))
        op.add_column('works', sa.Column('constraint_date', sa.Date))
    if 'kind' not in {column['name'] for column in inspector.get_columns('dependencies')}:
        op.add_column('dependencies', sa.Column('kind', sa.String(2), nullable=False, server_default='FS'))
        op.add_column('dependencies', sa.Column('lag_days', sa.Integer, nullable=False, server_default='0'))


def downgrade():
    if op.get_bind().scalar(sa.text("""
        SELECT EXISTS (SELECT 1 FROM project_calendars)
            OR EXISTS (SELECT 1 FROM dependencies WHERE kind <> 'FS' OR lag_days <> 0)
            OR EXISTS (SELECT 1 FROM works WHERE planned_duration_days = 0 OR constraint_type IS NOT NULL)
            OR EXISTS (SELECT 1 FROM projects WHERE calculation_start IS NOT NULL)
            OR EXISTS (SELECT 1 FROM schedule_graphs WHERE calculation_start IS NOT NULL)
    """)):
        raise RuntimeError('Downgrading would discard saved calendars, constraints or CPM data.')
    op.drop_column('dependencies', 'lag_days')
    op.drop_column('dependencies', 'kind')
    for column in ('constraint_date', 'constraint_type', 'planned_duration_days'):
        op.drop_column('works', column)
    op.drop_index('ix_works_calendar_id', table_name='works')
    op.drop_column('works', 'calendar_id')
    op.drop_column('schedule_graphs', 'calculation_start')
    op.drop_column('projects', 'calculation_start')
    op.drop_table('project_calendars')

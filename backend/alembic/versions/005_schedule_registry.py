"""Separate alternative graphs from works in the primary construction graph."""
import sqlalchemy as sa
from alembic import op
from app.models import ScheduleGraph

revision = '005'
down_revision = '004'


def upgrade():
    bind = op.get_bind()
    ScheduleGraph.__table__.create(bind=bind, checkfirst=True)
    inspector = sa.inspect(bind)
    if 'graph_id' not in {column['name'] for column in inspector.get_columns('works')}:
        op.add_column('works', sa.Column('graph_id', sa.String(36), sa.ForeignKey('schedule_graphs.id')))
        op.add_column('works', sa.Column('reference_actual', sa.Numeric(14, 3)))
        for constraint in inspector.get_unique_constraints('works'):
            if constraint['column_names'] == ['project_id', 'code']:
                op.drop_constraint(constraint['name'], 'works', type_='unique')
        op.create_index('uq_works_primary_graph_code', 'works', ['project_id', 'code'],
                        unique=True, postgresql_where=sa.text('graph_id IS NULL'))
        op.create_unique_constraint('uq_works_graph_code', 'works', ['graph_id', 'code'])
    if 'graph_id' not in {column['name'] for column in inspector.get_columns('trace_sessions')}:
        op.add_column('trace_sessions', sa.Column('graph_id', sa.String(36), sa.ForeignKey('schedule_graphs.id')))
    if 'graph_id' not in {column['name'] for column in inspector.get_columns('alert_occurrences')}:
        op.add_column('alert_occurrences', sa.Column('graph_id', sa.String(36), sa.ForeignKey('schedule_graphs.id')))


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT EXISTS (SELECT 1 FROM schedule_graphs)')):
        raise RuntimeError('Downgrading would discard schedule versions. Export them before downgrading.')
    op.drop_column('alert_occurrences', 'graph_id')
    op.drop_column('trace_sessions', 'graph_id')
    op.drop_constraint('uq_works_graph_code', 'works', type_='unique')
    op.drop_index('uq_works_primary_graph_code', table_name='works')
    op.drop_column('works', 'reference_actual')
    op.drop_column('works', 'graph_id')
    op.create_unique_constraint('works_project_id_code_key', 'works', ['project_id', 'code'])
    ScheduleGraph.__table__.drop(bind=op.get_bind(), checkfirst=True)

"""Persist WBS nodes and work assignments per graph."""
import sqlalchemy as sa
from alembic import op
from app.models import WbsNode

revision = '006'
down_revision = '005'


def upgrade():
    bind = op.get_bind()
    WbsNode.__table__.create(bind=bind, checkfirst=True)
    if 'wbs_id' not in {column['name'] for column in sa.inspect(bind).get_columns('works')}:
        op.add_column('works', sa.Column('wbs_id', sa.String(36), sa.ForeignKey('wbs_nodes.id')))
        op.create_index('ix_works_wbs_id', 'works', ['wbs_id'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT EXISTS (SELECT 1 FROM wbs_nodes)')):
        raise RuntimeError('Downgrading would discard the saved work breakdown structure.')
    op.drop_index('ix_works_wbs_id', table_name='works')
    op.drop_column('works', 'wbs_id')
    op.drop_table('wbs_nodes')

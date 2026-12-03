"""Persist frozen planning baselines and logical work identity."""
import sqlalchemy as sa
from alembic import op
from app.models import ScheduleBaseline

revision = '009'
down_revision = '008'


def upgrade():
    bind = op.get_bind()
    if 'lineage_id' not in {column['name'] for column in sa.inspect(bind).get_columns('works')}:
        op.add_column('works', sa.Column('lineage_id', sa.String(36)))
    ScheduleBaseline.__table__.create(bind=bind, checkfirst=True)


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text('SELECT EXISTS (SELECT 1 FROM schedule_baselines)')):
        raise RuntimeError('Downgrading would discard saved schedule baselines.')
    ScheduleBaseline.__table__.drop(bind=bind, checkfirst=True)
    op.drop_column('works', 'lineage_id')

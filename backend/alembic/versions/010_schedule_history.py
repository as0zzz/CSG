"""Store immutable versions of a schedule and its planning context."""
import sqlalchemy as sa
from alembic import op
from app.models import ScheduleRevision

revision = '010'
down_revision = '009'


def upgrade():
    ScheduleRevision.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text('SELECT EXISTS (SELECT 1 FROM schedule_revisions)')):
        raise RuntimeError('Downgrading would discard saved schedule versions.')
    ScheduleRevision.__table__.drop(bind=bind, checkfirst=True)

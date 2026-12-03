"""Persist resource roles, resources, work assignments and dated usage."""
import sqlalchemy as sa
from alembic import op
from app.models import ProjectResource, ResourceAssignment, ResourceRole, ResourceUsage

revision = '008'
down_revision = '007'

TABLES = tuple(model.__table__ for model in (ResourceRole, ProjectResource, ResourceAssignment, ResourceUsage))


def upgrade():
    bind = op.get_bind()
    for table in TABLES:
        table.create(bind=bind, checkfirst=True)


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text('SELECT EXISTS (SELECT 1 FROM resource_roles) OR EXISTS (SELECT 1 FROM project_resources)')):
        raise RuntimeError('Downgrading would discard the saved resources, assignments and usage.')
    for table in reversed(TABLES):
        table.drop(bind=bind, checkfirst=True)

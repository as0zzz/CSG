"""Persist configured modules and project-specific catalog settings."""
from alembic import op
from app.models import ProjectModule

revision = '004'
down_revision = '003'


def upgrade():
    ProjectModule.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    ProjectModule.__table__.drop(bind=op.get_bind(), checkfirst=True)

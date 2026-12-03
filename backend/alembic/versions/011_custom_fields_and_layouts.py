"""Add custom fields, field groups, field values, and per-user UI layouts."""
from alembic import op
from app.models import CustomField, CustomFieldGroup, CustomFieldValue, UserLayout

revision = '011'
down_revision = '010'


def upgrade():
    bind = op.get_bind()
    CustomFieldGroup.__table__.create(bind=bind, checkfirst=True)
    CustomField.__table__.create(bind=bind, checkfirst=True)
    CustomFieldValue.__table__.create(bind=bind, checkfirst=True)
    UserLayout.__table__.create(bind=bind, checkfirst=True)


def downgrade():
    bind = op.get_bind()
    UserLayout.__table__.drop(bind=bind, checkfirst=True)
    CustomFieldValue.__table__.drop(bind=bind, checkfirst=True)
    CustomField.__table__.drop(bind=bind, checkfirst=True)
    CustomFieldGroup.__table__.drop(bind=bind, checkfirst=True)

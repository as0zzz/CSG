"""Store alert occurrences across schedule checks."""
from alembic import op
import sqlalchemy as sa

revision = '003'
down_revision = '002'


def upgrade():
    if sa.inspect(op.get_bind()).has_table('alert_occurrences'):
        return
    op.create_table(
        'alert_occurrences',
        sa.Column('id', sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('alert_id', sa.String(64), nullable=False),
        sa.Column('task_id', sa.String(36), nullable=False),
        sa.Column('related_task_id', sa.String(36)),
        sa.Column('level', sa.String, nullable=False),
        sa.Column('message', sa.String, nullable=False),
        sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('resolved_at', sa.DateTime(timezone=True)),
    )
    op.create_index('ix_alert_occurrences_project_history', 'alert_occurrences', ['project_id', 'id'])
    op.create_index('uq_alert_occurrences_active', 'alert_occurrences', ['project_id', 'alert_id'],
                    unique=True, postgresql_where=sa.text('resolved_at IS NULL'))


def downgrade():
    op.drop_table('alert_occurrences')

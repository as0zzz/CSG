"""Add behavioral sessions and append-only events without changing existing works."""
from alembic import op
import sqlalchemy as sa

revision = '002'
down_revision = '001'


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table('trace_sessions'):
        op.create_table(
            'trace_sessions',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
            sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('label', sa.String, nullable=False),
            sa.Column('mode', sa.String, nullable=False),
            sa.Column('initial_state', sa.JSON, nullable=False),
            sa.Column('initial_view', sa.JSON, nullable=False),
        )
        op.create_index('ix_trace_sessions_project_id', 'trace_sessions', ['project_id'])
    if not inspector.has_table('trace_events'):
        op.create_table(
            'trace_events',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('ordinal', sa.BigInteger, sa.Identity(), unique=True),
            sa.Column('session_id', sa.String(36), sa.ForeignKey('trace_sessions.id'), nullable=False),
            sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
            sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
            sa.Column('client_seq', sa.Integer),
            sa.Column('action_id', sa.String),
            sa.Column('origin', sa.String, nullable=False),
            sa.Column('kind', sa.String, nullable=False),
            sa.Column('client_at', sa.DateTime(timezone=True)),
            sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('payload', sa.JSON, nullable=False),
            sa.Column('observation', sa.JSON, nullable=False),
            sa.Column('result', sa.JSON, nullable=False),
            sa.Column('before', sa.JSON),
            sa.Column('after', sa.JSON),
        )
        op.create_index('ix_trace_session_order', 'trace_events', ['session_id', 'ordinal'])


def downgrade():
    op.drop_table('trace_events')
    op.drop_table('trace_sessions')

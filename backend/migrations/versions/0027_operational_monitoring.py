"""Record worker heartbeats for deep health and queue monitoring."""
from alembic import op
import sqlalchemy as sa

revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'worker_heartbeats',
        sa.Column('worker_id', sa.String(length=120), primary_key=True),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('version', sa.String(length=80), nullable=True),
    )
    op.create_index('ix_worker_heartbeats_last_seen_at', 'worker_heartbeats', ['last_seen_at'])


def downgrade():
    op.drop_index('ix_worker_heartbeats_last_seen_at', table_name='worker_heartbeats')
    op.drop_table('worker_heartbeats')

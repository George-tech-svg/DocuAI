"""Store section-scoped help interactions and feedback."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'help_interactions',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('help_id', sa.String(length=100), nullable=False),
        sa.Column('language', sa.String(length=2), nullable=False),
        sa.Column('question_text', sa.Text(), nullable=True),
        sa.Column('helpful', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.CheckConstraint("language IN ('en','sw')", name='ck_help_interactions_language'),
    )
    op.create_index('ix_help_interactions_user_id', 'help_interactions', ['user_id'])
    op.create_index('ix_help_interactions_created_at', 'help_interactions', ['created_at'])
    op.create_index('ix_help_interactions_user_created', 'help_interactions', ['user_id', 'created_at'])


def downgrade():
    op.drop_index('ix_help_interactions_user_created', table_name='help_interactions')
    op.drop_index('ix_help_interactions_created_at', table_name='help_interactions')
    op.drop_index('ix_help_interactions_user_id', table_name='help_interactions')
    op.drop_table('help_interactions')

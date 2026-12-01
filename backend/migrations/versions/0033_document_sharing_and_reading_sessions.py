"""Add consent-based document sharing and synchronized reading sessions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'conversations',
        sa.Column('library_document_id', postgresql.UUID(as_uuid=True),
                  sa.ForeignKey('library_documents.id', ondelete='SET NULL'), nullable=True),
    )
    op.create_index('ix_conversations_library_document_id', 'conversations', ['library_document_id'])
    op.create_table(
        'document_shares',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False),
        sa.Column('owner_user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('recipient_user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('recipient_knowledge_base_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('knowledge_bases.id', ondelete='SET NULL'), nullable=True),
        sa.Column('status', sa.String(24), server_default='pending', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('document_id', 'recipient_user_id', name='uq_document_share_recipient'),
    )
    op.create_index('ix_document_shares_document_id', 'document_shares', ['document_id'])
    op.create_index('ix_document_shares_owner_user_id', 'document_shares', ['owner_user_id'])
    op.create_index('ix_document_shares_recipient_user_id', 'document_shares', ['recipient_user_id'])
    op.create_index('ix_document_shares_recipient_status', 'document_shares', ['recipient_user_id', 'status'])
    op.create_index('ix_document_shares_owner_status', 'document_shares', ['owner_user_id', 'status'])
    op.create_index(
        'ix_document_shares_recipient_knowledge_base_id',
        'document_shares',
        ['recipient_knowledge_base_id'],
    )
    op.create_table(
        'document_reading_sessions',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_by_user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('page_number', sa.Integer(), server_default='1', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('document_id', name='uq_document_reading_session_document'),
        sa.CheckConstraint('page_number >= 1', name='ck_document_reading_session_page_positive'),
    )
    op.create_index('ix_document_reading_sessions_document_id', 'document_reading_sessions', ['document_id'])
    op.create_index('ix_document_reading_sessions_created_by_user_id', 'document_reading_sessions', ['created_by_user_id'])
    op.create_index('ix_document_reading_sessions_expires_at', 'document_reading_sessions', ['expires_at'])
    op.create_index('ix_document_reading_sessions_active', 'document_reading_sessions', ['document_id', 'expires_at'])


def downgrade():
    op.drop_table('document_reading_sessions')
    op.drop_table('document_shares')
    op.drop_index('ix_conversations_library_document_id', table_name='conversations')
    op.drop_column('conversations', 'library_document_id')

"""Digest, inbound email, document suggestions, API keys, webhooks and usage."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('notification_preferences', sa.Column('digest_frequency', sa.String(12), nullable=False, server_default='off'))
    op.add_column('notification_preferences', sa.Column('digest_channel', sa.String(12), nullable=False, server_default='email'))
    op.create_check_constraint('ck_notification_preferences_digest_frequency','notification_preferences',"digest_frequency IN ('off','daily','weekly')")
    op.create_check_constraint('ck_notification_preferences_digest_channel','notification_preferences',"digest_channel IN ('email','whatsapp','in_app')")
    op.add_column('knowledge_bases', sa.Column('auto_file_enabled', sa.Boolean(), nullable=False, server_default=sa.false()))
    for col in ('documents','questions','ocr_pages','messages'):
        op.add_column('organizations', sa.Column(f'{col}_monthly_limit', sa.Integer(), nullable=True))
    op.create_table('notification_digests',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id',ondelete='CASCADE'), nullable=False),
        sa.Column('period_key', sa.String(80), nullable=False), sa.Column('channel',sa.String(12),nullable=False),
        sa.Column('content',sa.Text(),nullable=False), sa.Column('status',sa.String(16),nullable=False,server_default='queued'),
        sa.Column('attempts',sa.Integer(),nullable=False,server_default='0'),sa.Column('next_attempt_at',sa.DateTime(timezone=True)),
        sa.Column('sent_at',sa.DateTime(timezone=True)), sa.Column('error',sa.Text()),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.UniqueConstraint('user_id','period_key',name='uq_notification_digest_user_period'))
    op.create_index('ix_notification_digests_user_created','notification_digests',['user_id','created_at'])
    op.create_index('ix_notification_digests_status_next','notification_digests',['status','next_attempt_at'])
    op.create_table('library_watch_rules',
        sa.Column('id',postgresql.UUID(as_uuid=True),primary_key=True),
        sa.Column('user_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('users.id',ondelete='CASCADE'),nullable=False),
        sa.Column('organization_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('organizations.id',ondelete='CASCADE')),
        sa.Column('knowledge_base_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('knowledge_bases.id',ondelete='CASCADE')),
        sa.Column('collection_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('library_collections.id',ondelete='CASCADE'),nullable=False),
        sa.Column('tags',postgresql.JSONB(astext_type=sa.Text()),nullable=False,server_default='[]'),
        sa.Column('active',sa.Boolean(),nullable=False,server_default=sa.true()),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.UniqueConstraint('user_id','knowledge_base_id','collection_id',name='uq_library_watch_rule'))
    op.create_index('ix_library_watch_rules_collection_active','library_watch_rules',['collection_id','active'])
    op.create_index('ix_library_watch_rules_user_id','library_watch_rules',['user_id'])
    op.create_index('ix_library_watch_rules_organization_id','library_watch_rules',['organization_id'])
    op.create_index('ix_library_watch_rules_knowledge_base_id','library_watch_rules',['knowledge_base_id'])
    op.create_index('uq_library_watch_rule_global','library_watch_rules',['user_id','collection_id'],unique=True,postgresql_where=sa.text('knowledge_base_id IS NULL'))
    op.create_table('document_suggestions',
        sa.Column('id',postgresql.UUID(as_uuid=True),primary_key=True),
        sa.Column('document_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('documents.id',ondelete='CASCADE'),nullable=False,unique=True),
        sa.Column('suggested_type',sa.String(32),nullable=False),
        sa.Column('target_knowledge_base_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('knowledge_bases.id',ondelete='SET NULL')),
        sa.Column('confidence',sa.Float(),nullable=False,server_default='0'), sa.Column('reason',sa.Text()),
        sa.Column('status',sa.String(16),nullable=False,server_default='suggested'),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column('reviewed_at',sa.DateTime(timezone=True)))
    op.create_index('ix_document_suggestions_status','document_suggestions',['status'])
    op.create_table('inbound_email_addresses',
        sa.Column('id',postgresql.UUID(as_uuid=True),primary_key=True),
        sa.Column('user_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('users.id',ondelete='CASCADE')),
        sa.Column('organization_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('organizations.id',ondelete='CASCADE')),
        sa.Column('knowledge_base_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('knowledge_bases.id',ondelete='CASCADE'),nullable=False),
        sa.Column('address',sa.String(254),nullable=False,unique=True),
        sa.Column('allowed_senders',postgresql.JSONB(astext_type=sa.Text()),nullable=False,server_default='[]'),
        sa.Column('active',sa.Boolean(),nullable=False,server_default=sa.true()),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index('ix_inbound_email_addresses_user_id','inbound_email_addresses',['user_id'])
    op.create_index('ix_inbound_email_addresses_organization_id','inbound_email_addresses',['organization_id'])
    op.create_index('ix_inbound_email_addresses_knowledge_base_id','inbound_email_addresses',['knowledge_base_id'])
    op.create_table('inbound_email_messages',
        sa.Column('id',postgresql.UUID(as_uuid=True),primary_key=True),
        sa.Column('address_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('inbound_email_addresses.id',ondelete='CASCADE'),nullable=False),
        sa.Column('provider_message_id',sa.String(200),nullable=False,unique=True), sa.Column('sender',sa.String(254),nullable=False),
        sa.Column('sender_verified',sa.Boolean(),nullable=False,server_default=sa.false()),
        sa.Column('subject',sa.String(500)), sa.Column('attachments',postgresql.JSONB(astext_type=sa.Text()),nullable=False,server_default='[]'),
        sa.Column('status',sa.String(20),nullable=False,server_default='queued'),sa.Column('error',sa.Text()),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index('ix_inbound_email_messages_address_created','inbound_email_messages',['address_id','created_at'])
    op.create_table('integration_api_keys',
        sa.Column('id',postgresql.UUID(as_uuid=True),primary_key=True),
        sa.Column('user_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('users.id',ondelete='CASCADE'),nullable=False),
        sa.Column('organization_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('organizations.id',ondelete='CASCADE')),
        sa.Column('name',sa.String(100),nullable=False),sa.Column('prefix',sa.String(16),nullable=False),
        sa.Column('token_hash',sa.String(64),nullable=False,unique=True),sa.Column('last_used_at',sa.DateTime(timezone=True)),
        sa.Column('revoked_at',sa.DateTime(timezone=True)),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index('ix_integration_api_keys_user_id','integration_api_keys',['user_id'])
    op.create_index('ix_integration_api_keys_organization_id','integration_api_keys',['organization_id'])
    op.create_table('webhook_endpoints',
        sa.Column('id',postgresql.UUID(as_uuid=True),primary_key=True),
        sa.Column('user_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('users.id',ondelete='CASCADE'),nullable=False),
        sa.Column('organization_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('organizations.id',ondelete='CASCADE')),
        sa.Column('url',sa.Text(),nullable=False),sa.Column('secret',sa.String(80),nullable=False),
        sa.Column('events',postgresql.JSONB(astext_type=sa.Text()),nullable=False,server_default='[]'),
        sa.Column('active',sa.Boolean(),nullable=False,server_default=sa.true()),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index('ix_webhook_endpoints_user_id','webhook_endpoints',['user_id'])
    op.create_index('ix_webhook_endpoints_organization_id','webhook_endpoints',['organization_id'])
    op.create_table('webhook_deliveries',
        sa.Column('id',postgresql.UUID(as_uuid=True),primary_key=True),
        sa.Column('endpoint_id',postgresql.UUID(as_uuid=True),sa.ForeignKey('webhook_endpoints.id',ondelete='CASCADE'),nullable=False),
        sa.Column('event_type',sa.String(80),nullable=False),sa.Column('payload',postgresql.JSONB(astext_type=sa.Text()),nullable=False),
        sa.Column('status',sa.String(16),nullable=False,server_default='queued'),sa.Column('attempts',sa.Integer(),nullable=False,server_default='0'),
        sa.Column('http_status',sa.Integer()),sa.Column('last_error',sa.Text()),sa.Column('next_attempt_at',sa.DateTime(timezone=True)),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),sa.Column('delivered_at',sa.DateTime(timezone=True)))
    op.create_index('ix_webhook_deliveries_endpoint_created','webhook_deliveries',['endpoint_id','created_at'])
    op.create_index('ix_webhook_deliveries_status_next','webhook_deliveries',['status','next_attempt_at'])

def downgrade():
    for table,indexes in (
        ('webhook_deliveries',['ix_webhook_deliveries_status_next','ix_webhook_deliveries_endpoint_created']),
        ('webhook_endpoints',['ix_webhook_endpoints_organization_id','ix_webhook_endpoints_user_id']),
        ('integration_api_keys',['ix_integration_api_keys_organization_id','ix_integration_api_keys_user_id']),
        ('inbound_email_messages',['ix_inbound_email_messages_address_created']),
        ('inbound_email_addresses',['ix_inbound_email_addresses_knowledge_base_id','ix_inbound_email_addresses_organization_id','ix_inbound_email_addresses_user_id']),
        ('document_suggestions',['ix_document_suggestions_status']),
        ('library_watch_rules',['uq_library_watch_rule_global','ix_library_watch_rules_knowledge_base_id','ix_library_watch_rules_organization_id','ix_library_watch_rules_user_id','ix_library_watch_rules_collection_active']),
        ('notification_digests',['ix_notification_digests_status_next','ix_notification_digests_user_created']),
    ):
        for index in indexes: op.drop_index(index,table_name=table)
        op.drop_table(table)
    for col in ('messages','ocr_pages','questions','documents'): op.drop_column('organizations',f'{col}_monthly_limit')
    op.drop_column('knowledge_bases','auto_file_enabled')
    op.drop_constraint('ck_notification_preferences_digest_channel','notification_preferences',type_='check')
    op.drop_constraint('ck_notification_preferences_digest_frequency','notification_preferences',type_='check')
    op.drop_column('notification_preferences','digest_channel')
    op.drop_column('notification_preferences','digest_frequency')

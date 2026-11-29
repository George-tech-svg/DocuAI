"""Plan entitlements, usage cost ledger, grace periods and institution invoices."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('subscription_plans', sa.Column('entitlements', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'))
    op.add_column('subscriptions', sa.Column('grace_until', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_subscriptions_grace_until', 'subscriptions', ['grace_until'])
    op.execute("""UPDATE subscription_plans SET entitlements = jsonb_build_object(
        'limits', jsonb_build_object('documents',10000,'storage_mb',100000,'questions',100000,
            'ocr_pages',100000,'whatsapp_messages',100000,'seats',5000,'teacher_seats',5000,
            'student_seats',50000,'concurrent_jobs',5,'requests_per_minute',60),
        'features', jsonb_build_object('library',true,'kra_reader',true,'tender_checker',true,
            'cbc_planner',true,'exam_generator',true,'contract_review',true)
    ) WHERE entitlements = '{}'::jsonb""")
    op.create_table('usage_events',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('event_type', sa.String(40), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('estimated_cost_kes', sa.Float(), nullable=False, server_default='0'),
        sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    for col in ('user_id', 'organization_id', 'event_type', 'created_at'):
        op.create_index(f'ix_usage_events_{col}', 'usage_events', [col])
    op.create_table('institution_invoices',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('plan_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('subscription_plans.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('subscription_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('subscriptions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('invoice_number', sa.String(40), nullable=False, unique=True),
        sa.Column('amount_kes', sa.Integer(), nullable=False),
        sa.Column('payment_method', sa.String(20), nullable=False, server_default='bank'),
        sa.Column('status', sa.String(20), nullable=False, server_default='issued'),
        sa.Column('description', sa.Text(), nullable=False, server_default=''),
        sa.Column('recorded_by_user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('paid_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_institution_invoices_organization_id', 'institution_invoices', ['organization_id'])
    op.create_index('ix_institution_invoices_subscription_id', 'institution_invoices', ['subscription_id'])
    op.create_index('ix_institution_invoices_plan_id', 'institution_invoices', ['plan_id'])
    op.create_index('ix_institution_invoices_invoice_number', 'institution_invoices', ['invoice_number'])
    op.create_index('ix_institution_invoices_status', 'institution_invoices', ['status'])
    op.create_index('ix_institution_invoices_created_at', 'institution_invoices', ['created_at'])


def downgrade():
    op.drop_table('institution_invoices')
    op.drop_table('usage_events')
    op.drop_index('ix_subscriptions_grace_until', table_name='subscriptions')
    op.drop_column('subscriptions', 'grace_until')
    op.drop_column('subscription_plans', 'entitlements')

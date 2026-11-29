"""Translation and summarisation runs with glossary terms."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""UPDATE subscription_plans SET entitlements = jsonb_set(
        jsonb_set(COALESCE(entitlements, '{}'::jsonb), '{features,language_tools}', 'true'::jsonb, true),
        '{limits,language_pages}', '1000'::jsonb, true) WHERE plan_type <> 'free'""")
    op.create_table(
        'translation_runs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=True),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('documents.id', ondelete='CASCADE'), nullable=True),
        sa.Column('mode', sa.String(16), nullable=False),
        sa.Column('simplify', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('notify_whatsapp', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('source_lang', sa.String(8), nullable=False),
        sa.Column('target_lang', sa.String(8), nullable=False),
        sa.Column('detail_level', sa.String(16), nullable=False),
        sa.Column('page_from', sa.Integer(), nullable=True),
        sa.Column('page_to', sa.Integer(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='queued'),
        sa.Column('progress', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('result_text', sa.Text(), nullable=True),
        sa.Column('result_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('source_text', sa.Text(), nullable=True),
        sa.Column('content_hash', sa.String(64), nullable=False),
        sa.Column('cache_key', sa.String(64), nullable=False),
        sa.Column('model', sa.String(100), nullable=True),
        sa.Column('number_warnings', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='[]'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.CheckConstraint("mode IN ('translate','summarise','both')", name='ck_translation_runs_mode'),
        sa.CheckConstraint("status IN ('queued','running','done','failed')", name='ck_translation_runs_status'),
    )
    op.create_index('ix_translation_runs_user_id', 'translation_runs', ['user_id'])
    op.create_index('ix_translation_runs_organization_id', 'translation_runs', ['organization_id'])
    op.create_index('ix_translation_runs_document_id', 'translation_runs', ['document_id'])
    op.create_index('ix_translation_runs_status', 'translation_runs', ['status'])
    op.create_index('ix_translation_runs_content_hash', 'translation_runs', ['content_hash'])
    op.create_index('ix_translation_runs_cache_key', 'translation_runs', ['cache_key'], unique=True)
    op.create_index('ix_translation_runs_created_at', 'translation_runs', ['created_at'])
    op.create_index('ix_translation_runs_user_created', 'translation_runs', ['user_id','created_at'])
    op.create_index('ix_translation_runs_cache', 'translation_runs', ['user_id','content_hash','source_lang','target_lang','mode','detail_level','page_from','page_to'])
    op.create_table(
        'language_glossary',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('en', sa.String(240), nullable=False),
        sa.Column('sw', sa.String(240), nullable=False),
        sa.Column('domain', sa.String(40), nullable=False, server_default='general'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_language_glossary_domain', 'language_glossary', ['domain'])
    op.execute("INSERT INTO language_glossary (id,en,sw,domain,notes) VALUES "
                "(gen_random_uuid(),'','', 'tax','Placeholder for approved tax terminology'),"
                "(gen_random_uuid(),'','', 'legal','Placeholder for approved legal terminology'),"
                "(gen_random_uuid(),'','', 'school','Placeholder for approved school terminology'),"
                "(gen_random_uuid(),'','', 'business','Placeholder for approved business terminology')")


def downgrade():
    op.drop_table('language_glossary')
    op.drop_table('translation_runs')

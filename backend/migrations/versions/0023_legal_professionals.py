"""Legal library metadata, matter privacy, legal tools, and case access logs."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint('ck_knowledge_bases_kind', 'knowledge_bases', type_='check')
    op.create_check_constraint('ck_knowledge_bases_kind', 'knowledge_bases',
        "kind IN ('standard','company_vault','matter')")
    op.add_column('knowledge_bases', sa.Column('client_name', sa.String(200)))
    op.add_column('knowledge_bases', sa.Column('matter_number', sa.String(120)))
    op.add_column('knowledge_bases', sa.Column('matter_status', sa.String(30), nullable=False, server_default='open'))
    op.add_column('knowledge_bases', sa.Column('matter_ai_disabled', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index('uq_legal_matter_org_number','knowledge_bases',['organization_id','matter_number'],unique=True,postgresql_where=sa.text("kind = 'matter' AND matter_number IS NOT NULL"))

    op.drop_constraint('ck_library_collection_category', 'library_collections', type_='check')
    op.create_check_constraint('ck_library_collection_category', 'library_collections',
        "category IN ('tax','employment','procurement','companies','data-protection','education','courts','curriculum','judgments')")
    for name, column in (
        ('case_name', sa.String(400)), ('case_citation', sa.String(300)), ('court', sa.String(200)),
        ('judgment_date', sa.DateTime(timezone=True)), ('judges', postgresql.JSONB(astext_type=sa.Text())),
        ('parties', postgresql.JSONB(astext_type=sa.Text())), ('case_number', sa.String(180)),
    ):
        op.add_column('library_documents', sa.Column(name, column, nullable=True))
    op.create_index('ix_library_documents_case_citation','library_documents',['case_citation'])
    op.create_index('ix_library_documents_court','library_documents',['court'])
    op.create_index('ix_library_documents_judgment_date','library_documents',['judgment_date'])
    op.add_column('library_chunks', sa.Column('paragraph_number', sa.String(80), nullable=True))
    op.create_index('ix_library_chunks_paragraph_number', 'library_chunks', ['paragraph_number'])

    op.create_table('matter_members',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('knowledge_base_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('knowledge_bases.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('role', sa.String(20), nullable=False, server_default='member'),
        sa.Column('assigned_by_user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('knowledge_base_id','user_id',name='uq_matter_member'))
    op.create_index('ix_matter_members_knowledge_base_id','matter_members',['knowledge_base_id'])
    op.create_index('ix_matter_members_user_id','matter_members',['user_id'])

    op.create_table('matter_access_logs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('knowledge_base_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('knowledge_bases.id', ondelete='CASCADE'), nullable=False),
        sa.Column('actor_user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('action', sa.String(50), nullable=False),
        sa.Column('resource_type', sa.String(50)), sa.Column('resource_id', sa.String(80)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_matter_access_logs_knowledge_base_id','matter_access_logs',['knowledge_base_id'])
    op.create_index('ix_matter_access_logs_actor_user_id','matter_access_logs',['actor_user_id'])
    op.create_index('ix_matter_access_logs_action','matter_access_logs',['action'])
    op.create_index('ix_matter_access_logs_created_at','matter_access_logs',['created_at'])

    op.create_table('legal_playbooks',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('clauses', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='[]'),
        sa.Column('created_by_user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('organization_id','name',name='uq_legal_playbook_org_name'))
    op.create_index('ix_legal_playbooks_organization_id','legal_playbooks',['organization_id'])

    op.create_table('legal_tool_runs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='SET NULL')),
        sa.Column('matter_knowledge_base_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('knowledge_bases.id', ondelete='CASCADE')),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('documents.id', ondelete='SET NULL')),
        sa.Column('playbook_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('legal_playbooks.id', ondelete='SET NULL')),
        sa.Column('tool_type', sa.String(30), nullable=False),
        sa.Column('input_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('output_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('sources_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("tool_type IN ('research','contract_review','citation_check')", name='ck_legal_tool_runs_type'))
    for column in ('user_id','organization_id','matter_knowledge_base_id','document_id','playbook_id','tool_type','created_at'):
        op.create_index(f'ix_legal_tool_runs_{column}','legal_tool_runs',[column])


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM knowledge_bases WHERE kind = 'matter')")).scalar():
        raise RuntimeError('Cannot downgrade while legal matter folders exist; export or migrate those matters first.')
    if bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM library_collections WHERE category = 'judgments')")).scalar():
        raise RuntimeError('Cannot downgrade while judgments collections exist; migrate or remove them first.')
    for column in ('created_at','tool_type','playbook_id','document_id','matter_knowledge_base_id','organization_id','user_id'):
        op.drop_index(f'ix_legal_tool_runs_{column}',table_name='legal_tool_runs')
    op.drop_table('legal_tool_runs')
    op.drop_index('ix_legal_playbooks_organization_id',table_name='legal_playbooks')
    op.drop_table('legal_playbooks')
    for index in ('ix_matter_access_logs_created_at','ix_matter_access_logs_action','ix_matter_access_logs_actor_user_id','ix_matter_access_logs_knowledge_base_id'):
        op.drop_index(index,table_name='matter_access_logs')
    op.drop_table('matter_access_logs')
    op.drop_index('ix_matter_members_user_id',table_name='matter_members')
    op.drop_index('ix_matter_members_knowledge_base_id',table_name='matter_members')
    op.drop_table('matter_members')
    op.drop_index('ix_library_chunks_paragraph_number',table_name='library_chunks')
    op.drop_column('library_chunks','paragraph_number')
    op.drop_index('ix_library_documents_judgment_date',table_name='library_documents')
    op.drop_index('ix_library_documents_court',table_name='library_documents')
    op.drop_index('ix_library_documents_case_citation',table_name='library_documents')
    for column in ('case_number','parties','judges','judgment_date','court','case_citation','case_name'):
        op.drop_column('library_documents',column)
    op.drop_constraint('ck_library_collection_category','library_collections',type_='check')
    op.create_check_constraint('ck_library_collection_category','library_collections',
        "category IN ('tax','employment','procurement','companies','data-protection','education','courts','curriculum')")
    op.drop_index('uq_legal_matter_org_number',table_name='knowledge_bases')
    op.drop_constraint('ck_knowledge_bases_kind','knowledge_bases',type_='check')
    op.create_check_constraint('ck_knowledge_bases_kind','knowledge_bases',"kind IN ('standard','company_vault')")
    op.drop_column('knowledge_bases','matter_ai_disabled')
    op.drop_column('knowledge_bases','matter_status')
    op.drop_column('knowledge_bases','matter_number')
    op.drop_column('knowledge_bases','client_name')

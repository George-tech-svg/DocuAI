"""Add curriculum, school tools, student rosters, and school seat controls."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint('ck_library_collection_category', 'library_collections', type_='check')
    op.create_check_constraint('ck_library_collection_category', 'library_collections',
        "category IN ('tax','employment','procurement','companies','data-protection','education','courts','curriculum')")
    op.add_column('library_documents', sa.Column('curriculum_tags', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'))
    op.add_column('library_chunks', sa.Column('curriculum_tags', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'))
    op.create_index('ix_library_documents_curriculum_tags','library_documents',['curriculum_tags'],postgresql_using='gin')
    op.add_column('subscription_plans', sa.Column('plan_type', sa.String(20), nullable=False, server_default='individual'))
    op.create_check_constraint('ck_subscription_plans_type', 'subscription_plans', "plan_type IN ('individual','organization','school')")
    op.add_column('subscriptions', sa.Column('teacher_seat_limit', sa.Integer(), nullable=True))
    op.add_column('subscriptions', sa.Column('student_seat_limit', sa.Integer(), nullable=True))
    op.create_check_constraint('ck_subscriptions_teacher_seats', 'subscriptions', 'teacher_seat_limit IS NULL OR teacher_seat_limit > 0')
    op.create_check_constraint('ck_subscriptions_student_seats', 'subscriptions', 'student_seat_limit IS NULL OR student_seat_limit > 0')
    op.add_column('organizations', sa.Column('student_removal_date', sa.DateTime(timezone=True), nullable=True))

    op.create_table('school_tool_runs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='CASCADE')),
        sa.Column('tool_type', sa.String(32), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='suggested'),
        sa.Column('input_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('output_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('sources_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('parent_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('school_tool_runs.id', ondelete='CASCADE')),
        sa.Column('version_number', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("tool_type IN ('cbc_plan','exam','study_summary','flashcards','quiz','class_message')", name='ck_school_tool_runs_type'),
        sa.CheckConstraint("status IN ('suggested','confirmed','draft')", name='ck_school_tool_runs_status'),
        sa.CheckConstraint('version_number > 0', name='ck_school_tool_runs_version'))
    op.create_index('ix_school_tool_runs_user_id', 'school_tool_runs', ['user_id'])
    op.create_index('ix_school_tool_runs_organization_id', 'school_tool_runs', ['organization_id'])
    op.create_index('ix_school_tool_runs_tool_type', 'school_tool_runs', ['tool_type'])
    op.create_index('ix_school_tool_runs_parent_id', 'school_tool_runs', ['parent_id'])
    op.create_index('ix_school_tool_runs_owner_created', 'school_tool_runs', ['user_id','created_at'])
    op.create_index('ix_school_tool_runs_parent_version', 'school_tool_runs', ['parent_id','version_number'])

    op.create_table('school_quiz_attempts',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('run_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('school_tool_runs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='CASCADE')),
        sa.Column('answers_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='{}'),
        sa.Column('score', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('weak_topics', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default='[]'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index('ix_school_quiz_attempts_run_id', 'school_quiz_attempts', ['run_id'])
    op.create_index('ix_school_quiz_attempts_user_id', 'school_quiz_attempts', ['user_id'])
    op.create_index('ix_school_quiz_attempts_organization_id', 'school_quiz_attempts', ['organization_id'])

    op.create_table('school_student_roster',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('organization_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('organizations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('email', sa.String(255), nullable=False),
        sa.Column('full_name', sa.String(150), nullable=False),
        sa.Column('class_name', sa.String(120), nullable=False),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('status', sa.String(20), nullable=False, server_default='invited'),
        sa.Column('guardian_authorization_confirmed', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('authorization_confirmed_at', sa.DateTime(timezone=True)),
        sa.Column('remove_at', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('organization_id','email',name='uq_school_roster_org_email'),
        sa.CheckConstraint("status IN ('invited','active','removed')",name='ck_school_roster_status'))
    op.create_index('ix_school_student_roster_organization_id','school_student_roster',['organization_id'])
    op.create_index('ix_school_student_roster_email','school_student_roster',['email'])
    op.create_index('ix_school_student_roster_class_name','school_student_roster',['class_name'])
    op.create_index('ix_school_student_roster_user_id','school_student_roster',['user_id'])
    op.create_index('ix_school_student_roster_status','school_student_roster',['status'])
    op.create_index('ix_school_student_roster_remove_at','school_student_roster',['remove_at'])


def downgrade():
    for table, indexes in (
        ('school_student_roster', ['ix_school_student_roster_remove_at','ix_school_student_roster_status','ix_school_student_roster_user_id','ix_school_student_roster_class_name','ix_school_student_roster_email','ix_school_student_roster_organization_id']),
        ('school_quiz_attempts', ['ix_school_quiz_attempts_organization_id','ix_school_quiz_attempts_user_id','ix_school_quiz_attempts_run_id']),
        ('school_tool_runs', ['ix_school_tool_runs_parent_version','ix_school_tool_runs_owner_created','ix_school_tool_runs_parent_id','ix_school_tool_runs_tool_type','ix_school_tool_runs_organization_id','ix_school_tool_runs_user_id']),
    ):
        for index in indexes: op.drop_index(index, table_name=table)
        op.drop_table(table)
    op.drop_column('organizations','student_removal_date')
    op.drop_constraint('ck_subscriptions_student_seats','subscriptions',type_='check')
    op.drop_constraint('ck_subscriptions_teacher_seats','subscriptions',type_='check')
    op.drop_column('subscriptions','student_seat_limit')
    op.drop_column('subscriptions','teacher_seat_limit')
    op.drop_constraint('ck_subscription_plans_type','subscription_plans',type_='check')
    op.drop_column('subscription_plans','plan_type')
    op.drop_column('library_chunks','curriculum_tags')
    op.drop_index('ix_library_documents_curriculum_tags',table_name='library_documents')
    op.drop_column('library_documents','curriculum_tags')
    op.drop_constraint('ck_library_collection_category','library_collections',type_='check')
    op.create_check_constraint('ck_library_collection_category','library_collections',
        "category IN ('tax','employment','procurement','companies','data-protection','education','courts')")

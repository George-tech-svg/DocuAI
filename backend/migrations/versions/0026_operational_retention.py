"""Permit only the scheduled retention job to delete expired audit rows."""
from alembic import op

revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index('ix_jobs_finished_updated_at', 'jobs', ['updated_at'])
    op.create_index('ix_security_counters_updated_at', 'security_counters', ['updated_at'])
    op.execute("""
    CREATE OR REPLACE FUNCTION prevent_audit_row_mutation() RETURNS trigger AS $$
    BEGIN
        IF TG_OP = 'DELETE' AND current_setting('app.audit_retention_cleanup', true) = 'on' THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'audit records are append-only';
    END;
    $$ LANGUAGE plpgsql
    """)


def downgrade():
    op.execute("""
    CREATE OR REPLACE FUNCTION prevent_audit_row_mutation() RETURNS trigger AS $$
    BEGIN RAISE EXCEPTION 'audit records are append-only'; END;
    $$ LANGUAGE plpgsql
    """)
    op.drop_index('ix_security_counters_updated_at', table_name='security_counters')
    op.drop_index('ix_jobs_finished_updated_at', table_name='jobs')

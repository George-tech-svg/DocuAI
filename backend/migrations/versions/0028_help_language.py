"""Remember the selected help language for each account."""
from alembic import op
import sqlalchemy as sa

revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('help_language', sa.String(length=2), nullable=False, server_default='en'))
    op.create_check_constraint('ck_users_help_language', 'users', "help_language IN ('en','sw')")


def downgrade():
    op.drop_constraint('ck_users_help_language', 'users', type_='check')
    op.drop_column('users', 'help_language')

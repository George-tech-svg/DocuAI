"""Allow document owners to grant shared reading control."""
from alembic import op
import sqlalchemy as sa

revision = '0035'
down_revision = '0034'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'document_shares',
        sa.Column('can_control_reading', sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade():
    op.drop_column('document_shares', 'can_control_reading')

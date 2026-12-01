"""Add an empty collection for the official Kenyan Constitution edition."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0034'
down_revision = '0033'
branch_labels = None
depends_on = None

COLLECTION_ID = '34000000-0000-4000-8000-000000000001'


def upgrade():
    op.get_bind().execute(
        sa.text(
            'INSERT INTO library_collections (id, slug, name, description, category) '
            'VALUES (:id, :slug, :name, :description, :category) '
            'ON CONFLICT (slug) DO NOTHING'
        ).bindparams(sa.bindparam('id', type_=postgresql.UUID(as_uuid=False))),
        {
            'id': COLLECTION_ID,
            'slug': 'constitution',
            'name': 'Kenyan Constitution',
            'description': 'Official editions of the Constitution of Kenya. Add an authorized source file before using comparisons.',
            'category': 'courts',
        },
    )


def downgrade():
    op.get_bind().execute(
        sa.text(
            'DELETE FROM library_collections WHERE id = :id '
            'AND NOT EXISTS (SELECT 1 FROM library_documents WHERE collection_id = :id) '
            'AND NOT EXISTS (SELECT 1 FROM conversations WHERE library_collection_id = :id) '
            'AND NOT EXISTS (SELECT 1 FROM library_watch_rules WHERE collection_id = :id)'
        ).bindparams(sa.bindparam('id', type_=postgresql.UUID(as_uuid=False))),
        {'id': COLLECTION_ID},
    )

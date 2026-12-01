"""Add the standard groups shown in the shared library."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None

COLLECTIONS = [
    ('32000000-0000-4000-8000-000000000001', 'tax', 'Tax', 'Tax laws and official guidance.', 'tax'),
    ('32000000-0000-4000-8000-000000000002', 'employment', 'Work and jobs', 'Employment laws and official guidance.', 'employment'),
    ('32000000-0000-4000-8000-000000000003', 'procurement', 'Buying and tenders', 'Public buying rules and tender guidance.', 'procurement'),
    ('32000000-0000-4000-8000-000000000004', 'companies', 'Companies', 'Company laws and official guidance.', 'companies'),
    ('32000000-0000-4000-8000-000000000005', 'data-protection', 'Privacy and data', 'Data protection laws and official guidance.', 'data-protection'),
    ('32000000-0000-4000-8000-000000000006', 'education', 'Education', 'Education laws and official guidance.', 'education'),
    ('32000000-0000-4000-8000-000000000007', 'curriculum', 'School curriculum', 'Official school curriculum documents.', 'curriculum'),
    ('32000000-0000-4000-8000-000000000008', 'courts', 'Courts', 'Official court information and documents.', 'courts'),
    ('32000000-0000-4000-8000-000000000009', 'judgments', 'Court cases', 'Court judgments and case documents.', 'judgments'),
]


def upgrade():
    insert = sa.text(
        'INSERT INTO library_collections (id, slug, name, description, category) '
        'VALUES (:id, :slug, :name, :description, :category) '
        'ON CONFLICT (slug) DO NOTHING'
    ).bindparams(sa.bindparam('id', type_=postgresql.UUID(as_uuid=False)))
    bind = op.get_bind()
    for collection_id, slug, name, description, category in COLLECTIONS:
        bind.execute(insert, {
            'id': collection_id, 'slug': slug, 'name': name,
            'description': description, 'category': category,
        })


def downgrade():
    # Keep any group that has documents. An admin can remove unused groups manually.
    bind = op.get_bind()
    for collection_id, _, _, _, _ in COLLECTIONS:
        bind.execute(sa.text(
            'DELETE FROM library_collections WHERE id = :id '
            'AND NOT EXISTS (SELECT 1 FROM library_documents WHERE collection_id = :id) '
            'AND NOT EXISTS (SELECT 1 FROM conversations WHERE library_collection_id = :id) '
            'AND NOT EXISTS (SELECT 1 FROM library_watch_rules WHERE collection_id = :id)'
        ).bindparams(sa.bindparam('id', type_=postgresql.UUID(as_uuid=False))), {'id': collection_id})

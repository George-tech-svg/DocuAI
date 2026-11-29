"""Create bilingual versioned policy pages and extend acceptance records."""
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None

POLICIES = [
    ('terms-of-service','Terms of Service','Masharti ya Huduma','basics',0,'all',True,'Rules for using DocuMind, accounts, content, plans, and contact details.','Masharti ya akaunti, maudhui, mipango na matumizi ya DocuMind.'),
    ('privacy-policy','Privacy Policy','Sera ya Faragha','basics',1,'all',True,'What account, document, chat, phone, and payment data is used and why.','Data ya akaunti, hati, gumzo, simu na malipo na sababu za matumizi.'),
    ('cookies-local-storage','Cookies and Local Storage','Cookies na Hifadhi ya Kivinjari','basics',2,'all',False,'The cookies and browser settings DocuMind stores.','Cookies na mipangilio ambayo DocuMind huhifadhi kwenye kivinjari.'),
    ('acceptable-use','Acceptable Use Policy','Sera ya Matumizi Yanayokubalika','using',0,'all',False,'Simple rules for safe, lawful use of files, APIs, and WhatsApp.','Kanuni za kutumia faili, API na WhatsApp kwa usalama na sheria.'),
    ('ai-accuracy','AI and Accuracy Notice','Taarifa ya AI na Usahihi','using',1,'all',False,'AI can make mistakes; check sources and original documents.','AI inaweza kukosea; kagua vyanzo na hati asili.'),
    ('billing-refunds','Billing, Refund and Cancellation Terms','Masharti ya Malipo, Marejesho na Kughairi','using',2,'all',False,'Plans, M-Pesa payments, expiry, cancellation, and refunds.','Mipango, M-Pesa, kuisha, kughairi na marejesho.'),
    ('whatsapp-messaging','WhatsApp and Messaging Terms','Masharti ya WhatsApp na Ujumbe','using',3,'whatsapp',True,'How to opt in or out and what WhatsApp messages may contain.','Jinsi ya kuruhusu au kusimamisha WhatsApp na maudhui ya ujumbe.'),
    ('data-rights-deletion','Data Rights and Deletion Guide','Mwongozo wa Haki za Data na Ufutaji','data',0,'all',False,'How to export your information or request file and account deletion.','Jinsi ya kupakua taarifa au kuomba kufuta faili na akaunti.'),
    ('data-processing-providers','Data Processing and Providers','Uchakataji wa Data na Watoa Huduma','data',1,'all',False,'Providers, the work they do, and details that still need checking.','Watoa huduma, kazi zao na maelezo yanayohitaji uthibitisho.'),
    ('security','Security Statement','Taarifa ya Usalama','data',2,'all',False,'Security steps and how to report a concern.','Hatua za usalama na jinsi ya kuripoti tatizo.'),
    ('children-schools','Children and Schools Terms','Masharti ya Watoto na Shule','special',0,'school',True,'School and guardian responsibilities for learner information.','Wajibu wa shule na walezi kuhusu taarifa za wanafunzi.'),
    ('professional-users','Professional Users Addendum','Nyongeza ya Watumiaji wa Kitaaluma','special',1,'professional',True,'Confidentiality and review duties for professional users.','Wajibu wa usiri na ukaguzi kwa wataalamu.'),
    ('organization-admin','Organization Administrator Terms','Masharti ya Wasimamizi wa Mashirika','special',2,'organization_admin',True,'Access, invitations, and data duties for organization admins.','Ufikiaji, mialiko na wajibu wa data kwa wasimamizi.'),
    ('library-content','Library and Content Notice','Taarifa ya Maktaba na Maudhui','more',0,'all',False,'Library sources, rights, version labels, and reporting errors.','Vyanzo vya maktaba, haki, matoleo na kuripoti makosa.'),
    ('complaints-contact','Complaints and Contact','Malalamiko na Mawasiliano','more',1,'all',False,'How to contact DocuMind or raise a data concern.','Jinsi ya kuwasiliana na DocuMind au kuripoti suala la data.'),
]


def upgrade():
    op.drop_constraint('ck_privacy_consents_policy', 'privacy_consents', type_='check')
    op.alter_column('privacy_consents', 'policy', existing_type=sa.String(length=30), type_=sa.String(length=80), existing_nullable=False)
    op.add_column('privacy_consents', sa.Column('ip_hash', sa.String(length=64), nullable=True))
    op.create_table(
        'policy_documents',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('slug', sa.String(80), nullable=False),
        sa.Column('title_en', sa.String(180), nullable=False),
        sa.Column('title_sw', sa.String(180), nullable=False),
        sa.Column('body_en', sa.Text(), nullable=False),
        sa.Column('body_sw', sa.Text(), nullable=False),
        sa.Column('summary_en', sa.String(500), nullable=False),
        sa.Column('summary_sw', sa.String(500), nullable=False),
        sa.Column('version', sa.String(40), nullable=False),
        sa.Column('effective_from', sa.DateTime(timezone=True), nullable=False),
        sa.Column('is_current', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('requires_acceptance', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('applies_to', sa.String(32), nullable=False, server_default='all'),
        sa.Column('category', sa.String(32), nullable=False, server_default='basics'),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('change_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('slug', 'version', name='uq_policy_documents_slug_version'),
        sa.CheckConstraint("applies_to IN ('all','school','professional','organization_admin','whatsapp')", name='ck_policy_documents_applies_to'),
    )
    op.create_index('ix_policy_documents_slug', 'policy_documents', ['slug'])
    op.create_index('ix_policy_documents_current_order', 'policy_documents', ['is_current','category','sort_order'])
    op.create_index('uq_policy_documents_slug_current', 'policy_documents', ['slug'], unique=True, postgresql_where=sa.text('is_current'))

    root = Path(__file__).resolve().parents[2] / 'policies'
    bind = op.get_bind()
    table = sa.table('policy_documents',
        sa.column('id', postgresql.UUID(as_uuid=True)), sa.column('slug', sa.String),
        sa.column('title_en', sa.String), sa.column('title_sw', sa.String),
        sa.column('body_en', sa.Text), sa.column('body_sw', sa.Text),
        sa.column('summary_en', sa.String), sa.column('summary_sw', sa.String),
        sa.column('version', sa.String), sa.column('effective_from', sa.DateTime(timezone=True)),
        sa.column('is_current', sa.Boolean), sa.column('requires_acceptance', sa.Boolean),
        sa.column('applies_to', sa.String), sa.column('category', sa.String), sa.column('sort_order', sa.Integer),
    )
    for slug, title_en, title_sw, category, order, applies, required, summary_en, summary_sw in POLICIES:
        bind.execute(table.insert().values(
            id=uuid4(), slug=slug, title_en=title_en, title_sw=title_sw,
            body_en=(root / f'{slug}.en.md').read_text(encoding='utf-8'),
            body_sw=(root / f'{slug}.sw.md').read_text(encoding='utf-8'),
            summary_en=summary_en, summary_sw=summary_sw, version='0.1',
            effective_from=datetime(2026, 12, 1, tzinfo=timezone.utc), is_current=True,
            requires_acceptance=required, applies_to=applies, category=category, sort_order=order,
        ))


def downgrade():
    op.drop_table('policy_documents')
    op.drop_column('privacy_consents', 'ip_hash')
    op.alter_column('privacy_consents', 'policy', existing_type=sa.String(length=80), type_=sa.String(length=30), existing_nullable=False)
    op.create_check_constraint('ck_privacy_consents_policy', 'privacy_consents', "policy IN ('terms','privacy')")

from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.entities import PolicyDocument, PrivacyConsent, User
from app.services.policy_acceptance import is_accepted, require_policy_acceptance


POLICIES = Path(__file__).resolve().parents[1] / 'policies'


def test_every_policy_has_english_and_kiswahili_draft():
    english = {p.name[:-6] for p in POLICIES.glob('*.en.md')}
    swahili = {p.name[:-6] for p in POLICIES.glob('*.sw.md')}
    assert len(english) == 15
    assert english == swahili
    for slug in english:
        for language in ('en', 'sw'):
            body = (POLICIES / f'{slug}.{language}.md').read_text(encoding='utf-8')
            assert ('Draft version 0.1' in body) if language == 'en' else ('Rasimu toleo 0.1' in body)
            assert '## ' in body


def test_context_policy_requires_matching_current_version_acceptance():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine, tables=[User.__table__, PolicyDocument.__table__, PrivacyConsent.__table__])
    with Session(engine) as db:
        user = User(email='policy-test@example.invalid', password_hash='unused', full_name='Policy Test')
        policy = PolicyDocument(slug='professional-users', title_en='Professional', title_sw='Mtaalamu',
            body_en='Draft policy content long enough.', body_sw='Maandishi ya sera ya rasimu.',
            summary_en='A summary.', summary_sw='Muhtasari.', version='1.0',
            effective_from=__import__('datetime').datetime(2026, 12, 1),
            requires_acceptance=True, applies_to='professional', category='special')
        db.add_all([user, policy]); db.flush()
        assert not is_accepted(db, user.id, policy)
        try:
            require_policy_acceptance(db, user, policy.slug)
        except HTTPException as exc:
            assert exc.status_code == 428
            assert exc.detail == 'POLICY_ACCEPTANCE_REQUIRED:professional-users'
        else:
            raise AssertionError('Missing policy acceptance must block the protected action.')
        db.add(PrivacyConsent(user_id=user.id, policy=policy.slug, version='1.0'))
        db.flush()
        assert is_accepted(db, user.id, policy)
        require_policy_acceptance(db, user, policy.slug)
        policy.version = '2.0'
        assert not is_accepted(db, user.id, policy)

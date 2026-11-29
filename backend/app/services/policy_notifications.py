"""Email users who have not accepted a newly published required policy."""
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models.entities import PolicyDocument, PrivacyConsent, User


def notify_policy_users(db: Session, policy_document_id):
    policy = db.get(PolicyDocument, policy_document_id)
    if policy is None:
        return 0
    if policy.requires_acceptance:
        accepted = exists(select(PrivacyConsent.id).where(
            PrivacyConsent.user_id == User.id,
            PrivacyConsent.policy == policy.slug,
            PrivacyConsent.version == policy.version,
        ))
        audience = select(PrivacyConsent.user_id).where(PrivacyConsent.policy == policy.slug)
        if policy.applies_to != 'all':
            # For an addendum, notify users with a recorded prior acceptance;
            # untouched accounts will see the prompt only when they first use that feature.
            audience = audience.where(PrivacyConsent.version != policy.version)
        users = db.scalars(select(User).where(User.is_active.is_(True), User.id.in_(audience), ~accepted)).all()
    else:
        users = db.scalars(select(User).where(User.is_active.is_(True))).all()
    from app.services.automation import _send_email
    from app.core.config import get_settings
    settings = get_settings()
    url = f"{settings.FRONTEND_ORIGIN.rstrip('/')}/policies/{policy.slug}"
    count = 0
    for user in users:
        _send_email(user.email, f"DocuMind policy update: {policy.title_en}",
                    f"A new version ({policy.version}) of {policy.title_en} is available.\n\n{url}\n\n{policy.change_note or ''}",
                    f"policy-{policy.id}-{user.id}")
        count += 1
    return count

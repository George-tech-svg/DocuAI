"""Shared checks for current policy versions and context-specific addenda."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import PolicyDocument, PrivacyConsent, User


def current_policy(db: Session, slug: str) -> PolicyDocument | None:
    return db.scalar(select(PolicyDocument).where(
        PolicyDocument.slug == slug, PolicyDocument.is_current.is_(True)))


def is_accepted(db: Session, user_id, policy: PolicyDocument) -> bool:
    return db.scalar(select(PrivacyConsent.id).where(
        PrivacyConsent.user_id == user_id, PrivacyConsent.policy == policy.slug,
        PrivacyConsent.version == policy.version).limit(1)) is not None


def require_policy_acceptance(db: Session, user: User, slug: str) -> None:
    policy = current_policy(db, slug)
    if policy and policy.requires_acceptance and not is_accepted(db, user.id, policy):
        raise HTTPException(428, f'POLICY_ACCEPTANCE_REQUIRED:{slug}')

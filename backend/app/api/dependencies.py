"""Reusable authentication dependencies for protected endpoints."""

from uuid import UUID
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.security import get_token_subject, TokenValidationError
from app.models.user import User
from app.models.entities import PrivacyConsent
from app.core.config import get_settings
from sqlalchemy import select, exists
from datetime import datetime, timezone
def current_user(request: Request, db: Session=Depends(get_db)) -> User:
    """Accept a browser cookie session or a user-scoped integration API key."""
    from app.services.security_controls import SESSION_COOKIE
    token = request.cookies.get(SESSION_COOKIE)
    api_key=request.headers.get('Authorization','')
    user=None
    if not token and api_key.lower().startswith('bearer dm_live_'):
        from app.models.entities import IntegrationApiKey
        from app.services.webhooks import api_key_digest
        raw=api_key[7:].strip()
        record=db.scalar(select(IntegrationApiKey).where(IntegrationApiKey.token_hash==api_key_digest(raw),IntegrationApiKey.revoked_at.is_(None)))
        user=db.get(User,record.user_id) if record else None
        if record:
            now=datetime.now(timezone.utc)
            if not record.last_used_at or (now-record.last_used_at).total_seconds()>900:
                record.last_used_at=now;db.commit()
    elif token:
        try:
            user_id = UUID(get_token_subject(token))
        except (ValueError, TokenValidationError):
            raise HTTPException(401, 'Invalid token')
        user = db.get(User, user_id)
    else:
        raise HTTPException(401, 'Authentication required')
    if not user or not user.is_active:
        raise HTTPException(401, 'Invalid or inactive account')
    allowed_notice_paths = {'/api/v1/auth/me', '/api/v1/auth/logout', '/api/v1/privacy/notices',
                            '/api/v1/privacy/consent/status', '/api/v1/privacy/consent'}
    path = request.url.path
    if path not in allowed_notice_paths and not path.endswith('/auth/me') and '/privacy/' not in path:
        settings = get_settings()
        policies = [('terms', settings.TERMS_VERSION), ('privacy', settings.PRIVACY_POLICY_VERSION)]
        accepted = all(db.scalar(select(exists().where(PrivacyConsent.user_id == user.id,
            PrivacyConsent.policy == policy, PrivacyConsent.version == version))) for policy, version in policies)
        if not accepted:
            raise HTTPException(428, 'Please review and accept the current Terms and Privacy Notice to continue.')
    return user

def admin_user(user: User=Depends(current_user)) -> User:
    """Require a database-authorized platform administrator."""
    if not user.is_superuser:
        raise HTTPException(403, 'Administrator access required')
    return user

def subscribed_user(user: User=Depends(current_user), db: Session=Depends(get_db)) -> User:
    """Apply subscription grace/write-state checks; the Free tier remains valid."""
    if not get_settings().SUBSCRIPTIONS_ENFORCED or user.is_superuser:
        return user
    from app.services.entitlements import assert_write_access
    assert_write_access(db,user)
    return user

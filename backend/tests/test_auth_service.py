import uuid
from types import SimpleNamespace

import pytest

from app.services.auth_service import (
    AuthenticationError,
    EmailAlreadyRegisteredError,
    GoogleOnlyAccountError,
    authenticate_user,
    register_user,
)
from app.schemas.auth import UserRegister
from app.schemas.auth import UserRegistrationRequest, AdminBootstrapRequest
from app.core.security import hash_password


class FakeSession:
    def __init__(self, existing=None):
        self.existing = existing
        self.added = None
        self.committed = False

    def scalar(self, statement):
        return self.existing

    def add(self, value):
        self.added = value

    def commit(self):
        self.committed = True

    def refresh(self, value):
        if value.is_active is None:
            value.is_active = True

    def rollback(self):
        pass


def test_register_normalizes_email_and_hashes_password():
    db = FakeSession()
    data = UserRegister(full_name='Example User', email='PERSON@EXAMPLE.COM', password='safe-pass-123')

    user = register_user(db, data)

    assert db.committed
    assert user.email == 'person@example.com'
    assert user.password_hash != 'safe-pass-123'
    assert authenticate_user(FakeSession(existing=user), 'PERSON@example.com', 'safe-pass-123') is user


def test_register_rejects_existing_email():
    db = FakeSession(existing=SimpleNamespace(email='person@example.com'))
    data = UserRegister(full_name='Example User', email='person@example.com', password='safe-pass-123')

    with pytest.raises(EmailAlreadyRegisteredError):
        register_user(db, data)


def test_registration_schemas_block_account_creation_without_notice_acceptance():
    registration = {'full_name': 'Example User', 'email': 'person@example.com', 'password': 'safe-pass-123'}
    with pytest.raises(ValueError, match='Accept the Terms of Service and Privacy Notice'):
        UserRegistrationRequest(**registration, accept_terms=False)
    with pytest.raises(ValueError, match='Accept the Terms of Service and Privacy Notice'):
        AdminBootstrapRequest(**registration, setup_code='long-enough-private-setup-code', accept_terms=False)


def test_register_identifies_a_google_only_email_for_ui_guidance():
    db = FakeSession(existing=SimpleNamespace(email='person@example.com', password_hash=None))
    data = UserRegister(full_name='Example User', email='person@example.com', password='safe-pass-123')

    with pytest.raises(EmailAlreadyRegisteredError, match='google'):
        register_user(db, data)


def test_auth_api_routes_are_registered_in_the_application_router():
    from app.main import api

    routes = {
        (path.removeprefix('/api/v1'), method.upper())
        for path, route in api.openapi()['paths'].items()
        for method in route
    }
    expected = {
        ('/auth/register', 'POST'),
        ('/auth/login', 'POST'),
        ('/auth/admin/password-reset', 'POST'),
        ('/auth/google', 'POST'),
        ('/auth/google/config', 'GET'),
        ('/auth/csrf', 'GET'),
        ('/auth/me', 'GET'),
        ('/auth/admin/bootstrap/status', 'GET'),
    }

    assert expected <= routes


def test_login_rejects_wrong_password_or_inactive_user():
    db = FakeSession(existing=None)
    with pytest.raises(AuthenticationError):
        authenticate_user(db, 'missing@example.com', 'password')

    user = SimpleNamespace(
        id=uuid.uuid4(),
        email='person@example.com',
        password_hash=hash_password('password'),
        is_active=False,
    )
    with pytest.raises(AuthenticationError):
        authenticate_user(FakeSession(existing=user), 'person@example.com', 'password')


def test_google_only_account_cannot_use_password_login():
    google_user = SimpleNamespace(email='google@example.com', password_hash=None, is_active=True)

    with pytest.raises(GoogleOnlyAccountError):
        authenticate_user(FakeSession(existing=google_user), 'GOOGLE@example.com', 'any-password')


def test_admin_password_login_does_not_require_recovery_authenticator(monkeypatch):
    from fastapi import Response
    from app.api.v1.endpoints import auth as auth_endpoint
    from app.schemas.auth import UserLogin

    admin = SimpleNamespace(is_superuser=True, admin_totp_enabled=True)
    monkeypatch.setattr(auth_endpoint, 'enforce_rate_limit', lambda *args: None)
    monkeypatch.setattr(auth_endpoint, 'login_locked', lambda *args: False)
    monkeypatch.setattr(auth_endpoint, 'authenticate_user', lambda *args: admin)
    monkeypatch.setattr(auth_endpoint, 'clear_login_failures', lambda *args: None)
    monkeypatch.setattr(auth_endpoint, '_authenticated_response', lambda user, response, db: {'user': user})
    request = SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))

    result = auth_endpoint.login(UserLogin(email='admin@example.com', password='valid-password', admin_login=True),
                                 request, Response(), object())

    assert result['user'] is admin


def test_admin_password_recovery_requires_authenticator_and_changes_password(monkeypatch):
    from app.api.v1.endpoints import auth as auth_endpoint
    from app.schemas.auth import AdminPasswordResetRequest

    admin = SimpleNamespace(email='admin@example.com', is_active=True, is_superuser=True,
                            admin_totp_enabled=True, admin_totp_secret='recovery-secret',
                            password_hash='old-hash', id=uuid.uuid4())
    added = []
    db = SimpleNamespace(scalar=lambda _statement: admin, add=added.append, commit=lambda: None)
    monkeypatch.setattr(auth_endpoint, 'enforce_rate_limit', lambda *args: None)
    monkeypatch.setattr(auth_endpoint, 'verify_totp', lambda secret, code: secret == 'recovery-secret' and code == '123456')
    monkeypatch.setattr(auth_endpoint, 'hash_password', lambda password: f'hashed:{password}')
    monkeypatch.setattr(auth_endpoint, 'clear_login_failures', lambda *args: None)
    request = SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))

    result = auth_endpoint.admin_password_reset(
        AdminPasswordResetRequest(email='admin@example.com', code='123456', new_password='a-new-password'),
        request, db)

    assert admin.password_hash == 'hashed:a-new-password'
    assert added and added[0].action == 'admin_password_reset'
    assert result['message'].startswith('If this email belongs')

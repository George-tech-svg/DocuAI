import logging

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.core.observability import CorrelationIdMiddleware, CorrelationRedactionFilter, configure_logging, redact_sensitive, request_id_context
from app.core.config import BACKEND_ENV_FILE, Settings
from app.services.security_controls import enforce_rate_limit, read_limited_body, request_ip_key


def _request(body=b"", headers=(), client=("198.51.100.7", 54321)):
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request({"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
        "path": "/test", "raw_path": b"/test", "query_string": b"", "headers": list(headers),
        "server": ("test", 443), "client": client}, receive)


@pytest.mark.anyio
async def test_webhook_body_reader_accepts_within_limit_and_rejects_oversize():
    assert await read_limited_body(_request(b"small"), 5, "too large") == b"small"
    with pytest.raises(HTTPException) as error:
        await read_limited_body(_request(b"too long"), 5, "too large")
    assert error.value.status_code == 413


@pytest.mark.anyio
async def test_webhook_body_reader_rejects_declared_size_before_consuming_body():
    with pytest.raises(HTTPException) as error:
        await read_limited_body(_request(b"", [(b"content-length", b"100")]), 10, "too large")
    assert error.value.status_code == 413


def test_rate_limit_uses_atomic_database_upsert_for_cross_instance_counts(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.setenv("JWT_SECRET_KEY", "security-test-secret")
    from app.core.config import get_settings
    get_settings.cache_clear()

    class Result:
        def first(self):
            return (1,)

    class FakeSession:
        statement = None
        commits = 0

        def execute(self, statement, _params):
            self.statement = str(statement)
            return Result()

        def commit(self):
            self.commits += 1

    db = FakeSession()
    enforce_rate_limit(db, "upload-ip-hour", "198.51.100.7", 60, 3600)
    assert "ON CONFLICT (bucket_hash) DO UPDATE" in db.statement
    assert db.commits == 1
    get_settings.cache_clear()


def test_source_ip_key_uses_asgi_client_not_spoofable_forwarded_header():
    request = _request(headers=[(b"x-forwarded-for", b"203.0.113.90")])
    assert request_ip_key(request) == "198.51.100.7"


def test_backend_settings_read_only_backend_env_file():
    assert Settings.model_config["env_file"] == BACKEND_ENV_FILE
    assert BACKEND_ENV_FILE.name == ".env"
    assert BACKEND_ENV_FILE.parent.name == "backend"


def test_log_redaction_masks_bearer_api_keys_phone_numbers_and_database_passwords():
    value = "Bearer dm_live_secret API_KEY=abc123 phone +254712345678 postgres://user:pass@db.test"
    safe = redact_sensitive(value)
    for secret in ("dm_live_secret", "abc123", "+254712345678", "user:pass"):
        assert secret not in safe


def test_log_filter_always_attaches_request_id_and_redacts_message():
    token = request_id_context.set("request-test-123")
    try:
        record = logging.LogRecord("test", logging.ERROR, __file__, 1, "phone=%s", ("+254712345678",), None)
        assert CorrelationRedactionFilter().filter(record)
        assert record.correlation_id == "request-test-123"
        assert "+254712345678" not in record.msg
    finally:
        request_id_context.reset(token)


@pytest.mark.anyio
async def test_unhandled_error_response_has_correlation_id_and_safe_message():
    configure_logging()

    async def broken_app(_scope, _receive, _send):
        raise RuntimeError("provider token=secret-value phone +254712345678")

    sent = []
    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    await CorrelationIdMiddleware(broken_app)(
        {"type": "http", "headers": [(b"x-request-id", b"request-test-123")], "state": {}}, receive, send,
    )
    start = sent[0]
    body = sent[1]["body"].decode()
    assert start["status"] == 500
    assert (b"x-request-id", b"request-test-123") in start["headers"]
    assert '"request_id": "request-test-123"' in body
    assert "secret-value" not in body and "+254712345678" not in body


def test_operational_retention_deletes_counters_finished_jobs_and_old_audits(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.setenv("JWT_SECRET_KEY", "security-test-secret")
    from app.core.config import get_settings
    from app.services.operational_retention import cleanup_operational_records

    class FakeResult:
        rowcount = 2

    class FakeSession:
        statements = []
        commits = 0

        def execute(self, statement):
            self.statements.append(statement)
            return FakeResult()

        def commit(self):
            self.commits += 1

    get_settings.cache_clear()
    db = FakeSession()
    counts = cleanup_operational_records(db)
    assert counts == {"security_counters": 2, "finished_jobs": 2, "audit_events": 2, "admin_audit_logs": 2, "help_question_text": 2}
    assert "set_config" in str(db.statements[0])
    assert any("jobs.status" in str(statement.whereclause) for statement in db.statements[2:])
    assert db.commits == 1
    get_settings.cache_clear()

"""Request correlation and defensive log redaction."""
from __future__ import annotations

import contextvars
import json
import logging
import re
import traceback
import uuid
from app.core.config import get_settings

request_id_context: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_SECRET_PATTERNS = (
    re.compile(r"(?i)(\bBearer\s+)[A-Za-z0-9._~+/-]+=*"),
    re.compile(r"(?i)\b(?:dm_live_|whsec_)[A-Za-z0-9_-]+"),
    re.compile(r"(?i)((?:[A-Za-z0-9_-]*(?:api[_-]?key|access[_-]?token|refresh[_-]?token|secret|password|passkey)[A-Za-z0-9_-]*)\s*[=:]\s*)[^\s,;&]+"),
    re.compile(r"(?i)(://[^:/\s]+:)[^@/\s]+(@)"),
    re.compile(r"(?i)\b(?:sk-[A-Za-z0-9_-]{12,}|xox[baprs]-[A-Za-z0-9-]{12,})\b"),
    re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"),
    re.compile(r"(?<![\w])\+?[0-9][0-9() .-]{6,}[0-9](?![\w])"),
)


def redact_sensitive(value: str) -> str:
    result = value
    for pattern in _SECRET_PATTERNS:
        if pattern.groups == 1:
            result = pattern.sub(lambda match: match.group(1) + "[REDACTED]", result)
        elif pattern.groups == 2:
            result = pattern.sub(lambda match: match.group(1) + "[REDACTED]" + match.group(2), result)
        else:
            result = pattern.sub("[REDACTED]", result)
    return result


class CorrelationRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = request_id_context.get()
        try:
            message = record.getMessage()
        except Exception:
            message = "Log message could not be formatted."
        if record.exc_info:
            message += " | " + "".join(traceback.format_exception(*record.exc_info))
        record.msg = redact_sensitive(message).replace("\r", " ").replace("\n", " | ")
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        return True


def configure_logging() -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, get_settings().LOG_LEVEL.upper(), logging.INFO))
    filter_instance = next((item for item in root.filters if isinstance(item, CorrelationRedactionFilter)), None)
    if filter_instance is None:
        filter_instance = CorrelationRedactionFilter()
        root.addFilter(filter_instance)
    if not root.handlers:
        logging.basicConfig(level=logging.INFO)
    for handler in root.handlers:
        if not any(isinstance(item, CorrelationRedactionFilter) for item in handler.filters):
            handler.addFilter(filter_instance)
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s [request_id=%(correlation_id)s] %(name)s: %(message)s"
        ))


def _scrub_sentry_event(event, hint):
    """Remove request identity/content and redact credential-like values."""
    event.pop("user", None)
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("data", None)
        request.pop("query_string", None)
        request.pop("cookies", None)
        request.pop("headers", None)
        request.pop("env", None)
    event.pop("user", None)
    event.pop("extra", None)
    event.pop("contexts", None)
    if event.get("message"):
        event["message"] = "Application error"
    exception = (event.get("exception") or {}).get("values", [])
    for value in exception:
        if isinstance(value, dict) and value.get("value"):
            value["value"] = "[exception message removed for privacy]"
    for breadcrumb in event.get("breadcrumbs", {}).get("values", []):
        if isinstance(breadcrumb, dict):
            breadcrumb.pop("data", None)
            if breadcrumb.get("message"):
                breadcrumb["message"] = redact_sensitive(str(breadcrumb["message"]))
    def scrub(value):
        if isinstance(value, str):
            return redact_sensitive(value)
        if isinstance(value, list):
            return [scrub(item) for item in value]
        if isinstance(value, dict):
            return {key: scrub(item) for key, item in value.items()}
        return value
    return scrub(event)


def initialize_error_monitoring() -> None:
    dsn = get_settings().SENTRY_DSN.strip()
    if not dsn:
        return
    try:
        import sentry_sdk
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.starlette import StarletteIntegration
    except ImportError:
        logging.getLogger("documind.monitoring").error("Sentry DSN is set but sentry-sdk is not installed.")
        return
    sentry_sdk.init(
        dsn=dsn,
        environment=get_settings().SENTRY_ENVIRONMENT,
        traces_sample_rate=get_settings().SENTRY_TRACES_SAMPLE_RATE,
        send_default_pii=False,
        integrations=[StarletteIntegration(), FastApiIntegration()],
        before_send=_scrub_sentry_event,
    )


def capture_operational_alert(message: str, **tags) -> None:
    try:
        import sentry_sdk
        with sentry_sdk.push_scope() as scope:
            for key, value in tags.items():
                scope.set_tag(key, str(value))
            sentry_sdk.capture_message(redact_sensitive(message), level="error")
    except ImportError:
        return


def capture_exception(error: Exception) -> None:
    try:
        import sentry_sdk
        sentry_sdk.capture_exception(error)
    except ImportError:
        return


def new_request_id(candidate: str | None) -> str:
    if candidate and re.fullmatch(r"[A-Za-z0-9_-]{8,80}", candidate):
        return candidate
    return str(uuid.uuid4())


class CorrelationIdMiddleware:
    """Outer ASGI wrapper so even CORS and framework errors carry a request ID."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        candidate = headers.get(b"x-request-id", b"").decode("latin-1", errors="ignore")
        request_id = new_request_id(candidate)
        scope.setdefault("state", {})["correlation_id"] = request_id
        token = request_id_context.set(request_id)
        response_started = False

        async def send_with_request_id(message):
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
                response_headers = [(key, value) for key, value in message.get("headers", []) if key.lower() != b"x-request-id"]
                response_headers.append((b"x-request-id", request_id.encode("ascii")))
                message["headers"] = response_headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            logging.getLogger("documind.request").exception("Unhandled ASGI request failure")
            if response_started:
                raise
            body = json.dumps({"detail": "An unexpected error occurred. Please try again.", "request_id": request_id}).encode()
            await send_with_request_id({"type": "http.response.start", "status": 500,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send_with_request_id({"type": "http.response.body", "body": body})
        finally:
            request_id_context.reset(token)

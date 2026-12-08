"""Exact route-to-auth inventory for the registered FastAPI application."""
import os

os.environ.setdefault("DATABASE_URL", "postgresql://route-test:route-test@localhost/route_test")
os.environ.setdefault("JWT_SECRET_KEY", "route-security-test-secret-not-for-production")

from app.main import api


ROUTE_SECURITY_TABLE = {}


def _add(method, prefix, suffixes, classification, reason):
    for suffix in suffixes.split() or ([""] if suffixes == "<root>" else []):
        if suffix == "<root>":
            suffix = ""
        key = (method, prefix + suffix)
        assert key not in ROUTE_SECURITY_TABLE, f"Duplicate route policy: {key}"
        ROUTE_SECURITY_TABLE[key] = (classification, reason)


_public = "documented public/provider-auth"
_user = "user-auth"
_admin = "admin-auth"

# Public routes are exact entries, each with its reason; public access never
# follows from a path prefix.
for method, path, reason in [
    ("GET", "/", "Public service landing endpoint."),
    ("GET", "/openapi.json", "Public OpenAPI schema."),
    ("GET", "/docs", "Public interactive API documentation."),
    ("GET", "/docs/oauth2-redirect", "Public Swagger OAuth redirect helper."),
    ("GET", "/redoc", "Public API documentation."),
    ("GET", "/api/v1/health", "Public health probe; returns no account data."),
    ("GET", "/api/v1/deep-health", "Public aggregate readiness probe; returns no account or tenant data."),
    ("GET", "/api/v1/auth/google/config", "Public sign-in configuration; returns the public OAuth client ID only."),
    ("GET", "/api/v1/auth/csrf", "Public bootstrap endpoint that issues the CSRF cookie."),
    ("POST", "/api/v1/auth/logout", "Clears local cookies; accesses no protected resource."),
    ("GET", "/api/v1/auth/admin/bootstrap/status", "Public first-admin availability check; returns only whether setup is closed."),
    ("POST", "/api/v1/auth/admin/bootstrap", "First-admin setup guarded by one-time code, bootstrap state and rate limit."),
    ("POST", "/api/v1/auth/register", "Public account creation; rate-limited and cannot grant administrator status."),
    ("POST", "/api/v1/auth/login", "Public credential login; rate-limited and subject to lockout."),
    ("POST", "/api/v1/auth/admin/password-reset", "Public admin password recovery; requires the administrator's authenticator and is rate-limited by IP and email."),
    ("POST", "/api/v1/auth/google", "Public Google ID-token login; validates provider identity and is rate-limited."),
    ("GET", "/api/v1/billing/plans", "Public active-plan listing; returns no account data."),
    ("POST", "/api/v1/billing/mpesa/callback/{callback_token}", "Daraja callback matched to one-time token and checkout ID; validates metadata and handles replay idempotently."),
    ("POST", "/api/v1/channels/whatsapp/webhook", "Bird webhook verifies signed timestamp/body and workspace before accepting events."),
    ("POST", "/api/v1/automation/email/inbound", "Inbound provider verifies HMAC, destination and verified sender before queueing."),
    ("GET", "/api/v1/organizations/invites/{token}", "Limited invite preview; does not accept or mutate membership."),
]:
    ROUTE_SECURITY_TABLE[(method, path)] = (_public, reason)

# Starlette's built-in documentation routes register HEAD alongside GET.
for path in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"):
    ROUTE_SECURITY_TABLE[("HEAD", path)] = (_public, "Built-in documentation route permits HEAD only.")


# All remaining routes are exact method/path entries. Grouping here only
# reduces repetition in the source; a newly registered route still fails.
_add("GET", "/api/v1/auth", " /me /preferences", _user, "Requires current_user and returns the signed-in account's own profile/preferences.")
_add("PUT", "/api/v1/auth", " /preferences", _user, "Requires current_user and updates only that user's preferences.")
for action, method in (("setup", "POST"), ("status", "GET"), ("enable", "POST"), ("disable", "POST")):
    ROUTE_SECURITY_TABLE[(method, f"/api/v1/auth/admin-2fa/{action}")] = (_admin, "Requires current_user and the endpoint explicitly checks superuser status.")

_add("GET", "/api/v1/admin", " /organizations-for-billing /institution-invoices /answer-feedback /jobs /overview /activity /payment-recovery /payment-recovery/audit /members /plans /organization-costs /subscriptions /audit-events /payments", _admin, "The admin router has an admin_user dependency requiring an authenticated platform superuser.")
_add("GET", "/api/v1/admin", " /institution-invoices/{invoice_id}/invoice.pdf /institution-invoices/{invoice_id}/receipt.pdf", _admin, "The admin router requires a platform superuser; invoice is loaded by its identifier.")
_add("POST", "/api/v1/admin", " /jobs/{job_id}/retry /payment-recovery/{request_id}/review /plans /institution-invoices /institution-invoices/{invoice_id}/record-payment", _admin, "The admin router requires a platform superuser; state changes are handled by admin endpoints.")
_add("PATCH", "/api/v1/admin", " /answer-feedback/{feedback_id} /members/{user_id} /plans/{plan_id} /subscriptions/{subscription_id}", _admin, "The admin router requires a platform superuser.")

_add("GET", "/api/v1/automation", " /digest-preferences /library-watches /api-keys /webhooks /webhooks/{hook_id}/deliveries /inbound-addresses /documents/{document_id}/suggestion /suggestions /organizations/{organization_id}/usage", _user, "Requires current_user and enforces record ownership or organization role for the requested operation.")
_add("PUT", "/api/v1/automation", " /digest-preferences /organizations/{organization_id}/usage-limits", _user, "Requires current_user; organization billing changes check manage_billing permission.")
_add("POST", "/api/v1/automation", " /library-watches /api-keys /webhooks /inbound-addresses /documents/{document_id}/suggestion/accept /documents/{document_id}/suggestion/decline /folders/{folder_id}/auto-file", _user, "Requires current_user and validates folder, document, or workspace permission.")
_add("DELETE", "/api/v1/automation", " /library-watches/{watch_id} /api-keys/{key_id} /webhooks/{hook_id}", _user, "Requires current_user and verifies ownership or organization administration rights.")

_add("GET", "/api/v1/billing", " /me /payments/{payment_id}/receipt.pdf /payment-recovery", _user, "Requires current_user and restricts billing data to the owner or authorized organization billing role.")
_add("POST", "/api/v1/billing", " /payment-recovery /checkout", _user, "Requires current_user; checkout checks organization billing permission and payment scope.")

_add("POST", "/api/v1/tools", " /kra-notice/analyze /tender-checker/analyze /receipts/analyze /runs/{run_id}/confirm /vault/items /payroll/check /payroll/export.xlsx /payroll/export.pdf", _user, "Requires current_user, tool/run ownership and relevant plan entitlements.")
_add("GET", "/api/v1/tools", " /runs/{run_id}/pdf /runs/{run_id}/xlsx /vault/items /receipts /receipts/export.csv /receipts/export.xlsx", _user, "Requires current_user and account/workspace-scoped data access.")
_add("GET", "/api/v1/admin/tools", " /payroll-rates", _admin, "Admin tools router requires admin_user.")
_add("POST", "/api/v1/admin/tools", " /payroll-rates", _admin, "Admin tools router requires admin_user.")
_add("PUT", "/api/v1/admin/tools", " /payroll-rates/{rate_id}", _admin, "Admin tools router requires admin_user.")

_add("POST", "/api/v1", " /chat /chat/stream /messages/{assistant_message_id}/feedback /discovery/search /help/ask /help/feedback", _user, "Requires current_user; help requests are separately rate-limited and feedback is restricted to the requesting user's interaction.")
_add("POST", "/api/v1", " /chat/organize-notes", _user, "Requires current_user, subscription and usage-limit checks, and validates any selected folder's chat permission.")
_add("GET", "/api/v1", " /conversations /conversations/{conversation_id}/messages", _user, "Requires current_user and conversation ownership checks.")
_add("PATCH", "/api/v1", " /conversations/{conversation_id}", _user, "Requires current_user and conversation ownership checks.")
_add("DELETE", "/api/v1", " /conversations/{conversation_id}", _user, "Requires current_user and conversation ownership checks.")

_add("POST", "/api/v1/knowledge-bases/{kb_id}/documents", "<root>", _user, "Requires subscribed_user, upload permission, quota checks, and per-user/per-IP rate limits.")
_add("POST", "/api/v1/knowledge-bases/{kb_id}/documents", "/upload-sessions /upload-sessions/{doc_id}/complete", _user, "Requires subscribed_user and checks folder access, upload limits, and file ownership.")
_add("POST", "/api/v1/knowledge-bases/{kb_id}/documents", "/upload-sessions/{doc_id}/cancel", _user, "Requires current_user and checks folder access and upload ownership.")
_add("GET", "/api/v1/knowledge-bases/{kb_id}/documents", " /upload-config", _user, "Requires current_user and folder permission.")
_add("GET", "/api/v1/knowledge-bases/{kb_id}/documents", "<root>", _user, "Requires current_user and folder permission.")
_add("GET", "/api/v1/knowledge-bases/{kb_id}/documents", "/{doc_id}/status", _user, "Requires current_user and document read permission.")
_add("DELETE", "/api/v1/knowledge-bases/{kb_id}/documents", "/{doc_id}", _user, "Requires current_user and document management permission.")
_add("PATCH", "/api/v1/knowledge-bases/{kb_id}/documents", "/{doc_id}", _user, "Requires current_user and document management permission.")
_add("POST", "/api/v1/knowledge-bases", "<root>", _user, "Requires current_user and creates a personal or authorized workspace folder.")
_add("GET", "/api/v1/knowledge-bases", "<root>", _user, "Requires current_user and lists only accessible folders.")
_add("GET", "/api/v1/knowledge-bases", "/{kb_id}", _user, "Requires current_user and folder read permission.")
_add("PATCH", "/api/v1/knowledge-bases", "/{kb_id}", _user, "Requires current_user and folder management permission.")
_add("DELETE", "/api/v1/knowledge-bases", "/{kb_id}", _user, "Requires current_user and folder management permission.")

_add("GET", "/api/v1", " /documents/{document_id}/events /events/upcoming /notifications /events/{event_id}/ics /notification-preferences", _user, "Requires current_user and user/workspace-scoped event or preference access.")
_add("POST", "/api/v1", " /events/{event_id}/confirm /events/{event_id}/dismiss /events/{event_id}/done /reminders/{reminder_id}/snooze /events/{event_id}/snooze", _user, "Requires current_user and verifies event/reminder ownership.")
_add("PUT", "/api/v1", " /notification-preferences", _user, "Requires current_user and updates only that user's settings.")

_add("GET", "/api/v1/library", " /collections /documents /search", _user, "Requires current_user and library entitlement.")
_add("GET", "/api/v1", " /documents/shared /documents/{document_id}/file /documents/{document_id}/reader-text /library/documents/{document_id}/file /document-shares/incoming /document-shares/requests /document-shares/outgoing /reading-sessions/{session_id} /reading-sessions/{session_id}/shared-answers", _user, "Requires current_user and checks document-share or library access before returning content or page state.")
_add("POST", "/api/v1", " /documents/{document_id}/shares /documents/{document_id}/share-requests /document-shares/{share_id}/respond /document-shares/{share_id}/decide-request /document-shares/{share_id}/revoke /documents/{document_id}/reading-session /reading-sessions/{session_id}/shared-answer", _user, "Requires current_user and checks document ownership, recipient consent, or accepted-share access before changing collaboration state.")
_add("PATCH", "/api/v1", " /reading-sessions/{session_id}", _user, "Requires current_user and accepted-share/document read access before updating shared page state.")
_add("PATCH", "/api/v1", " /document-shares/{share_id}/control", _user, "Requires current_user and verifies the share owner before changing reading-control permission.")
_add("GET", "/api/v1/admin/library", " /collections /documents /documents/{document_id}/versions", _admin, "Admin library router requires admin_user.")
_add("POST", "/api/v1/admin/library", " /collections /documents /documents/upload /documents/{document_id}/reindex", _admin, "Admin library router requires admin_user.")

_add("GET", "/api/v1/organizations", "<root> /{organization_id} /{organization_id}/members /{organization_id}/activity /{organization_id}/billing", _user, "Requires current_user and organization membership/role checks.")
_add("POST", "/api/v1/organizations", "<root> /invites/{token}/accept /{organization_id}/invites /{organization_id}/exports", _user, "Requires current_user; invite acceptance checks signed-in email and mutations check organization role.")
_add("PATCH", "/api/v1/organizations", " /{organization_id}/retention /{organization_id}/members/{member_id}", _user, "Requires current_user and organization owner/admin permission.")
_add("DELETE", "/api/v1/organizations", " /{organization_id}/members/{member_id} /{organization_id}", _user, "Requires current_user and organization owner/admin permission.")

_add("GET", "/api/v1/privacy", " /notices /consent/status /exports/{export_id} /exports /organizations/{organization_id}/exports", _user, "Requires current_user except public privacy notices/consent information; returned records are owner-scoped.")
ROUTE_SECURITY_TABLE[("GET", "/api/v1/privacy/notices")] = (_public, "Public privacy notices contain no account-specific information.")
_add("POST", "/api/v1/privacy", " /consent /exports /organizations/{organization_id}/exports", _user, "Requires current_user and owner/organization permission checks.")
_add("DELETE", "/api/v1/privacy", " /account /organizations/{organization_id}", _user, "Requires current_user, confirmation and account/organization ownership checks.")

_add("POST", "/api/v1/legal", " /research /contracts/review /citation-check /matters /matters/{matter_id}/deadlines/suggest /playbooks", _user, "Requires current_user, matter/organization access and applicable feature entitlements.")
_add("GET", "/api/v1/legal", " /runs/{run_id}/export.docx /matters /matters/{matter_id}/members /matters/{matter_id}/access-log /playbooks/{organization_id} /matters/{matter_id}/memo.docx", _user, "Requires current_user and matter membership/permission checks.")
_add("PATCH", "/api/v1/legal", " /matters/{matter_id}", _user, "Requires current_user and matter administration permission.")
_add("PUT", "/api/v1/legal", " /matters/{matter_id}/members", _user, "Requires current_user and matter owner/administrator permission.")
_add("DELETE", "/api/v1/legal", " /matters/{matter_id}/members/{member_user_id}", _user, "Requires current_user and matter owner/administrator permission.")

_add("POST", "/api/v1/school", " /cbc-plans /exams /exams/{run_id}/regenerate-question /student/study /student/quiz-attempts /messages/draft /organizations/{organization_id}/students/import", _user, "Requires current_user, school/run access and feature/usage checks; roster imports require school manager permission.")
_add("GET", "/api/v1/school", " /exams/{run_id}/versions /exams/{run_id}/export.{kind} /runs/{run_id}/export.{kind} /student/progress /organizations/{organization_id}/students", _user, "Requires current_user and school run/student roster access.")
_add("PUT", "/api/v1/school", " /exams/{run_id} /runs/{run_id}/review /organizations/{organization_id}/term-end", _user, "Requires current_user and run or school manager permission.")
_add("POST", "/api/v1/school", " /organizations/{organization_id}/students/remove-now", _user, "Requires current_user and school manager permission.")

_add("GET", "/api/v1/channels/whatsapp", " /link", _user, "Requires current_user and returns only the signed-in account's link state.")
_add("POST", "/api/v1/channels/whatsapp", " /link/request /link/confirm /unlink", _user, "Requires current_user and verifies consent/challenge ownership.")

_add("POST", "/api/v1/language", " /runs", _user, "Requires current_user, document read permission, language_tools entitlement and monthly page quota.")
_add("POST", "/api/v1/language", " /runs/{run_id}/send-whatsapp", _user, "Requires current_user, run ownership, a linked opted-in number and message quota.")
_add("GET", "/api/v1/language", " /runs /runs/{run_id} /runs/{run_id}/export.{kind}", _user, "Requires current_user and restricts each run to its owner and readable source document.")
_add("DELETE", "/api/v1/language", " /runs/{run_id}", _user, "Requires current_user and restricts deletion to the run owner.")
_add("GET", "/api/v1/language", " /glossary", _admin, "Glossary administration requires admin_user.")
_add("POST", "/api/v1/language", " /glossary", _admin, "Glossary administration requires admin_user.")
_add("PUT", "/api/v1/language", " /glossary/{term_id}", _admin, "Glossary administration requires admin_user.")
_add("DELETE", "/api/v1/language", " /glossary/{term_id}", _admin, "Glossary administration requires admin_user.")

_add("GET", "/api/v1/policies", "<root> /{slug} /{slug}/versions", _public, "Returns published policy text and versions, with no account-specific records.")
_add("GET", "/api/v1/policies", "/acceptance/status", _user, "Requires current_user and reports only that user's outstanding policy acceptances.")
_add("POST", "/api/v1/policies", "/accept", _user, "Requires current_user and records acceptance for current published policies only.")
_add("GET", "/api/v1/policies/admin", " /documents /acceptance-counts", _admin, "Policy administration requires admin_user.")
_add("POST", "/api/v1/policies/admin", " /{slug}/versions", _admin, "Policy publishing requires admin_user and a valid new version.")


def _dependency_names(dependant):
    names = set()

    def visit(node):
        call = getattr(node, "call", None)
        if call is not None:
            names.add(getattr(call, "__name__", ""))
        for child in getattr(node, "dependencies", ()):
            visit(child)

    visit(dependant)
    return names


def _registered_routes(routes, prefix=""):
    """Flatten FastAPI's lazy included routers (FastAPI 0.135+)."""
    flattened = []
    for route in routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            flattened.extend(
                _registered_routes(
                    included.routes,
                    prefix + route.include_context.prefix,
                )
            )
            continue
        if getattr(route, "path", None) is not None and getattr(route, "methods", None):
            flattened.append((route, prefix + route.path))
    return flattened


def test_every_registered_route_has_exact_auth_policy():
    actual = set()
    inventory = []
    failures = []
    for route, full_path in _registered_routes(api.routes):
        methods = getattr(route, "methods", None)
        if not methods:
            continue
        for method in sorted(methods):
            key = (method, full_path)
            actual.add(key)
            policy = ROUTE_SECURITY_TABLE.get(key)
            if policy is None:
                failures.append(f"{method} {full_path}: missing explicit table entry")
                continue
            classification, reason = policy
            dependencies = _dependency_names(route.dependant) if hasattr(route, "dependant") else set()
            if classification == _user and not ({"current_user", "subscribed_user", "admin_user"} & dependencies):
                failures.append(f"{method} {full_path}: user-auth entry has no authentication dependency")
            if classification == _admin and "admin_user" not in dependencies:
                endpoint_name = getattr(route.endpoint, "__name__", "")
                if not endpoint_name.startswith("admin_totp_") or "current_user" not in dependencies:
                    failures.append(f"{method} {full_path}: admin-auth entry has no admin dependency or checked admin 2FA handler")
            if classification == _public and not reason.strip():
                failures.append(f"{method} {full_path}: public/provider route has no reason")
            inventory.append(f"{method} {full_path}\t{classification}\t{reason}")

    stale = sorted(set(ROUTE_SECURITY_TABLE) - actual)
    failures.extend(f"{method} {path}: table entry has no registered route" for method, path in stale)
    assert not failures, "Route security policy mismatch:\n" + "\n".join(failures) + "\n\nRoute inventory:\n" + "\n".join(inventory)

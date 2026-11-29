# Public integration API

The live FastAPI OpenAPI schema is published at `/openapi.json`; use `/docs` to inspect and try the operations. Create an API key from **Account settings → Automations and integrations** and copy the raw token when it appears. The database stores only its SHA-256 hash. Send it in the header:

```http
Authorization: Bearer dm_live_<your-key>
```

Keys have the same user permissions as their owner. Organization operations still check the owner's current organization role. Revoke leaked or unused keys in settings.

## Automation endpoints

- `GET/PUT /api/v1/automation/digest-preferences`
- `GET/POST/DELETE /api/v1/automation/library-watches`
- `GET/POST /api/v1/automation/api-keys`; `DELETE /api/v1/automation/api-keys/{id}`
- `GET/POST /api/v1/automation/webhooks`
- `GET /api/v1/automation/webhooks/{id}/deliveries`
- `GET/POST /api/v1/automation/documents/{document_id}/suggestion/...`
- `GET /api/v1/automation/organizations/{id}/usage`
- `PUT /api/v1/automation/organizations/{id}/usage-limits` (organization owner)

The application also exposes its existing document, chat, event and library operations in OpenAPI. Use the schema's request/response models; do not assume the automation routes are the only integration endpoints.

## Outbound webhook verification

Webhook JSON is signed over the exact body bytes and the Unix timestamp:

```text
hex(HMAC-SHA256(secret, timestamp + "." + raw_body))
```

Headers are `X-DocuMind-Event`, `X-DocuMind-Delivery`, `X-DocuMind-Timestamp`, and `X-DocuMind-Signature: sha256=<hex>`. Compare signatures in constant time and reject stale timestamps. Respond with any 2xx status to acknowledge delivery. Deduplicate by `X-DocuMind-Delivery`, since retries can repeat an event. Supported event names: `document.ready`, `event.created`, and `reminder.sent`.

The webhook URL must be HTTPS, resolve to a public address, and cannot redirect. The sender retries delivery errors with exponential delay for up to eight attempts. A webhook secret is shown once when created; rotate it by replacing the endpoint if it is lost.

## Inbound email adapter

Configure the provider to POST a normalized message to `/api/v1/automation/email/inbound` and sign the exact request bytes with `INBOUND_EMAIL_WEBHOOK_SECRET`. The normalized body includes destination alias, sender, provider message ID, provider-verified sender status, and base64 attachments. This provider adapter boundary lets an operator change inbound email vendors without changing the document pipeline. See `SYSTEM_DOCUMENTATION.md` for the full payload and malware-scan configuration.

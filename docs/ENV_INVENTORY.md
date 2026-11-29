# Environment variable inventory

This is the source of truth for runtime environment names. `scripts/check_env_inventory.py` checks every Pydantic setting in `backend/app/core/config.py`, its documented aliases, literal environment reads in the API/worker/evaluation code, and frontend `VITE_*` reads. CI fails when a newly read name is missing here. **Secret** means store in the deployment provider's secret store; never commit it or expose it in frontend code. **Public** values are configuration, not credentials. The API and worker are separate services; only worker variables belong in this repository's current `render.yaml` because that blueprint defines the worker, not the API.

| Variable | Classification | Required by | Purpose / default |
|---|---|---|---|
| `DATABASE_URL` | Secret | API, worker | Neon PostgreSQL connection URL. Required. |
| `JWT_SECRET_KEY` | Secret | API, worker | Signs and validates sessions. Required by shared settings. |
| `DEEPSEEK_API_KEY` | Secret | API, worker | DeepSeek API credential. Empty disables provider calls. |
| `DEEPSEEK_MODEL` | Public | API, worker | Model name; default `deepseek-flash`. |
| `HELP_MODEL` | Public | API | Lower-cost model for section help; default `deepseek-flash`. |
| `LANGUAGE_MODEL` | Public | API, worker | Model used for English and Kiswahili translation; default `deepseek-flash`. |
| `HELP_DAILY_USER_LIMIT` | Public | API | Daily help request cap per user; default `50`. |
| `HELP_DAILY_IP_LIMIT` | Public | API | Daily help request cap per IP; default `200`. |
| `FRONTEND_ORIGIN` | Public | API, worker | Primary allowed origin and links in messages. |
| `FRONTEND_URL` | Public | API, worker | Legacy alias for `FRONTEND_ORIGIN`. |
| `FRONTEND_ORIGINS` | Public | API | Comma-separated additional allowed web origins. |
| `MAX_UPLOAD_MB` | Public | API, worker | Per-file upload limit; default `10`. |
| `MAX_UPLOAD_SIZE_MB` | Public | API, worker | Legacy alias for `MAX_UPLOAD_MB`. |
| `MAX_EXTRACTED_CHARS` | Public | API, worker | Extracted-text cap; default `5000000`. |
| `CLOUDINARY_CLOUD_NAME` | Public | API, worker | Cloudinary account name. |
| `CLOUDINARY_API_KEY` | Secret | API, worker | Cloudinary API key. |
| `CLOUDINARY_API_SECRET` | Secret | API, worker | Cloudinary API secret. |
| `MPESA_ENVIRONMENT` | Public | API | Daraja environment; default `sandbox`. |
| `MPESA_CONSUMER_KEY` | Secret | API | Daraja OAuth consumer key. |
| `MPESA_CONSUMER_SECRET` | Secret | API | Daraja OAuth consumer secret. |
| `MPESA_SHORTCODE` | Public | API | Paybill/till shortcode. |
| `MPESA_PASSKEY` | Secret | API | Daraja STK passkey. |
| `MPESA_CALLBACK_BASE_URL` | Public | API | Public HTTPS base URL for callbacks. |
| `MPESA_TRANSACTION_TYPE` | Public | API | Daraja transaction type; default `CustomerPayBillOnline`. |
| `SUBSCRIPTIONS_ENFORCED` | Public | API | Enforce subscription entitlements; default `false`. |
| `ADMIN_BOOTSTRAP_CODE` | Secret | API | One-time first-admin setup code. |
| `GOOGLE_CLIENT_ID` | Public | API | Google sign-in OAuth client ID. |
| `AUTH_COOKIE_SECURE` | Public | API | Secure-cookie flag; default `true`. |
| `TERMS_VERSION` | Public | API | Current terms acceptance version. |
| `PRIVACY_POLICY_VERSION` | Public | API | Current privacy notice version. |
| `POLICIES_REVIEWED` | Public | API | Set to `true` only after Kenyan legal review; otherwise public policy pages show a draft banner. Default `false`. |
| `PRIVACY_EXPORT_MAX_MB` | Public | API, worker | Maximum privacy export size; default `500`. |
| `BIRD_API_KEY` | Secret | API, worker | Bird API credential for WhatsApp. |
| `BIRD_WORKSPACE_ID` | Public | API, worker | Bird workspace identifier. |
| `BIRD_WHATSAPP_NUMBER_ID` | Public | API, worker | Bird WhatsApp channel identifier. |
| `BIRD_WEBHOOK_SECRET` | Secret | API | Verifies signed inbound Bird webhook requests. |
| `BIRD_WHATSAPP_REMINDER_TEMPLATE_SLUG` | Public | worker | Approved reminder template name. |
| `BIRD_WHATSAPP_NOTIFICATION_TEMPLATE_SLUG` | Public | worker | Approved notification template name. |
| `BIRD_WHATSAPP_OTP_TEMPLATE_SLUG` | Public | worker | Approved OTP template; default `bird_otp`. |
| `API_V1_PREFIX` | Public | API | API route prefix; default `/api/v1`. |
| `INBOUND_EMAIL_MAX_BODY_BYTES` | Public | API | Inbound email payload cap; default `15000000`. |
| `WHATSAPP_WEBHOOK_MAX_BODY_BYTES` | Public | API | WhatsApp webhook payload cap; default `1000000`. |
| `INBOUND_EMAIL_RATE_PER_MINUTE` | Public | API | Inbound email provider rate cap; default `30`. |
| `WHATSAPP_WEBHOOK_RATE_PER_MINUTE` | Public | API | WhatsApp provider rate cap; default `120`. |
| `UPLOAD_USER_RATE_PER_HOUR` | Public | API | Upload rate per user; default `20`. |
| `UPLOAD_IP_RATE_PER_HOUR` | Public | API | Upload rate per IP; default `60`. |
| `SECURITY_COUNTER_RETENTION_DAYS` | Public | worker | Security counter retention; default `90`. |
| `FINISHED_JOB_RETENTION_DAYS` | Public | worker | Finished job retention; default `90`. |
| `AUDIT_EVENT_RETENTION_DAYS` | Public | worker | Audit retention; default `2555`. |
| `INBOUND_EMAIL_DOMAIN` | Public | API | Domain used to issue private inbound addresses. |
| `INBOUND_EMAIL_WEBHOOK_SECRET` | Secret | API | Authenticates inbound email provider callbacks. |
| `CLAMAV_HOST` | Public | worker | Optional ClamAV host; empty disables scanning. |
| `CLAMAV_PORT` | Public | worker | ClamAV TCP port; default `3310`. |
| `DEEPSEEK_COST_PER_1K_TOKENS_KES` | Public | API, worker | Estimated cost per 1,000 tokens; default `0.10`. |
| `OCR_COST_PER_PAGE_KES` | Public | worker | Estimated OCR cost per page; default `0.50`. |
| `WHATSAPP_COST_PER_MESSAGE_KES` | Public | worker | Estimated WhatsApp cost per message; default `0.25`. |
| `LOG_LEVEL` | Public | API, worker | Python logging threshold; default `INFO`. |
| `JOB_POLL_SECONDS` | Public | worker | Worker idle poll interval; default `3`. |
| `SMTP_HOST` | Public | API, worker | SMTP server host. Empty disables email sending. |
| `SMTP_PORT` | Public | API, worker | SMTP port; default `587`. |
| `SMTP_USER` | Secret | API, worker | SMTP username. |
| `SMTP_PASSWORD` | Secret | API, worker | SMTP password. |
| `SMTP_FROM` | Public | API, worker | Sender address; defaults to `SMTP_USER`. |
| `SMTP_STARTTLS` | Public | API, worker | Enable STARTTLS; default `true`. |
| `SENTRY_DSN` | Secret | API, worker | Error-monitoring DSN; empty disables Sentry. |
| `SENTRY_ENVIRONMENT` | Public | API, worker | Sentry environment label; default `production`. |
| `SENTRY_TRACES_SAMPLE_RATE` | Public | API, worker | Trace sample fraction; default `0` until intentionally tuned. |
| `WORKER_HEARTBEAT_STALE_SECONDS` | Public | API, worker | Deep-health stale threshold; default `180`. |
| `QUEUE_BACKLOG_ALERT_SECONDS` | Public | API, worker | Oldest queued job alert threshold; default `600`. |
| `QUEUE_BACKLOG_ALERT_COUNT` | Public | API, worker | Queued-job count alert threshold; default `100`. |
| `CLOUDINARY_RECONCILE_ALERT_COUNT` | Public | worker | Failed cleanup threshold; default `1`. |
| `TOKENIZERS_PARALLELISM` | Public | API, worker | Hugging Face tokenizer process setting; code defaults it to `false`. |
| `EVAL_MIN_CITATION` | Public | eval/CI | Minimum citation evaluation score; default `.90`. |
| `EVAL_MIN_REFUSAL` | Public | eval/CI | Minimum refusal evaluation score; default `.90`. |
| `EVAL_MAX_P95_MS` | Public | eval/CI | Evaluation latency ceiling; default `45000`. |
| `VITE_API_BASE_URL` | Public | frontend build | Optional API origin; leave unset when using the same-domain Vercel rewrite. |
| `VITE_DEV_API_PROXY_TARGET` | Public | frontend build | Local Vite development proxy target. |
| `VITE_GOOGLE_CLIENT_ID` | Public | frontend build | Google OAuth web client ID; public identifier, not a client secret. |

## Deployment notes

- Render's checked-in blueprint currently declares the background worker only. Configure API-only settings (such as frontend origins and Daraja credentials) in the API deployment's environment settings; do not put API secrets in the frontend build environment.
- Set `SENTRY_DSN` in both services to enable error capture. Personal data, request bodies, identity, cookies, and headers are excluded or scrubbed before transmission.
- Set email, ClamAV, Bird, and Cloudinary values only in the service that needs them, using the service column above. Never copy secret values into this inventory.

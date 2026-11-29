# Monitoring and alerts

## Error monitoring

Set the same project DSN in `SENTRY_DSN` for the API and worker, use distinct `SENTRY_ENVIRONMENT` values if staging and production share a project, and choose a low nonzero `SENTRY_TRACES_SAMPLE_RATE` only after estimating volume. The API uses Sentry's FastAPI/Starlette integrations; the worker captures caught job and scheduler exceptions. `before_send` disables default PII, removes identity/request bodies/headers/cookies/contexts and free-form exception messages, and redacts credential-like strings, email addresses, and phone numbers. Keep access to Sentry restricted and confirm a synthetic staging exception arrives without request content.

Create Sentry alert rules for new production errors and operational alert messages. The application also emits sanitized `ERROR` log lines; configure the host log service to notify on these signals. Without a configured Sentry DSN or log alert rule, the code logs signals but cannot page an operator.

## Application signals

The worker enqueues `operational_alert_scan` once per UTC minute. It records the following signals and emits a log/Sentry alert when the threshold is crossed:

| Signal | Trigger | Response |
|---|---|---|
| Terminal job failures | Failed jobs updated in the last 15 minutes. | Inspect the admin Jobs screen and sanitized job error; fix provider/data issue and retry the job. |
| Stale job leases | Running jobs with a lock older than the queue's 10-minute lease. | Check worker health and job type; the worker will reclaim expired leases. Investigate repeated stale locks. |
| Queue backlog age/count | Oldest due queued job is at least `QUEUE_BACKLOG_ALERT_SECONDS` old, or due queue count reaches `QUEUE_BACKLOG_ALERT_COUNT`. | Check worker heartbeat, worker deploy/logs, Neon connections and queue capacity. |
| Payment callback failures | Failed/review payments with a Daraja result code updated in the last 15 minutes. | Check callback reachability, callback token/checkout matching, metadata and Daraja status; reconcile from provider records. |
| Cloudinary cleanup failures | Retryable cleanup jobs reach terminal failure in the last 15 minutes. | Check Cloudinary credentials, quota, and API availability; inspect job error and retry after correction. |
| Cloudinary orphan assets | Weekly report-only listing finds Cloudinary `documind/` raw assets without a document/library row. | Review the logged public IDs against Neon before deleting; reconciliation never deletes automatically. |

Thresholds are environment variables documented in [ENV_INVENTORY.md](ENV_INVENTORY.md). Job and payment alerts are deliberately aggregate; do not add filenames, phone numbers, tokens, webhook payloads or user question text to alert details.

## Probes

- Poll `/api/v1/health` for process/liveness and `/api/v1/deep-health` every 30–60 seconds for database, due queue age/count, and latest worker heartbeat. The deep probe returns HTTP 503 when the database is unavailable, the worker heartbeat is older than `WORKER_HEARTBEAT_STALE_SECONDS`, or backlog thresholds are exceeded. Alert on 2–3 consecutive failures to avoid single-probe noise.
- The worker updates its heartbeat while idle and during long-running jobs. Deploy migration `0027` before relying on the deep probe.
- The shallow `/health` is intentionally separate and does not imply that Postgres or the worker is ready.
- In Neon, alert on compute availability, connection saturation, storage/history-window thresholds, and spend thresholds available to the selected plan. Verify Neon and Sentry notification destinations during each restore drill.

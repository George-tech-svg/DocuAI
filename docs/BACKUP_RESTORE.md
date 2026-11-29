# Neon backup and restore runbook

## Recovery policy

Use Neon's point-in-time history on the production **root branch** as the primary recovery mechanism. Set the project's history window to at least 7 days where the plan permits; raise it to cover the longest realistic incident-detection delay and validate the cost/plan limit in Neon. The free plan's current history cap is shorter, so it does not meet this target. Review the configured window quarterly and after plan changes. Neon documents the current controls in [History window](https://neon.com/docs/postgres/backup-restore/history-window) and [Instant restore](https://neon.com/docs/postgres/backup-restore/branch-restore).

Keep an encrypted logical export outside Neon (for example, weekly `pg_dump --format=custom`, plus a monthly restore-tested copy) if protection from project/account loss is required. Store it in a separately permissioned object store, encrypt it with a managed key, and retain at least four weekly and twelve monthly copies. Do not store database URLs or dumps in the repository. Neon branch history is not an independent account-level backup.

**Targets:** operational target RPO ≤ 15 minutes and RTO ≤ 60 minutes for a database incident, contingent on the selected Neon history window, Neon availability, and the restore drill. These are internal targets, not vendor guarantees. Record actual recovery times in each drill.

## Restore to an inspection branch

1. Declare an incident lead, freeze risky writes/deployments, and capture the incident start time in UTC. Do not immediately rewind production.
2. In Neon Console, open the production project and create a new branch from the production root branch at the chosen historical timestamp (or LSN). Name it `recovery-YYYYMMDD-HHMM`; do not attach production traffic yet. A root branch restore can affect every database on that branch; first confirm the correct project, branch, database, and timestamp.
3. Use Time Travel Assist or the recovery branch to inspect `alembic_version`, affected table counts, and known records around the incident. Compare the recovery branch with the current production branch. For a broad corruption event, validate the recovery branch as the complete candidate state. For an isolated accidental deletion, prefer extracting only the missing rows/objects and replaying them forward rather than rewinding unrelated valid writes.
4. Run application compatibility checks against the recovery branch: health, login, tenant isolation, representative reads, billing state, and queue/job integrity. Confirm migration revision and that the deployed code supports that revision.
5. If the existing production root branch must be restored in place, use Neon **Restore from history** only after incident-lead approval. Neon creates/preserves a pre-restore backup branch; record its generated name and keep it until reconciliation is complete. This operation replaces branch data/schema and briefly interrupts existing connections.

## Switch the application to a restored branch

1. Prefer a new recovery branch and a coordinated connection-string switch when possible. Put the API and worker in maintenance/read-only mode, stop workers so they cannot mutate the old branch, and pause outbound webhook/payment side effects.
2. Set the new Neon connection string in the API and worker secret stores. Keep the same TLS/connection-pool parameters. Restart both services, run the Alembic status check (do not blindly upgrade/downgrade restored data), and verify the application uses the intended branch using a controlled database query.
3. Run smoke checks, then resume the worker and enable writes. Reconcile payment callbacks, queued jobs, emails/webhooks, and user actions that occurred after the selected recovery point. Notify affected users if confirmed data loss requires it.
4. Keep the old branch and pre-restore branch isolated and access-controlled until reconciliation and audit review are complete. Never delete them as part of the initial recovery.

## Restore drill checklist

- [ ] Confirm the Neon history window covers the drill's chosen timestamp and document the configured retention value.
- [ ] Create a timestamped recovery branch without changing production.
- [ ] Restore/inspect a known test record and verify expected rows and migration revision.
- [ ] Point staging API and worker to the branch; verify `GET /health` and `GET /api/v1/deep-health`.
- [ ] Verify login, one document read, one chat read, and that a worker can claim and complete a test job.
- [ ] Capture actual detection, branch-ready, service-switch, and full-recovery times; calculate observed RPO/RTO.
- [ ] Verify rollback to the original staging branch and confirm no production endpoint was changed.
- [ ] Record branch IDs, timestamp/LSN, operator, results, gaps, and follow-up actions in the incident log; remove test branches only after review.
- [ ] If external `pg_dump` is enabled, restore it to a disposable branch/database and verify checksums and row counts.

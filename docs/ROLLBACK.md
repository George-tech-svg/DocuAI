# Database migration rollback guide

Prefer a forward corrective migration for production. A downgrade changes the schema and can permanently discard user records. Before any downgrade, stop API/worker writes, take a Neon restore point/branch, export the listed tables (custom-format `pg_dump` or a verified equivalent), and prove the downgrade/restore sequence on a production-data copy. Preserve payment and audit evidence according to the applicable retention requirements. This table follows the Alembic chain through `0029`.

| Revision | Downgrade data loss / effect | Export before downgrade |
|---|---|---|
| `1f3b44a05cb8` existing Neon schema bridge | Bridge downgrade is intentionally a no-op; it does not remove the legacy schema. | No table export for this revision alone; take a full branch/export before changing the baseline. |
| `0001` create application schema | Drops the application schema/tables, including users, documents, messages, subscriptions and all application data. | Full database dump and Cloudinary asset inventory; do not use as an application rollback. |
| `0002` align legacy constraints | No-op downgrade; widening `messages.role` and allowing nullable conversation scope remain. | None for this revision alone. |
| `0003` document status varchar | No-op downgrade; status text remains to avoid rejecting newer states. | None for this revision alone. |
| `0004` default legacy archived state | No-op downgrade; the safe `is_archived=false` default remains. | None. |
| `0005` conversation document | No-op downgrade; conversation/document links remain. | None. |
| `0006` archive and pin items | No-op downgrade; archive/pin columns and values remain. | None. |
| `0007` subscriptions and payments | No-op downgrade to preserve financial records. | None for this revision alone. |
| `0008` Google-only accounts | No-op downgrade; nullable password hashes remain. | None; do not make password hashes non-null without a separate account recovery plan. |
| `0009` payment recovery | Drops `payment_recovery_requests` and `admin_audit_logs`, including submitted claims and administrative decisions. | Export both tables and verify financial/audit retention requirements. |
| `0010` conversation scope | Drops `conversations.scope_type`, losing whether each chat was folder/document scoped. | Export conversations, including scope values. |
| `0011` chat search metadata | Drops `messages.metadata_json`, including stored rewritten search-query metadata. | Export messages with metadata. |
| `0012` document chunk FTS | Drops only the full-text-search index; no row data is removed. | None. |
| `0013` durable jobs and OCR | Drops all `jobs` rows and document OCR/progress columns and values. | Export pending/failed jobs and documents including OCR metadata; pause worker first. |
| `0014` document events and reminders | Drops `reminders`, notification preferences, and extracted `document_events`. | Export all three tables and user notification settings. |
| `0015` repair conversation history | Drops the conversation pin/created index only; no rows are removed. | None. |
| `0016` shared Kenyan library | Drops library collections, versions/chunks/updates and conversation library-collection references. | Export library tables and affected conversation references; include stored library originals if applicable. |
| `0017` organization workspaces | Drops organizations, memberships/invites/audit rows and removes workspace references from knowledge bases, documents, subscriptions, conversations and messages. | Export the affected organization tables and complete shared-resource mappings. |
| `0018` WhatsApp channel | Drops WhatsApp links/messages/consent/usage/uploads and response metadata. | Export consent records, message/provider IDs, usage and upload mappings; preserve opt-out evidence. |
| `0019` language/trust/feedback | Drops answer-language preferences and all `answer_feedback` rows, including submitted question/answer excerpts, comments, ratings and review notes. | Export `users.answer_language` and `answer_feedback`; restrict the export because it contains user-authored content. |
| `0020` privacy/security | Drops privacy consent and security counter tables, export/deletion request records, and related privacy workflow state. | Export consent evidence, deletion/export requests, counters needed for abuse investigation, and associated audit records. |
| `0021` business tools | Drops business tool runs, vault items, receipts, payroll rates and removes `knowledge_bases.kind`. | Export tool/vault/receipt/payroll data and knowledge base kinds; verify receipt/legal retention. |
| `0022` schools/students | Drops school plans/runs/rosters and teacher/student seat metadata. | Export school rosters, student records, exam/plan outputs and workspace/subscription seat mappings. |
| `0023` legal professionals | Drops legal tool runs/playbooks, matter member/access-log records and legal case metadata columns added to knowledge bases and library documents. | Export legal runs/playbooks, matter members/access logs, case citations/parties/judges and affected library records. |
| `0024` automations | Drops webhook/API-key delivery records, inbound-email addresses/messages, document suggestions, library watches/digests, usage limits, auto-file preferences and associated configuration. | Export webhook definitions/secrets securely, delivery logs, inbound address records, preferences and usage limits. Rotate webhook/API credentials if they must be re-created. |
| `0025` money and limits | Drops `usage_events` and `institution_invoices`, and removes subscription grace and plan entitlement data. | Export invoices, payment/grant audit trail, usage cost ledger, plan entitlements and grace-period state. |
| `0026` operational retention | Drops two lookup indexes and restores the append-only audit trigger; no rows are removed. | None. Confirm no retention cleanup transaction is active. |
| `0027` operational monitoring | Drops `worker_heartbeats`; deep health will report a stale/missing worker until a compatible migration is re-applied. | Export heartbeat rows only if operational incident timelines require them. |

## Rollback sequence

1. Identify the exact target revision and matching application release. Do not roll back across multiple revisions as a shortcut.
2. Pause API writes, background workers, scheduled tasks and provider callbacks where feasible. Record the current `alembic_version` and create a Neon restore branch.
3. Export every table listed for each revision being downgraded. Store encrypted exports outside Neon and verify they can be read.
4. Run the downgrade only on a disposable copy first. Compare schema, row counts, representative user records and foreign-key integrity. Rehearse restoring the export.
5. Obtain the production owner’s approval, apply the maintenance action, run application smoke checks, and verify the stored Alembic revision.
6. If anything differs from the rehearsal, stop and restore/switch to the preserved Neon branch. Record operator, timestamp, command, revision and outcome.

| `0028` help language preference | Drops `users.help_language`; users lose their saved help display language and return to English. | Export the `users` table or user IDs and `help_language` values. |
| `0029` help assistant interactions | Deletes help questions and yes/no feedback. | Export `help_interactions` if support review is required; question text is automatically cleared after 30 days. |

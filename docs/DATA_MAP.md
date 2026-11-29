# DocuMind AI data map

This engineering inventory is based on the SQLAlchemy models and migrations in this repository as of 29 November 2026. It is not a legal determination of personal data, lawful basis, controller/processor roles, or required retention. Provider regions and their own retention periods must be checked against current contracts and account settings.

## Account, content, and access tables

| Table | Data held | Purpose and deletion behavior |
|---|---|---|
| `users` | Name, email, password hash or linked-login state, verification/admin flags, language preference, TOTP secret | Account and access. Deleted by account deletion after dependent content cleanup. |
| `privacy_consents` | User reference, notice type/version, acceptance time | Evidence of notice acceptance; user reference becomes null on account deletion. Retention period needs operator/legal decision. |
| `knowledge_bases` | Folder name/description, personal owner or organization, sensitive flag, kind (`standard`, `company_vault`, or `matter`) | User document workspace. Personal folders cascade with account deletion; organization folders remain with the organization. Matter metadata and private team access are described below. |
| `knowledge_bases` (kind `matter`) | Client name, matter number/status, AI-disabled switch, organization and owner references | Confidential matter metadata. Content access is additionally limited to assigned matter members; deleting the matter cascades linked documents, chats and legal runs. |
| `documents` | Filename, MIME type, byte count, processing status/errors, uploader reference, storage identifiers/URL | Upload/index lifecycle. Original is stored in Cloudinary; rows and vectors are removed on deletion/retention. |
| `document_chunks` | Extracted document passages, page, embedding vector | Search and chat retrieval. Cascades with its document. |
| `conversations` | Owner, folder/document/library scope, title, visibility, timestamps | Chat history. Private chats are personal; shared chats belong to the organization workspace. |
| `messages` | User/assistant text, sources, metadata, timestamps, model name, optional actor reference | Chat transcript and citations. Cascades with conversation. |
| `answer_feedback` | Question, answer, cited sources, model version, rating, optional report/review note and user | Quality and safety review. Account deletion cascades its feedback. |
| `document_events` | Extracted dates/obligations, source excerpts, confidence, status, user and organization | User reminders and event review. Follows related data cleanup. |
| `reminders` | Event, user, channel, schedule, delivery status and error | Reminder delivery. Cascades with the event/user according to schema. |
| `notification_preferences` | User channels, lead times, quiet hours, timezone | Reminder delivery preferences. Removed with the account. |
| `business_tool_runs` | User/organization/document references, suggested or confirmed structured KRA/tender/receipt output, retrieved source passages and timestamps | Stores human-reviewed business-tool results and evidence. Cascades with user/document; organization reference is nullable. Stored passages can include personal or business document content. |
| `company_vault_items` | Document/user/organization references, category, display name, expiry date | Index of company standard documents used for tender matching and expiry reminders. Cascades with the document, user, or organization. Original file and extracted chunks remain in document storage tables. |
| `business_receipts` | User/organization/tool-run references, supplier, visible PIN/date, items, VAT, total, payment method, duplicate fingerprint | User-confirmed receipt fields and visible-content flags. Cascades with user; organization link nullable. Does not certify eTIMS status. |
| `payroll_rates` | Rate code/name, optional value and effective dates, source URL, notes, editor reference | Admin-managed payroll check configuration. Migration seeds empty placeholders only. A populated rate is not automatically verified as current or legally applicable. |

## Organization and financial records

| Table | Data held | Purpose and deletion behavior |
|---|---|---|
| `organizations` | Name, type, creator, retention setting | Shared workspace. Owner-requested organization deletion removes organization-owned content. |
| `organization_members` | Organization, user, role, join time | Access control; cascades when membership/account/organization is deleted. |
| `organization_invites` | Invite email, role, token hash, expiry, inviter | Access invitation. Organization deletion removes invites; inviter is nulled on account deletion. |
| `subscriptions` | User or organization plan, status, dates, grace deadline, and seat limits | Access and billing. Expiry moves to a short read-only grace period; data is retained after expiry. Cascade behavior follows user/organization. Confirm any statutory financial retention before deletion policy is finalized. |
| `mpesa_payments` | Payer phone, amount, status, receipt and Daraja request identifiers | Payment processing and reconciliation. Current schema cascades with account/subscription; confirm required financial record retention before enabling account erasure in production. |
| `institution_invoices` | Organization, plan, invoice number, amount, bank/cheque method, status, administrator, and payment time | Institution billing and manual payment reconciliation. Paid invoices activate/extend organization subscriptions and produce PDF receipts; audit events capture the administrator action. |
| `subscription_plans.entitlements` | JSON limits for documents, storage, questions, OCR pages, WhatsApp messages, seats, concurrent jobs and request rate; feature flags for library and product tools | Admin-configured plan policy consumed by the central entitlements service. Values affect access and spending; review configuration before publishing plans. |
| `payment_recovery_requests` | Phone, paid time, submitted M-Pesa message, review and decision details | Manual payment recovery. Current schema cascades with account; confirm retention needs before production. |
| `subscription_plans` | Public plan definitions and prices | Billing catalogue; not user-specific. |

## Background operations, audits, and data rights

| Table | Data held | Purpose and deletion behavior |
|---|---|---|
| `jobs` | Job type, JSON payload (may include user/document IDs), status, errors and retry data | Background processing. Job payload/error retention is operational and needs a cleanup schedule. |
| `audit_events` | Actor/resource UUIDs, organization UUID, action, details and timestamp | Append-only audit trail. Intentionally survives deletion; UUIDs and existing details can remain identifying. Minimize fields and agree retention with counsel. |
| `admin_audit_logs` | Admin/recovery UUIDs, action, reason/details and time | Append-only platform-admin trail. Raw UUIDs remain after deletion. Do not put unnecessary names, emails, or payment-message text here. |
| `security_counters` | HMAC-derived rate-limit bucket, counts, lock times | Abuse prevention. Bucket is not plaintext email/IP but can be correlatable; implement periodic expiry/cleanup. |
| `data_export_requests` | Owner/requester UUID, organization, status, error and Cloudinary asset ID | Tracks privacy exports. Archive expires after seven days; metadata needs a defined retention policy. |
| `data_deletion_requests` | Target and requester UUIDs, status, errors and timestamps | Tracks queued erasure. Retained as operational/audit evidence; decide retention period. |
| `usage_events` | User/organization, event type, quantity, estimated KES cost, metadata and timestamp | Cost/quota ledger for model tokens, OCR pages and outbound messages. Estimates are configurable and do not represent provider invoices. Personal rows may remain attributable by UUID; define retention and deletion handling. |

## Shared library and communications

| Table | Data held | Purpose and deletion behavior |
|---|---|---|
| `library_collections`, `library_documents`, `library_chunks`, `library_updates` | Official/public document catalogue, text, vectors, version hashes and update events; curriculum chunks may include grade, learning area, and strand tags; judgment records may store case name/citation, court/date, judges, parties, case number and paragraph number | Shared read-only library. Not user-uploaded personal data, but court records can contain personal details; ingest only material allowed by its license and minimize sensitive metadata. |
| `whatsapp_links` | User reference, phone, consent/opt-out and last scope | Link a WhatsApp number and honor opt-out; cascades with account. |
| `whatsapp_link_challenges` | User, phone, one-time-code hash, expiry and attempts | Verify channel linking; cascades with account; expire promptly. |
| `whatsapp_messages` | Phone, provider IDs, inbound/outbound message text, media IDs and provider payload | WhatsApp handling and idempotency. Account deletion behavior follows FK; unlinked-number messages may have no user ID, so require a separate retention/cleanup policy. |
| `whatsapp_consent_events` | Phone, action, source, provider message ID, optional user | Evidence of opt-in/opt-out; retained separately, review retention and minimization. |
| `message_usage` | User reference, message ID, provider ID, unit/cost/currency/status | Channel cost accounting. User reference becomes null on deletion; billing retention needs review. |
| `whatsapp_document_uploads` | Document, inbound message, user, notification time | Connects incoming media to indexing and ready notifications; cascades with related account/document. |

## School and student records

| Table | Data held | Purpose and deletion behavior |
|---|---|---|
| `school_tool_runs` | User and school references, teacher prompts, generated lesson/exam/study/message content, citations, and exam version relationships | Stores editable drafts and reviewed plans. Cascades with the user or school; outputs can contain school material and learner context if a user included it in a prompt. Avoid names or other learner identifiers in topics. |
| `school_quiz_attempts` | Learner/user, quiz run, selected answers, score, missed topics, time | Learner progress and weak-topic feedback. Cascades with user, organization, and quiz run. Set a retention period with the school before using real learner accounts. |
| `school_student_roster` | School, learner name/email/class, account link, invitation status, term-end date, authorization attestation and timestamp | School roster administration. School deletion cascades; user account deletion nulls the account link. The authorization flag records the administrator's attestation, not proof of legal consent. Invitations and CSV imports are sent by the configured mail provider. |
| `subscription_plans.plan_type`, `subscriptions.teacher_seat_limit`, `subscriptions.student_seat_limit` | Plan category and seat counts | Billing and school access enforcement. Seat counts are operational; M-Pesa billing records have separate retention obligations to confirm. |
| `matter_members` | Matter, assigned user, matter role, assigning user and assignment time | Restricts matter access to assigned team members; removed with the matter/account. |
| `matter_access_logs` | Matter, actor, action, resource reference and timestamp | Records matter reads, chats, uploads, membership and settings activity. Entries are private to matter managers and cascade if the matter itself is deleted. |
| `legal_playbooks` | Organization, playbook name, expected clause list, creator and timestamps | Organization contract-review expectations. Delete with the organization; do not include client-specific facts in shared playbook text. |
| `legal_tool_runs` | User/organization/matter/document/playbook references, research questions, contract findings, citations, excerpts and timestamps | Persists case research and contract review outputs. Legal matter runs are readable by assigned matter users for memo/export; access remains tied to the matter. |
| `notification_preferences` (automation fields) | Daily/weekly/off digest choice and preferred channel; timezone is shared with reminder preferences | Controls scheduled personal digests. |
| `notification_digests` | User, digest period/channel, content containing deadline/document/library summaries, send status/errors and timestamps | In-app and delivery history; contains derived personal/workspace activity and must follow account deletion and retention rules. |
| `library_watch_rules` | User, optional organization/folder, watched library collection and optional tags | User-selected collection-to-folder relevance; removed with user, organization or folder. |
| `document_suggestions` | Document/type/folder suggestion, confidence, explanation, review status and timestamps | Automated classification suggestion; no move unless accepted or destination auto-file is enabled. |
| `inbound_email_addresses` | Private alias, owner/org/folder references, verified sender allow-list and status | Route for emailed attachments; keep aliases private and rotate/deactivate if exposed. |
| `inbound_email_messages` | Sender, provider ID, verified-sender result, subject, attachment payload while queued, status/error and time | Attachment payload is cleared after successful indexing; failed jobs retain it for retry and require retention review. |
| `integration_api_keys` | User/org, key name/prefix, SHA-256 token hash, last-used/revocation/creation times | Revocable bearer credential; raw key is displayed only once and is never persisted. |
| `webhook_endpoints` | User/org, callback URL, HMAC secret, subscribed event names and status | Integration configuration; secret is required to sign future deliveries and should be treated as a credential. |
| `webhook_deliveries` | Endpoint, event/payload, retries, HTTP status/error and delivery times | Operational event log; payload may contain document names or IDs. |
| `organizations` (usage-limit fields) | Monthly document, question, OCR-page and message caps | Usage control configuration; null means no configured limit. |

## External processing described by the app

- DeepSeek: receives questions, retrieved passages, and requested translations for answer generation. Legal research, contract review, lesson, exam, and study tools also send their prompts and relevant document or library excerpts when those features are used.
- Cloudinary: stores uploaded originals and temporary authenticated export archives.
- Neon/PostgreSQL: account, content, vectors, chats, billing, and operational data.
- Vercel: web frontend and API routing; Render: API and long-lived background worker.
- Bird: WhatsApp content, phone numbers, media, and notifications when enabled.
- Safaricom Daraja: M-Pesa prompts and callbacks, including phone and transaction identifiers.
- Configured SMTP service: sends account/organization invitations, reminders, digests, library alerts, inbound-email acknowledgements, and other application email. The provider is selected through deployment configuration; confirm its identity, message retention, and processing terms with the operator.
- Inbound email gateway: when enabled, forwards sender, subject, message identifiers, and attachment data to the configured inbound-email webhook. The specific provider is deployment-configured and its processing terms must be documented by the operator.

Document text extraction and OCR run in the application worker using local libraries and Tesseract; text embeddings are generated with the locally loaded FastEmbed model. These processing steps do not call an external AI provider. The app does not currently know or assert provider data-center locations, transfer safeguards, subprocessors, or contractual deletion periods. Populate the operator identity and ODPC registration details only after confirming them; placeholders in the app are intentional.

## Known gaps to resolve before making privacy commitments

1. Define TTL cleanup for jobs, rate-limit buckets, export/deletion request rows, consent evidence, WhatsApp messages/consent events, and audit logs.
2. Review M-Pesa and recovery records: current user deletion cascades them, while applicable accounting/consumer obligations may require a different design.
3. Audit existing organization activity details for names/emails and minimize them prospectively; immutable historical details cannot be edited without changing the audit guarantee.
4. Decide treatment of shared organization conversations and private member conversations in organization exports with the organization contract and legal adviser.
5. Verify deletion completion across database, Cloudinary, provider logs/backups, and any backups under provider retention windows; database deletion cannot itself erase provider backups.

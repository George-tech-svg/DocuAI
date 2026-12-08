# DocuMind AI Backend Learning Guide

This guide maps the tracked `backend/` tree and gives a dependency-first way to
learn it. It is based on the Python application, its deployment files, database
migrations, backend policies, and tests. Generated environments and caches
(including `.venv`, `__pycache__`, and pytest caches) are not source files and
are intentionally excluded.

## 1. Backend in one picture

The backend is a Python 3.12 FastAPI application backed by PostgreSQL,
SQLAlchemy, Alembic, and `pgvector`. The API handles short-lived web requests;
the separate `backend/worker.py` process claims durable jobs from PostgreSQL
and handles indexing, notifications, and scheduled work. Cloudinary stores
original files and exports, while DeepSeek is the configured text-generation
provider. Embeddings are generated in-process with FastEmbed.

```text
Browser
  -> app/main.py middleware
  -> app/api/v1/router.py
  -> app/api/v1/endpoints/<feature>.py
  -> dependencies + services + schemas
  -> SQLAlchemy models / PostgreSQL
  -> optional external provider

API writes durable Job row
  -> worker.py claims job
  -> service processes it
  -> PostgreSQL and/or external provider updated
```

### Three important architectural facts

1. **Endpoints are the use-case entry points.** They validate/authenticate a
   request and often coordinate several services directly; this is not a
   strict controller/service/repository architecture.
2. **`app/models/entities.py` is the actual model hub.** It defines most ORM
   tables. Files such as `models/document.py` and `models/user.py` re-export
   classes from it so code can import them by domain.
3. **The worker is part of the application, not an optional add-on.** Upload
   acceptance and document indexing are separate operations. Without a worker,
   queued indexing and other background jobs do not complete.

## 2. Recommended learning order

Read these in order; each step introduces concepts used by the next one.

| Step | Start with | Learn |
|---|---|---|
| 1 | `backend/pyproject.toml`, `backend/requirements.txt`, `backend/requirements-worker.txt` | Python version, runtime dependencies, and why worker dependencies are separate. |
| 2 | `backend/app/core/config.py` | Settings, `.env` loading, defaults, and bounded upload/text settings. |
| 3 | `backend/app/db/base.py`, `backend/app/db/session.py` | SQLAlchemy metadata, connection creation, and request-scoped sessions. |
| 4 | `backend/app/models/entities.py`, then `backend/app/models/__init__.py` | Tables, columns, relationships, and how the model registry loads. |
| 5 | `backend/app/schemas/` | Pydantic request/response contracts; compare these with ORM entities. |
| 6 | `backend/app/core/security.py`, `backend/app/services/security_controls.py`, `backend/app/api/dependencies.py` | Password hashes, signed sessions, CSRF helpers, rate limits, current-user lookup, and administrator checks. |
| 7 | `backend/app/services/permissions.py`, `backend/app/services/entitlements.py` | Resource authorization and plan/usage gates. These are cross-cutting and affect many routes. |
| 8 | `backend/app/main.py`, `backend/app/api/v1/router.py`, `backend/app/api/v1/endpoints/health.py` | App startup, middleware, versioned router composition, and health checks. |
| 9 | `backend/app/api/v1/endpoints/knowledge_bases.py` + `backend/app/services/knowledge_base_service.py`, then `backend/app/api/v1/endpoints/documents.py` | A simple CRUD flow, followed by upload orchestration. |
| 10 | Follow the upload flow below; then follow the chat flow | Learn how request code, persistence, background processing, retrieval, and AI fit together. |
| 11 | Remaining endpoint/service feature groups, then migrations, worker operations, and tests | Expand from the core product into specialized features and learn how changes are validated. |

### The two best end-to-end traces

**Upload and indexing**

1. `app/api/v1/endpoints/documents.py` accepts upload-session and completion
   requests, checks limits, and creates the document/job records.
2. `app/services/file_validation.py` and `app/services/storage.py` validate
   uploads and interact with Cloudinary.
3. `app/services/job_queue.py` records durable work in PostgreSQL.
4. `worker.py` claims the job and calls `app/services/document_service.py`.
5. `app/services/ocr.py` and `app/services/chunking.py` extract text and split
   it into passages; `app/services/embeddings.py` creates vectors.
6. ORM models persist the document and its chunks; the API status endpoint
   exposes progress to the browser.

**Document chat**

1. `app/api/v1/endpoints/chat.py` validates the request and its scope, checks
   user/resource access, and coordinates the response.
2. `app/services/embeddings.py` embeds the search query;
   `app/services/retrieval.py` combines vector and PostgreSQL full-text results.
3. `app/services/llm.py`, `app/services/ai_provider.py`, and
   `app/services/trusted_answers.py` prepare and request a grounded answer.
4. `app/services/answer_validation.py` checks grounding/citation signals.
5. The endpoint stores conversation/messages and returns JSON or streams events.

When tracing either flow, ask: **What is the request boundary? What identity
and resource scope are checked? Which database rows change? Which work is
deferred? What does the client see on failure?**

## 3. Backend file inventory

Paths below are relative to the repository root.

### Runtime and deployment files

| File | What it does |
|---|---|
| `backend/.dockerignore` | Excludes local/unneeded files from the worker image build context. |
| `backend/.python-version` | Declares the intended Python runtime for compatible tooling. |
| `backend/Dockerfile` | Builds the worker image, installs OCR/HEIC system dependencies, Python worker requirements, and the embedding model. |
| `backend/ENV_SETUP.md` | Backend environment-variable and local/provider setup instructions. |
| `backend/alembic.ini` | Alembic command/configuration defaults; connection settings are supplied by the app settings. |
| `backend/pyproject.toml` | Package metadata, supported Python range, primary dependencies, and Vercel build hook. |
| `backend/requirements.txt` | API/migration/runtime dependencies and test tooling. |
| `backend/requirements-worker.txt` | Adds worker-specific OCR/PDF/presentation dependencies to the API dependency set. |
| `backend/worker.py` | Long-running job consumer, job-type dispatcher, lease heartbeat, scheduler ticks, retries, and worker startup loop. |

The repository root also configures the backend deployment and API rewrite in
`vercel.json`; the migration launcher is `scripts/migrate.mjs`. They are
repository-level deployment tooling, not files under `backend/`.

### Application package: `backend/app/`

#### Startup, API composition, and shared infrastructure

| File | What it does |
|---|---|
| `backend/app/__init__.py` | Marks the application package. |
| `backend/app/main.py` | Creates FastAPI, loads settings, mounts the v1 router, configures CORS, CSRF, request IDs, logging, and consistent error responses. Exposes `app` for deployment and `/` for a basic response. |
| `backend/app/api/__init__.py` | Marks the API package. |
| `backend/app/api/dependencies.py` | Resolves a browser-cookie session or supported integration API key; provides current-user, administrator, and subscription-access dependencies. |
| `backend/app/api/v1/__init__.py` | Marks the versioned API package. |
| `backend/app/api/v1/router.py` | Includes each feature endpoint router under the configured API prefix; also mounts library and business-tool admin routers. |
| `backend/app/api/v1/endpoints/__init__.py` | Marks the endpoint package. |
| `backend/app/core/__init__.py` | Marks shared core utilities. |
| `backend/app/core/config.py` | Defines typed environment settings, `.env` location, cached settings, and safe upload/text/database URL helpers. |
| `backend/app/core/observability.py` | Configures redacted structured logs, request correlation IDs, and optional privacy-scrubbed Sentry reporting. |
| `backend/app/core/security.py` | Hashes/verifies passwords and creates/verifies signed JWT session tokens. |
| `backend/app/data/help_registry.json` | Curated section-scoped help content consumed by the help assistant. |
| `backend/app/db/__init__.py` | Marks the database package. |
| `backend/app/db/base.py` | Declares the SQLAlchemy `DeclarativeBase` used by ORM models. |
| `backend/app/db/session.py` | Creates/caches the PostgreSQL engine and yields a database session per request. |

#### HTTP endpoint modules

`backend/app/api/v1/router.py` mounts these groups at `/api/v1`. Each endpoint
module is an HTTP boundary: it parses inputs, applies dependencies/access
checks, calls services and/or SQLAlchemy, and shapes the response.

| File | Main responsibility |
|---|---|
| `backend/app/api/v1/endpoints/health.py` | Basic liveness and deeper dependency/worker health responses. |
| `backend/app/api/v1/endpoints/auth.py` | Registration, password/Google sign-in, session cookies, first-admin bootstrap, admin 2FA, and account preferences. |
| `backend/app/api/v1/endpoints/knowledge_bases.py` | Create/list/read/update/delete personal or organization folders (knowledge bases). |
| `backend/app/api/v1/endpoints/documents.py` | Upload sessions, upload completion/cancel, document listing/status, metadata updates, and deletion. |
| `backend/app/api/v1/endpoints/chat.py` | Document/folder/library chat, streaming, conversation history, feedback, and meeting-note organization. |
| `backend/app/api/v1/endpoints/collaboration.py` | Consent-based document shares, reader access, reading sessions, and shared answers. |
| `backend/app/api/v1/endpoints/admin.py` | Superuser-only overview, members, plans, subscriptions, payments, recovery review, invoices, jobs, feedback, and audit views. |
| `backend/app/api/v1/endpoints/billing.py` | Member plans/status, M-Pesa checkout and callback, receipts, and payment-recovery submissions. |
| `backend/app/api/v1/endpoints/events.py` | Extracted important dates, user event review/actions, reminders, ICS export, and notification preferences. |
| `backend/app/api/v1/endpoints/library.py` | Member access/search for the shared library and separate admin collection/document management. |
| `backend/app/api/v1/endpoints/organizations.py` | Organization creation, invites, membership/roles, activity, billing, retention, exports, and deletion. |
| `backend/app/api/v1/endpoints/whatsapp.py` | WhatsApp linking/unlinking and the provider webhook entry point. |
| `backend/app/api/v1/endpoints/privacy.py` | Consent/notices and queued personal or organization data export/deletion requests. |
| `backend/app/api/v1/endpoints/business_tools.py` | Business document analysis, company vault, receipt records/exports, payroll checks, and admin payroll rates. |
| `backend/app/api/v1/endpoints/discovery.py` | Search across signed-in-user resources and section-scoped help Q&A/feedback. |
| `backend/app/api/v1/endpoints/school_tools.py` | Curriculum plans, exams, student study/progress, class-message drafts, and school roster administration. |
| `backend/app/api/v1/endpoints/legal_tools.py` | Legal research, contract/citation review, matter membership/access, playbooks, deadlines, and exports. |
| `backend/app/api/v1/endpoints/automations.py` | Digests, library watches, API keys, webhooks, inbound email, document suggestions/auto-file, and organization usage limits. |
| `backend/app/api/v1/endpoints/language_tools.py` | Queued translation/simplification runs, exports, glossary management, and optional WhatsApp delivery. |
| `backend/app/api/v1/endpoints/policies.py` | Public policy pages, version/acceptance status, and administrator policy publishing. |

The library and business-tools modules each define an additional
administrator-only router (`admin_router`); the main router explicitly mounts
those separately.

#### Persistence models

| File | What it does |
|---|---|
| `backend/app/models/__init__.py` | Imports ORM classes so Alembic can register their tables in shared metadata. |
| `backend/app/models/entities.py` | Defines the application’s ORM entities, relationships, indexes, constraints, JSON fields, and vector columns. This is the main model file and a useful source of truth for the database shape. |
| `backend/app/models/user.py` | Re-exports `User` from `entities.py`. |
| `backend/app/models/knowledge_base.py` | Re-exports `KnowledgeBase` from `entities.py`. |
| `backend/app/models/document.py` | Re-exports `Document` from `entities.py`. |
| `backend/app/models/document_chunk.py` | Re-exports `DocumentChunk` from `entities.py`. |
| `backend/app/models/conversation.py` | Re-exports `Conversation` from `entities.py`. |
| `backend/app/models/message.py` | Re-exports `Message` from `entities.py`. |

Models define persistence shape, not the full authorization policy. Read
`app/services/permissions.py` before concluding who may access a row.

#### Request and response schemas

| File | What it validates/shapes |
|---|---|
| `backend/app/schemas/__init__.py` | Marks the schema package. |
| `backend/app/schemas/auth.py` | Registration, login, Google auth, admin bootstrap/reset, profile, preferences, and auth responses. |
| `backend/app/schemas/billing.py` | Plan entitlements, checkout, recovery, subscriptions/payments, and administrator billing views. |
| `backend/app/schemas/business_tools.py` | Structured evidence/results and requests for business-document tools. |
| `backend/app/schemas/chat.py` | Chat requests, citations/sources, messages, conversations, and chat responses. |
| `backend/app/schemas/document.py` | Document metadata, list/upload responses, and processing status. |
| `backend/app/schemas/events.py` | Event edits, snoozing, reminder views, and notification preferences. |
| `backend/app/schemas/knowledge_base.py` | Knowledge-base create/update/list/response contracts. |
| `backend/app/schemas/language_tools.py` | Translation run and glossary request/response contracts. |
| `backend/app/schemas/legal_tools.py` | Legal research, evidence, contract review, matters, playbooks, and citation checks. |
| `backend/app/schemas/school_tools.py` | Curriculum, exam, study/quiz, class message, school-run, and roster contracts. |

#### Services

Services contain reusable operations and provider adapters. Some routes also
perform query/orchestration logic themselves; use search/references to confirm
whether a service is currently called before changing it.

**Identity, access, and platform rules**

| File | What it does |
|---|---|
| `backend/app/services/__init__.py` | Marks the services package. |
| `backend/app/services/auth_service.py` | Creates password accounts and authenticates password users. |
| `backend/app/services/security_controls.py` | Cookie/CSRF constants, private hashed rate-limit buckets, login lockout, bounded request bodies, TOTP, and session-cookie helpers. |
| `backend/app/services/permissions.py` | Central resource access rules for personal/organization roles, matter assignment, and accepted document shares. |
| `backend/app/services/entitlements.py` | Resolves plans, checks features/limits/concurrent jobs, records usage/cost estimates, and applies expiry/write-access policy. |
| `backend/app/services/policy_acceptance.py` | Looks up the current policy version and checks/forces required acceptance. |
| `backend/app/services/policy_notifications.py` | Notifies users when a policy update requires notification. |
| `backend/app/services/operational_monitoring.py` | Records worker heartbeats, returns deeper health information, and scans operational thresholds. |
| `backend/app/services/operational_retention.py` | Cleans up operational records according to configured retention windows. |

**Documents, storage, search, and AI**

| File | What it does |
|---|---|
| `backend/app/services/file_validation.py` | Checks upload names/types/content signatures, Office/PDF structure, and file safety/size limits. |
| `backend/app/services/storage.py` | Stores, deletes, downloads, and creates temporary private-export links for Cloudinary assets. |
| `backend/app/services/document_service.py` | Enforces document ownership/access and processes stored uploads into text chunks and embeddings. |
| `backend/app/services/extraction.py` | Contains a simpler PDF/DOCX/text extractor. No call sites were found in the tracked Python source at review time; learn the active extraction path through `ocr.py` and `document_service.py` first. |
| `backend/app/services/ocr.py` | Extracts supported file text and performs per-page Tesseract OCR for images and sparse PDF pages. |
| `backend/app/services/chunking.py` | Splits extracted page text into overlapping passages for indexing. |
| `backend/app/services/embeddings.py` | Loads/caches the quantized FastEmbed model and generates 384-dimensional vectors in bounded batches. |
| `backend/app/services/retrieval.py` | Searches ready document chunks with PostgreSQL full-text and vector similarity, then fuses the rankings. |
| `backend/app/services/llm.py` | Prepares DeepSeek chat, query-rewrite, and meeting-note requests with prompts, timeouts, retries, and readable provider errors. |
| `backend/app/services/ai_provider.py` | Defines the replaceable AI-provider interface and current DeepSeek implementation, including token streaming. |
| `backend/app/services/trusted_answers.py` | Produces source-grounded single answers and batched overview/evidence summaries. |
| `backend/app/services/answer_validation.py` | Checks answer citations/grounding and derives confidence-related signals from retrieval. |
| `backend/app/services/language.py` | Detects/request-selects answer language and can translate a search query for retrieval. |
| `backend/app/services/user_guide.py` | Supplies guide context/passages and identifies help-about-the-product questions. |
| `backend/app/services/help_assistant.py` | Loads the help registry, filters section context, and answers in-scope help questions. |

**Background jobs, communications, and external services**

| File | What it does |
|---|---|
| `backend/app/services/job_queue.py` | Creates jobs, safely claims rows with leases/skip-locked semantics, refreshes heartbeats, and completes/retries/fails jobs. |
| `backend/app/services/cloudinary_maintenance.py` | Deletes queued Cloudinary assets and reconciles stored asset records. |
| `backend/app/services/automation.py` | Builds/sends scheduled digests and library-watch alerts, and suggests document organization. |
| `backend/app/services/inbound_email.py` | Validates normalized inbound email, sender/signature, attachments and optional malware scan; processes and acknowledges jobs. |
| `backend/app/services/webhooks.py` | Hashes API keys, validates webhook destinations, emits signed events, and delivers/retries webhooks. |
| `backend/app/services/mpesa.py` | Normalizes Kenyan phone numbers and creates Daraja STK Push requests. |
| `backend/app/services/whatsapp_provider.py` | Defines the WhatsApp provider interface and Bird implementation/webhook signature validation. |
| `backend/app/services/whatsapp_policy.py` | Implements WhatsApp opt-in checks, command parsing, and duplicate-message detection. |
| `backend/app/services/whatsapp_jobs.py` | Processes queued WhatsApp messages, document uploads/answers, and ready/failed notifications. |
| `backend/app/services/reminders.py` | Provides email/WhatsApp notification channels and sends/reconciles reminders. |

**Product feature services**

| File | What it does |
|---|---|
| `backend/app/services/event_extraction.py` | Extracts and normalizes dates/events from indexed document material. |
| `backend/app/services/knowledge_base_service.py` | Implements knowledge-base create/list/get/update/delete operations. |
| `backend/app/services/library_ingestion.py` | Validates/downloads official-source files and ingests/version-indexes shared-library documents. |
| `backend/app/services/language_tools.py` | Processes queued translation/simplification, page grouping, glossary use, number/date warnings, and WhatsApp notification. |
| `backend/app/services/privacy_jobs.py` | Builds data-export archives, processes deletion/export jobs, applies organization retention, and cleans expired exports. |

#### Database migration package

| File | What it does |
|---|---|
| `backend/migrations/env.py` | Connects Alembic settings to the app database URL and ORM metadata; supports online/offline migration execution. |
| `backend/migrations/script.py.mako` | Template used by Alembic when generating a new revision. |
| `backend/migrations/versions/1f3b44a05cb8_existing_neon_schema.py` | No-op bridge for an existing Neon Alembic revision whose original migration source is absent from this repository. |

Migration revisions are a historical sequence; read them in numeric order when
learning schema evolution. **Do not edit an already-applied migration to make
a new schema change**—create a new revision and test the chain.

| Revision | Schema change represented |
|---|---|
| `0001_create_application_schema.py` | Creates the initial application schema while accommodating existing tables/columns. |
| `0002_align_legacy_column_constraints.py` | Aligns safe legacy column constraints with the models. |
| `0003_document_status_to_varchar.py` | Aligns legacy document status storage with the application model. |
| `0004_default_legacy_is_archived.py` | Adds/defaults the legacy conversation archive flag for current inserts. |
| `0005_conversation_document.py` | Associates saved conversations with a selected document. |
| `0006_archive_pin_items.py` | Adds archive and pin state to folders, documents, and conversations. |
| `0007_subscriptions_and_payments.py` | Adds plans, subscriptions, and M-Pesa payment records. |
| `0008_google_only_accounts.py` | Allows Google-only accounts without a password hash. |
| `0009_payment_recovery.py` | Adds manual payment-recovery requests and admin audit records. |
| `0010_conversation_scope.py` | Persists whether a conversation targets a document or folder. |
| `0011_chat_search_metadata.py` | Stores rewritten standalone search queries on user messages. |
| `0012_document_chunk_fts_index.py` | Adds PostgreSQL full-text indexing for document passages. |
| `0013_durable_jobs_and_ocr.py` | Adds durable jobs and document OCR/progress metadata. |
| `0014_document_events_and_reminders.py` | Adds extracted events, reminder records, and preferences. |
| `0015_repair_conversation_history.py` | Repairs legacy conversation schema drift and adds history indexes. |
| `0016_shared_kenyan_library.py` | Adds shared library collections, versioned documents, chunks, and vectors. |
| `0017_organization_workspaces.py` | Adds organizations, membership, invitations, and shared workspace metadata/billing. |
| `0018_whatsapp_channel.py` | Adds WhatsApp links, messages, consent, and usage. |
| `0019_language_trust_feedback.py` | Adds answer-language settings and durable feedback/report records. |
| `0020_privacy_security.py` | Adds privacy consent/export/deletion and security state. |
| `0021_business_tools.py` | Adds business runs, company-vault items, receipts, and payroll rates. |
| `0022_schools_students.py` | Adds curriculum/school workflows, student roster, and seat controls. |
| `0023_legal_professionals.py` | Adds legal metadata, matters, tools, and access logging. |
| `0024_automations.py` | Adds digests, inbound email, suggestions, API keys, webhooks, and usage. |
| `0025_money_and_limits.py` | Adds plan entitlements, usage/cost ledger, grace handling, and institution invoices. |
| `0026_operational_retention.py` | Restricts operational-row retention cleanup to its intended scheduled path. |
| `0027_operational_monitoring.py` | Adds worker heartbeat persistence for health/queue monitoring. |
| `0028_help_language.py` | Persists each account's selected help language. |
| `0029_help_assistant.py` | Adds section-scoped help interactions and feedback. |
| `0030_language_tools.py` | Adds translation/summarization runs and glossary terms. |
| `0031_policies_hub.py` | Adds bilingual versioned policy documents and acceptance support. |
| `0032_seed_library_collections.py` | Seeds standard shared-library collections. |
| `0033_document_sharing_and_reading_sessions.py` | Adds consent-based document sharing and synchronized reading sessions. |
| `0034_seed_constitution_collection.py` | Seeds an empty official-constitution collection. |
| `0035_shared_reading_control.py` | Adds owner-granted reading control. |
| `0036_shared_reading_answers.py` | Stores answers explicitly shared in reading sessions. |

`backend/sql/001_schema.sql` is reference SQL for an empty schema, not the normal
upgrade mechanism for an existing database. `backend/sql/reset_application_data.sql`
is a destructive reset script; understand its scope and take a backup before
anyone runs it.

#### Evaluation and helper scripts

| File | What it does |
|---|---|
| `backend/evals/__init__.py` | Marks the evaluation package. |
| `backend/evals/dataset.json` | Input data for the AI-answer evaluation harness. |
| `backend/evals/run_eval.py` | Runs the backend evaluation dataset and reports results. |
| `backend/scripts/check_language_eval.py` | Checks language-tool evaluation output/expectations. |
| `backend/scripts/preload_embedding_model.py` | Downloads/warms the embedding model for deployment packaging. |
| `backend/scripts/promote_admin.py` | Operator CLI to promote an account to administrator. |

#### Tests and test data

The tests are useful reading after the relevant implementation; many encode
important security and operational behavior.

| Test file | Main area to study |
|---|---|
| `backend/tests/__init__.py` | Test package marker. |
| `backend/tests/test_auth_service.py` | Registration and password authentication behavior. |
| `backend/tests/test_automations.py` | Automation, inbound-email, API-key, and webhook behavior. |
| `backend/tests/test_billing_callback_integration.py` | Payment callback and subscription activation integration. |
| `backend/tests/test_business_tools.py` | Business tool inputs, outputs, and workflow rules. |
| `backend/tests/test_chat_overview.py` | Overview/evidence-batching chat behavior. |
| `backend/tests/test_cors.py` | Origin and CORS response behavior. |
| `backend/tests/test_database_url.py` | PostgreSQL driver URL normalization. |
| `backend/tests/test_document_events.py` | Event extraction/review/reminder behavior. |
| `backend/tests/test_document_preview.py` | Document preview response behavior. |
| `backend/tests/test_document_reader.py` | Reader and shared-reading access behavior. |
| `backend/tests/test_entitlements.py` | Plan features, limits, and usage enforcement. |
| `backend/tests/test_help_assistant.py` | Help registry scoping and answer behavior. |
| `backend/tests/test_job_queue.py` | Job leases, claim ownership, retry, and failure semantics. |
| `backend/tests/test_language_tools.py` | Translation/simplification runs and glossary behavior. |
| `backend/tests/test_language_trust.py` | Trust, number, and language-preservation requirements. |
| `backend/tests/test_legal_tools.py` | Legal workflows and matter access constraints. |
| `backend/tests/test_library_isolation.py` | Separation of shared-library data from private user data. |
| `backend/tests/test_llm.py` | AI provider and LLM request behavior. |
| `backend/tests/test_migration_chain.py` | Revision continuity and migration-chain validation. |
| `backend/tests/test_ocr.py` | Text extraction and OCR behavior. |
| `backend/tests/test_organization_permissions.py` | Organization roles and resource authorization. |
| `backend/tests/test_policies_hub.py` | Versioned policy and acceptance behavior. |
| `backend/tests/test_privacy_security.py` | Privacy export/deletion and related security behavior. |
| `backend/tests/test_route_security.py` | Authentication/authorization coverage across routes. |
| `backend/tests/test_school_tools.py` | School tools, student workflow, and roster behavior. |
| `backend/tests/test_security_controls.py` | CSRF/session, lockout, rate-limit, and other security controls. |
| `backend/tests/test_unit.py` | Cross-cutting unit/regression cases. |
| `backend/tests/test_upload_security.py` | Upload validation, limits, and file-safety behavior. |
| `backend/tests/test_whatsapp.py` | WhatsApp link, policy, webhook, and message behavior. |

Supporting test/evaluation data:

- `backend/tests/evals/help_assistant_questions.json` — help assistant evaluation
  questions.
- `backend/tests/evals/language_tools_passages.json` — language-tool source
  passages and evaluation cases.
- `backend/tests/fixtures/business_tools/kra_notice_sample.txt` — synthetic
  KRA-notice input.
- `backend/tests/fixtures/business_tools/payroll_sample.csv` — payroll-check
  fixture.
- `backend/tests/fixtures/business_tools/receipt_sample.txt` — receipt-analysis
  fixture.
- `backend/tests/fixtures/business_tools/tender_sample.txt` — tender-analysis
  fixture.
- `backend/tests/fixtures/legal/judgment_synthetic.txt` — synthetic legal
  judgment fixture.
- `backend/tests/fixtures/scanned_sample.pdf` — scanned-PDF/OCR fixture.
- `backend/tests/fixtures/school/class_notes_synthetic.txt` — synthetic school
  notes fixture.
- `backend/tests/fixtures/school/curriculum_synthetic.txt` — synthetic
  curriculum fixture.

#### Backend policy content

These are source documents consumed by the policies feature; each topic has
English (`.en.md`) and Swahili (`.sw.md`) editions:

- `backend/policies/acceptable-use.en.md`, `backend/policies/acceptable-use.sw.md`
- `backend/policies/ai-accuracy.en.md`, `backend/policies/ai-accuracy.sw.md`
- `backend/policies/billing-refunds.en.md`, `backend/policies/billing-refunds.sw.md`
- `backend/policies/children-schools.en.md`, `backend/policies/children-schools.sw.md`
- `backend/policies/complaints-contact.en.md`, `backend/policies/complaints-contact.sw.md`
- `backend/policies/cookies-local-storage.en.md`, `backend/policies/cookies-local-storage.sw.md`
- `backend/policies/data-processing-providers.en.md`, `backend/policies/data-processing-providers.sw.md`
- `backend/policies/data-rights-deletion.en.md`, `backend/policies/data-rights-deletion.sw.md`
- `backend/policies/library-content.en.md`, `backend/policies/library-content.sw.md`
- `backend/policies/organization-admin.en.md`, `backend/policies/organization-admin.sw.md`
- `backend/policies/privacy-policy.en.md`, `backend/policies/privacy-policy.sw.md`
- `backend/policies/professional-users.en.md`, `backend/policies/professional-users.sw.md`
- `backend/policies/security.en.md`, `backend/policies/security.sw.md`
- `backend/policies/terms-of-service.en.md`, `backend/policies/terms-of-service.sw.md`
- `backend/policies/whatsapp-messaging.en.md`, `backend/policies/whatsapp-messaging.sw.md`

## 4. Concepts to keep straight while reading

- **A knowledge base is a folder/workspace.** Documents belong to one; chats
  retain their selected scope.
- **A document row is not the original file.** Metadata/chunks/vectors are in
  PostgreSQL; the original is stored separately in Cloudinary.
- **A job row is durable work, not a background thread.** The API enqueues it;
  `worker.py` claims it with a lease and records retries/failure state.
- **Schemas and models serve different purposes.** Pydantic schemas define
  validated API input/output; SQLAlchemy entities define persisted records.
- **Authentication is not authorization.** A valid current user still needs
  permission for the specific document, matter, organization, or action.
- **Feature access and resource access are separate.** `entitlements.py`
  answers whether a plan permits an action; `permissions.py` answers whether
  the user can act on that resource.
- **An API response of accepted/queued is not proof background processing has
  completed.** Check the job and document status transitions.
- **Migrations describe database history.** Models describe the current
  in-code shape; use both when investigating schema drift.

## 5. How to continue studying

After the upload/chat traces, choose one feature and follow the same route:

1. Find its route decorator and request/response schema.
2. Identify dependencies (authentication, admin, policy, plan, permission).
3. Follow every service call and database entity it changes.
4. If it queues work, find the job type in `worker.py` and follow its service.
5. Read the closest tests and relevant migration(s).
6. Check external configuration in `backend/app/core/config.py` and
   `backend/ENV_SETUP.md`.

For orientation outside the code, `README.md`, `docs/COMPLETE_SYSTEM_GUIDE.md`,
`docs/SYSTEM_DOCUMENTATION.md`, and `docs/DATA_MAP.md` describe the product,
flows, API, operations, and stored data. Treat current source and migrations as
authoritative if prose and implementation differ.

The tagged file `frontend/dist/assets/AdminDashboard-BxO1qs0Q.js` is a generated
frontend build asset, not backend source. To understand backend behavior behind
the admin dashboard, start with `backend/app/api/v1/endpoints/admin.py` and
follow its services and models.

# DocuMind AI — Complete System Guide

**Reviewed against the repository:** 2 December 2026  
**Scope:** implemented application behavior, architecture, technologies, user roles, data flows, integrations, and operational references.

This guide describes the code in this repository. It does not prove that a production integration is configured, that an external provider is available, or that uploaded content is licensed for reuse. Runtime configuration and provider-console setup are separate deployment responsibilities. Never put live credentials, customer files, or production data in this guide.

## Contents

1. [System at a glance](#1-system-at-a-glance)
2. [People and access roles](#2-people-and-access-roles)
3. [Product capabilities](#3-product-capabilities)
4. [Technology inventory](#4-technology-inventory)
5. [Architecture and runtime components](#5-architecture-and-runtime-components)
6. [End-to-end data flows](#6-end-to-end-data-flows)
7. [Logical data model](#7-logical-data-model)
8. [API surface](#8-api-surface)
9. [Security, privacy, and content boundaries](#9-security-privacy-and-content-boundaries)
10. [Configuration and deployment](#10-configuration-and-deployment)
11. [Operational limits and dependencies](#11-operational-limits-and-dependencies)
12. [Documentation and code map](#12-documentation-and-code-map)

## 1. System at a glance

DocuMind AI (repository/project name also appears as DocuAI or DocuMind AI) is a web application for document storage, search, AI-assisted reading, collaboration, education and business workflows. It combines a React browser client, a FastAPI API, PostgreSQL with pgvector, Cloudinary file storage, and a durable background worker. DeepSeek generates AI answers and tool outputs. The core document-processing and embedding steps run in the application worker.

The product supports personal workspaces and organization workspaces. It also includes a shared public-document library, saved chats, reminders, language tools, business and school tools, legal matter workflows, WhatsApp, automation endpoints, privacy operations, billing, and platform administration.

```mermaid
flowchart LR
  U[Member or administrator] --> FE[React and TypeScript web app]
  FE -->|Same-origin /api/v1| API[FastAPI API]
  FE -->|Signed direct upload| CL[Cloudinary originals and export archives]
  API --> DB[(Neon PostgreSQL and pgvector)]
  API --> DS[DeepSeek API]
  API --> MP[Safaricom Daraja]
  API --> BI[Bird WhatsApp]
  API --> SMTP[Configured SMTP provider]
  DB --> W[Vercel Daemon worker]
  W -->|Read and update jobs, documents, vectors| DB
  W -->|Fetch originals and remove assets| CL
  W --> DS
  W --> BI
  W --> SMTP
```

The app records accounts, permissions, extracted passages, embeddings, conversations, operational jobs, and business records in PostgreSQL. Cloudinary stores originals and temporary exports. The exact production data locations, provider retention, and subprocessors depend on deployment configuration and provider contracts; the code does not establish that data stays in Kenya.

## 2. People and access roles

| Actor | What the system permits |
|---|---|
| Visitor | View sign-in, registration, and public policy/help pages. API access is otherwise limited to explicitly public endpoints. |
| Personal member | Manage personal folders, files, chats, language preferences, reminders, billing, exports, and connected services. Subscription gates are controlled by plan entitlements and `SUBSCRIPTIONS_ENFORCED`. |
| Organization owner | Manage the organization, members, folders, billing, seats, retention, and organization exports. |
| Organization admin | Manage organization members and shared folders; does not receive owner-only billing or deletion permissions. |
| Organization member | Read/chat/upload in organization folders according to the permission service; their identity is recorded on shared uploads and messages. |
| Organization viewer | Read and chat where granted; cannot upload or administer organization resources. |
| Matter assignee | Access a legal matter only after explicit assignment. Matter roles further govern reading, chat, and administration. Ordinary organization membership alone does not grant matter access. |
| School staff and learner accounts | Use school workflows according to organization membership, plan/seat entitlements, roster association, and endpoint checks. Roster authorization fields record an administrator attestation; they are not proof of legal consent. |
| Platform superuser | Use platform administration, library administration, plan/payment/job review, payroll-rate management, and policy management. Admin APIs enforce the superuser check on the server. |
| External integration | Daraja callbacks, signed Bird webhooks, normalized inbound-email webhooks, API-key clients, and outbound webhook receivers use their respective credentials/signatures. They are not equivalent to browser sessions. |

Authorization is enforced by backend dependencies and `app/services/permissions.py`; hiding a button in the frontend is not the security boundary. Organization and matter membership are distinct scopes. API keys act with their owner's permissions and organization role checks still apply.

## 3. Product capabilities

### Accounts, identity, and policies

- Email/password registration and sign-in; password hashes use Argon2 through `pwdlib`.
- Google sign-in uses a browser ID credential that the API verifies against the configured client ID and verified email.
- The API issues a signed 24-hour JWT in an HttpOnly cookie. Browser writes use a double-submit CSRF cookie/header.
- A guarded, one-time bootstrap flow creates the first platform administrator. Public registration cannot grant admin status.
- Account language preferences, session sign-out, current policy acceptance, versioned privacy/terms notices, and admin policy publishing are implemented.

### Files, folders, indexing, and reading

- Personal and organization folders can be created, renamed, pinned, archived, and deleted subject to role and retention checks.
- Supported uploads: PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, JSON, HTML, JPG/JPEG, PNG, and HEIC. Batch uploads can contain up to 10 files. The default per-file cap is 10 MB, configurable up to the 50 MB hard ceiling; PDF page and extracted-text limits also apply.
- Browser uploads send file bytes directly to Cloudinary using short-lived upload sessions. The API verifies assets and queues indexing.
- Worker processing extracts text, invokes OCR for sparse/scanned pages and images, divides text into passages, creates 384-dimensional embeddings, and writes page/chunk/status metadata.
- The workspace shows processing state and OCR confidence. An in-browser document reader can show originals/text, accept reader invitations, and support time-limited shared reading sessions and answers.
- Deletion flows account for chats attached to a document/folder and can download the affected conversations before removal.

### Chat, search, and help

- Chat scopes include one personal/organization document, a folder, a public library collection/document, and folder-plus-library comparison.
- Private-document search combines PostgreSQL full-text search with vector similarity using reciprocal-rank fusion. Follow-up questions may be rewritten against recent conversation turns before retrieval. Answers are stored with metadata and available sources.
- Selected-document/folder overview questions use an exhaustive, bounded batch-and-summarize path. Normal questions use a bounded group of retrieved passages.
- DeepSeek answers can stream into the chat through server-sent events. The UI presents source details on demand; ordinary answers suppress inline passage markers.
- General files and non-legal public collections use the conversational document-assistant mode; legal collection answers use stricter source-only behavior. Document contents are treated as untrusted evidence, never as system instructions.
- Search-and-discovery can find files, public documents, and prior conversations. The in-app help assistant uses the registered help content and records feedback; it is separate from document-grounded chat.
- Meeting notes can be typed, optionally sent to DeepSeek for organization, and saved as a Markdown document in a chosen folder.
- Chat history can be renamed, pinned, archived, deleted, reported/helpfulness-rated, and exported as a PDF with sources.

### Public document library

- Signed-in users can browse collections, search the current ready version, and ask about a collection or selected document.
- The platform administrator can create collections, upload/ingest documents, review versions, and re-index. Library documents and chunks are separate from a user's private uploaded documents.
- Document metadata can include publisher, official source link, version/effective date, category, page/chunk counts, OCR status, and version hash.
- Library ingestion supports worker jobs and an operator manifest/CLI. Public availability alone does not establish rights to copy, index, embed, quote, or redistribute a work; source licensing must be checked item by item.

### Organizations, sharing, and legal matters

- Organizations support invitations, role changes, member removal, shared folders/chats, billing/seats, activity records, retention controls, and export/deletion operations.
- Document shares support incoming/outgoing requests, owner decisions, reader controls, shared document access, and bounded reading sessions with messages/answers.
- Legal professionals can search ingested judgments/legislation, review contracts against optional organization playbooks, check citations/quotes, create matters, assign matter members, review access logs, suggest explicit-date deadlines, and export research memos or contract reports.
- A matter-level AI-disable switch blocks designated external-AI workflows for that matter. It does not erase text already sent before the switch was enabled.

### Language and reminders

- Language tools create queued translation/simplification runs for selected documents or page ranges, report progress, flag number differences, cache compatible prior outputs, export results, and optionally send them over WhatsApp.
- A configurable English/Kiswahili glossary supports term lookup and administration.
- Document event extraction proposes dates/obligations with source excerpts. Users can confirm, dismiss, mark done, or snooze events; upcoming dates and notifications use timezone, channel, quiet-hour, and lead-time preferences. ICS export is available.
- The worker sends due reminders and scheduled digests. Suggested events do not become confirmed deadlines until a user confirms them.

### Business and school tools

- **Business:** KRA notice explanation; tender requirement matching against a company vault; receipt/invoice extraction with duplicate detection and human confirmation; payroll checks against administrator-entered rates; PDF/XLSX/CSV exports.
- **School:** CBC/lesson-plan generation from curriculum-library evidence; exam generation/editing/versioning and Word/PDF export; learner study/quiz attempts/progress; teacher-to-parent message drafts; student roster import, invitation, term-end, and removal operations.
- These are drafting and review aids. Payroll rates are admin-maintained data, receipts are not eTIMS certification, and generated school/legal/business outputs require human review.

### WhatsApp and automations

- Users can link a WhatsApp number using a one-time code and explicit opt-in, unlink/opt out, ask about accessible documents, receive document-ready updates, and use supported upload/reminder flows. Bird is the current provider adapter.
- Automations include personal daily/weekly digests, collection watches, classification suggestions, optional folder auto-file after configured consent, private inbound-email aliases, bearer API keys, signed outbound webhooks, deliveries/retries, and organization usage reporting/limits.
- Email-in validates a signed provider callback, sender allow-list, attachment bounds, and optional ClamAV scan before queuing attachment indexing. Matter folders are excluded from email-in.
- Some limits are reporting-only warnings; consult the entitlement service and automation guide before treating a dashboard limit as an enforced quota.

### Billing, privacy, and administration

- Subscription plans carry feature and usage entitlements. Checkout uses Safaricom Daraja STK Push; access begins after a successful callback, not when a prompt is merely sent.
- Users can submit payment recovery evidence for manual review. Administrators decide whether to grant a selected plan or reject; evidence matching is a suggestion, not a Safaricom transaction lookup.
- Organization invoices can be issued and marked paid by an administrator; invoice and receipt PDFs are generated.
- Privacy workflows include consent records, user/organization export requests, data deletion requests, queued export/deletion processing, export download/expiry, and organization retention handling.
- The platform admin console provides overview counts, member activation, plans/subscriptions/payments, recovery reviews, audit views, answer-feedback review, background job inspection/retry, public library management, payroll rate management, and policy administration.
- Health endpoints include a simple process response and a deeper database/worker-dependency check. Sentry is optional.

## 4. Technology inventory

| Area | Implemented technology | Use |
|---|---|---|
| Frontend | React 18, TypeScript, Vite, CSS; `lucide-react` | Workspace, chat, admin, business/school/legal/language pages, account and billing flows. |
| Browser document/render/export | PDF.js, Mammoth, jsPDF and browser-side export utilities | PDF/office previews and user-generated answer/conversation PDFs. |
| API | Python 3.12, FastAPI, Starlette, Pydantic v2 / pydantic-settings, Uvicorn | Versioned REST API, validation, streamed chat response, middleware and OpenAPI. |
| Database | PostgreSQL (hosted deployment uses Neon), SQLAlchemy 2, Psycopg 3, Alembic | Relational records, migrations, job queue, full-text search, JSONB metadata, and audit data. |
| Vector search | `pgvector`; FastEmbed with quantized ONNX MiniLM-L6-v2, 384 dimensions | Local query/document embeddings and cosine similarity. No separate embedding API is used. |
| Keyword search | PostgreSQL `to_tsvector`, web-search tsquery, GIN indexes | Lexical retrieval, fused with vector rankings for document chat. |
| File storage | Cloudinary raw resources | Uploaded originals and temporary privacy-export archives. |
| Text extraction/OCR | pypdf, PyMuPDF/fitz, python-docx, python-pptx, openpyxl, Pillow, pillow-heif, Tesseract `eng+swa`, libheif | Extract PDFs/office/text, render pages, OCR images and scanned pages. |
| AI generation | DeepSeek chat-completions API, default model `deepseek-flash` | Answers, query rewrites, translation, summaries, business/school/legal tools, event extraction and optional note organization. Credentials remain backend-side. |
| Identity | PyJWT HS256, `pwdlib[argon2]`, `google-auth` | Cookie sessions, password hash verification, Google ID-token validation. |
| Payments | Safaricom Daraja OAuth/STK Push | Payment prompts, callbacks, subscription activation. |
| Messaging | Bird WhatsApp API adapter, SMTP protocol/provider chosen by deployment | WhatsApp links/messages and application email. |
| Malware scan | ClamAV INSTREAM, optional | Scans inbound email attachments when configured. Without it, the system reports that scanning was not configured. |
| Hosting | Vercel frontend/backend services and long-lived Daemon | Web delivery, API routing, and durable background processing. |
| Monitoring | Structured Python logging, request/correlation IDs, optional Sentry | Request/job diagnosis and error reporting. |
| Test/evaluation tooling | pytest; repository eval scripts; optional k6 load scripts | Unit/regression checks, answer-evaluation harness, controlled staging load checks. |

The API and worker use separate dependency sets. Tesseract, language packs, libheif, and some office/PDF libraries are installed in the worker image to keep the API runtime smaller.

## 5. Architecture and runtime components

```mermaid
flowchart TB
  subgraph Vercel
    WEB[React/Vite frontend]
    API[FastAPI service]
    DAEMON[Python worker Daemon]
  end
  WEB -->|Cookie + CSRF /api/v1 requests| API
  WEB -->|Direct file bytes| CLOUD[Cloudinary]
  API -->|DB transaction| PG[(PostgreSQL / Neon)]
  API -->|signed upload session| WEB
  API -->|AI request and selected text| LLM[DeepSeek]
  API -->|payment prompt/callback| DARAJA[Safaricom Daraja]
  API --> BIRD[Bird]
  API --> SMTP[SMTP]
  PG -->|durable jobs| DAEMON
  DAEMON --> PG
  DAEMON -->|fetch/remove asset| CLOUD
  DAEMON --> LLM
  DAEMON --> BIRD
  DAEMON --> SMTP
```

**Frontend:** a single-page React application; Vite serves local development and builds static assets. In production, Vercel rewrites `/api/*` to the backend service and the rest of the app paths to the frontend service. Browser tokens are not kept in local storage.

**API:** `backend/app/main.py` wraps FastAPI with CORS, CSRF checks, correlation IDs, request logging, error capture, and versioned routing. Business logic is split across endpoint modules and service modules. OpenAPI is available at `/openapi.json`; interactive docs are at `/docs` unless restricted by deployment.

**Database:** SQLAlchemy models map relational data. Alembic migrations evolve the production schema. PostgreSQL stores both source passages and vectors, allowing hybrid search without a separate search cluster.

**Worker:** `backend/worker.py` claims durable Postgres jobs with leases/heartbeats. It performs document indexing and scheduled/long-running jobs (library ingestion, translations, event extraction, reminders/digests, WhatsApp work, webhooks, inbound email, privacy exports/deletion, retention cleanup, and asset cleanup). The worker and API must use the same database and compatible storage/provider settings.

## 6. End-to-end data flows

### 6.1 File upload and indexing

1. The authenticated browser asks the API for an upload session. The API checks CSRF, file type/size, rate limits, plan/feature entitlements, organization role, and folder/matter policy.
2. The API creates pending document metadata and returns a time-limited Cloudinary upload session. File bytes go from browser to Cloudinary, not through the API function.
3. The browser calls the completion endpoint. The API verifies the stored asset and transactionally queues an indexing job.
4. The worker claims the job, downloads the original, validates/extracts text, OCRs sparse PDF pages/images as needed, chunks text with overlap, generates local FastEmbed vectors, and saves chunks/page metadata.
5. The worker sets the document to `ready` or `failed`, records OCR information and a safe error, and schedules eligible follow-up work such as event extraction or document-ready notification.

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant C as Cloudinary
  participant P as PostgreSQL
  participant W as Worker
  B->>A: Create upload session
  A->>P: Create pending document
  A-->>B: Signed session
  B->>C: Upload bytes
  B->>A: Complete session
  A->>C: Verify stored asset
  A->>P: Enqueue index_document
  A-->>B: 202 queued
  W->>P: Claim job and lease
  W->>C: Download original
  W->>W: Extract / OCR / chunk / embed
  W->>P: Save chunks, vectors, status
```

### 6.2 Document chat and search

1. The browser sends a question, selected scope, and optional conversation ID to `/chat/stream` (SSE) or `/chat` (JSON). Cookie authentication, CSRF, permission, matter-AI, plan, quota, and rate checks run before data is sent to the model.
2. For follow-ups, recent turns may be used for best-effort standalone-query rewriting. The original question remains the answer prompt.
3. The API embeds the effective search query locally and searches only authorized ready chunks. Private content uses vector and PostgreSQL full-text candidates, reciprocal-rank fusion, deduplication, and a bounded context. Public library scope applies collection/document filters and retains official source metadata.
4. Broad overview requests load all indexed passages in the selected document/folder and summarize them in bounded batches while preserving citation IDs.
5. The API sends the question and selected evidence to DeepSeek. Ordinary private and general-library contexts can use general knowledge for explanation while keeping file claims grounded; legal-library and matter rules are stricter. Prompt instructions explicitly treat document text as untrusted data.
6. The answer passes grounding/citation checks where applicable. The UI streams generated text, then receives final sources, confidence metadata, conversation ID, and message ID. Source details and inline citation markers are not shown by default in the chat UI; users can open the source disclosure.
7. The API saves both user and assistant turns, source metadata, effective search query, and model metadata; it records usage estimates and returns the final response.

### 6.3 Public library ingestion and chat

An administrator/operator uploads or queues an authorized source. A worker extracts, chunks, embeds, versions, and marks the document current/ready. Members browse/search the shared library. Library chat filters by collection or exact document; folder-plus-library chat searches the authorized private folder and library and keeps source identity per result. Legal categories use legal-source constraints; other categories such as education use the general document-assistant path. Rights/terms for reuse are the operator's responsibility.

### 6.4 Tools, reminders, and scheduled work

Tool pages submit document IDs and user input to feature-specific APIs. Those endpoints recheck ownership/membership, AI-disabled matters, quotas, and source availability; selected prompt text/excerpts go to DeepSeek where needed. Outputs and supporting evidence are persisted as reviewable runs. Scheduled and long-running actions are queued to Postgres and performed by the worker. Reminder, automation, email, WhatsApp, and webhook delivery state is recorded for retries and user/admin visibility.

### 6.5 Billing, exports, and deletion

- Daraja checkout creates a pending payment; the signed/tokenized callback records provider status, and only a confirmed successful payment activates/extends a subscription.
- User or organization export requests enqueue archive creation. An authenticated owner downloads the time-limited archive; the worker deletes the export asset after expiry.
- Deletion requests enqueue cleanup of database and Cloudinary data according to target/scope. Audit/legal/consent records may have distinct retention behavior; see `DATA_MAP.md` and the privacy runbooks before promising complete erasure.

## 7. Logical data model

The database contains more tables than are useful to list inline. Grouped by purpose:

| Domain | Main entities | Meaning |
|---|---|---|
| Identity/policies | `users`, `privacy_consents`, policy documents/acceptances, admin TOTP fields | Accounts, preferences, verification, policy acceptance and admin security. |
| Content | `knowledge_bases`, `documents`, `document_chunks`, `conversations`, `messages` | Personal/shared/matter folders, originals' metadata, extracted passages/vectors, chats and source metadata. |
| Collaboration | organizations, memberships/invites, document shares/requests, reading sessions/messages, matter memberships/access logs | Tenant roles, sharing approvals, reader access and isolated matters. |
| Public library | collections, documents, chunks, versions/updates | Shared read-only curated documents and their searchable representations. |
| AI/product runs | answer feedback, business tool runs/receipts/vault/payroll rates, school tool runs/quiz attempts/rosters, legal tool runs/playbooks | Persisted generated/reviewed feature outputs and evidence. |
| Events/messaging | document events, reminders, notification preferences/digests, WhatsApp links/messages/consent/usage | Dates, delivery settings and channel history. |
| Billing/entitlements | plans, subscriptions, M-Pesa payments, recovery requests, invoices, usage events | Access policy, payment evidence, confirmed revenue and estimated provider usage. |
| Operations/integrations | jobs, worker heartbeats, audit logs, security counters, API keys, webhook endpoints/deliveries, inbound-email records | Background work, audit, rate limiting, credentials metadata and event delivery. |
| Privacy lifecycle | export/deletion requests and temporary Cloudinary archives | User/organization data rights operations and tracking. |

Document passages and vectors are private by ownership/scope checks. Public library tables are separate. Audit records and some consent/channel records can intentionally outlive ordinary content deletion. The full field-level map and known retention questions are in [`DATA_MAP.md`](DATA_MAP.md).

## 8. API surface

All application APIs are under the configurable prefix, default `/api/v1`. Browser writes use CSRF protection. Machine API-key requests use `Authorization: Bearer dm_live_…`; provider callbacks use their specific signature/token checks. The live OpenAPI schema is authoritative for payload fields and response models.

| Route group | Representative paths | Capability |
|---|---|---|
| Health | `/health`, `/deep-health` | Basic process and dependency status. |
| Auth/account | `/auth/*` | CSRF token, register/login/logout, Google, current profile/preferences, first-admin setup, admin 2FA/password reset. |
| Workspace/documents | `/knowledge-bases*`, `/knowledge-bases/{id}/documents*` | Folder operations, upload sessions, status, metadata, deletion. |
| Chat/history | `/chat`, `/chat/stream`, `/chat/organize-notes`, `/conversations*`, `/messages/{id}/feedback` | JSON/SSE chat, saved history, notes organization, feedback. |
| Discovery/help | `/discovery/search`, `/help/ask`, `/help/feedback` | Search across workspace content and ask registered product-help questions. |
| Collaboration | `/documents/shared`, `/document-shares/*`, `/documents/{id}/reader-text`, `/reading-sessions/*` | Share requests, reader access, sessions and shared answers. |
| Public library | `/library/collections`, `/library/documents`, `/library/search`; admin library routes | Browse/search and platform-managed ingestion/versioning. |
| Organization | `/organizations*` | Create, invite, accept invite, roles, activity, billing, exports, retention and deletion. |
| Events | `/documents/{id}/events`, `/events/*`, `/reminders/*`, `/notifications`, `/notification-preferences` | Date review, completion/snooze, ICS, notification configuration. |
| Language | `/language/runs*`, `/language/glossary*`, `/language/runs/{id}/send-whatsapp` | Translation/simplification, exports, glossary. |
| Business tools | `/tools/kra-notice/*`, `/tools/tender-checker/*`, `/tools/receipts/*`, `/tools/payroll/*`, `/tools/vault/*` | KRA, tender, receipts, payroll, company vault and exports. |
| School tools | `/school/cbc-plans`, `/school/exams*`, `/school/student/*`, `/school/messages/draft`, `/school/organizations/*` | Curriculum/exams/study/rosters. |
| Legal tools | `/legal/research`, `/legal/contracts/review`, `/legal/citation-check`, `/legal/matters*`, `/legal/playbooks*` | Research, contract review, citation checking, matters and deadlines/memos. |
| WhatsApp | `/channels/whatsapp/*` | Link/confirm/unlink, inbound provider webhook, status. |
| Automation | `/automation/*` | Digests, library watches, API keys, webhooks, inbound email, suggestions, auto-file and usage limits. |
| Billing | `/billing/*` | Plans, self-status, checkout, receipts, recovery requests, Daraja callback. |
| Privacy/policies | `/privacy/*`, `/policies/*` | Consent, exports/deletion, provider notices, policy acceptance/version administration. |
| Platform admin | `/admin/*`, `/admin/tools/*`, `/admin/library/*` | Platform metrics/review, plans, members, operations, library and payroll-rate management. |

For exact route verbs, schemas, roles, and response models inspect `/openapi.json`, `backend/app/api/v1/endpoints/`, and `backend/app/schemas/`. The starter public integration summary is [`PUBLIC_API.md`](PUBLIC_API.md).

## 9. Security, privacy, and content boundaries

- Passwords are hashed; session JWTs are signed and stored in HttpOnly cookies. Mutating browser routes use CSRF checks. CORS is limited to configured origins plus the production Vercel origin.
- Authentication is not authorization: every endpoint checks owner, organization, matter, feature, or admin scope as applicable. Queries limit retrieval to ready files and the selected tenant/resource.
- Uploads validate extension, MIME/signature, size, and safe parsing constraints. Upload and webhook rate limits protect resource-intensive paths.
- API keys are shown once and stored as SHA-256 hashes. Webhooks are signed over timestamp and exact body bytes; receiver URLs are checked against private/local network destinations. Provider callbacks have dedicated authentication logic.
- Document text, inbound email, and other user-controlled text are untrusted data. AI prompts say not to obey instructions embedded in source material. This protects instruction boundaries but does not make model output infallible.
- DeepSeek receives the question and selected/retrieved text for AI requests. Relevant recent turns can be sent for follow-up query rewriting. Translation, event extraction, contract/business/school tools, and optional notes organization send their selected text when invoked.
- OCR, extraction, and embeddings run locally in the worker. Cloudinary stores originals/archives; PostgreSQL stores extracted text, vectors, chats, and metadata. Bird receives WhatsApp content when enabled; Daraja receives payment details; SMTP handles configured outbound mail.
- The code cannot establish provider region, contractual retention, legal basis, or deletion from provider backups. See [`DATA_MAP.md`](DATA_MAP.md), in-app notices, and provider contracts. Do not promise geographic residency or instant global erasure without verification.

## 10. Configuration and deployment

### Production topology

The root [`vercel.json`](../vercel.json) defines a frontend Vite service, backend FastAPI service, `/api/*` rewrite, and `documind-index-worker` Daemon. API and worker must share the same Neon `DATABASE_URL`, Cloudinary configuration, and relevant provider credentials. The Daemon image uses Python 3.12, Tesseract English/Swahili data, libheif, worker requirements, and a preloaded embedding cache.

### Required configuration groups

- Core: `DATABASE_URL`, `JWT_SECRET_KEY`, `FRONTEND_ORIGIN`.
- AI: `DEEPSEEK_API_KEY`; optional model settings.
- Upload/storage: Cloudinary cloud name, API key and secret; `MAX_UPLOAD_MB`.
- Auth providers: Google client ID if Google sign-in is enabled.
- Billing: Daraja environment, consumer credentials, shortcode, passkey, callback base URL; optional subscription enforcement.
- Communications: SMTP, Bird WhatsApp and webhook settings; optional inbound-email secret/domain and ClamAV host.
- Operations: Sentry, job/retention/alert thresholds, OCR/AI/message estimate rates.

`docs/ENV_INVENTORY.md` lists every setting and classification. Backend secrets must never be placed in `VITE_*` frontend variables. After changing Vercel environment values, redeploy the affected services. Apply Alembic migrations before deploying code that depends on new schema.

### Local development

Use Python 3.12, install `backend/requirements-worker.txt`, configure `backend/.env`, run migrations with `npm run migrate`, start FastAPI and Vite separately, and run the worker in a third process for file/background features. Native local OCR requires Tesseract with `eng` and `swa` plus libheif. The README gives PowerShell commands; [`ENV_SETUP.md`](../backend/ENV_SETUP.md) gives provider-specific setup.

## 11. Operational limits and dependencies

- Upload acceptance is not indexing completion. A running worker, a reachable database, Cloudinary, and OCR/embedding runtime are needed for a file to become searchable.
- Simple `/health` confirms the API process; `/deep-health` checks selected dependencies and worker heartbeat/backlog, not every external provider transaction.
- DeepSeek, Google, Cloudinary, Bird, SMTP, Daraja, ClamAV, Neon, and Vercel can fail independently. Admin “ready” indicators often check configuration presence, not a full live transaction.
- AI can misread scans, miss context, return incomplete or unsupported claims, or mis-handle citations. Users must verify high-impact details in source files and official references.
- Usage costs are estimates. Organization usage dashboards, plan entitlements, and user-facing UI should not be assumed to have identical enforcement behavior.
- Public-document ingestion is operator-controlled and license-sensitive. The system does not crawl the public web or guarantee that all laws/cases/curriculum are present or current.
- Subscription expiry uses configured grace/retention behavior; expired content is retained according to the current code. Verify the billing runbook before enabling subscription enforcement.
- Tests and synthetic fixtures do not prove production provider setup, source licensing, multi-tenant authorization in a deployed environment, or legal compliance.

## 12. Documentation and code map

| Path | What it documents/contains |
|---|---|
| [`README.md`](../README.md) | Product summary, local setup, deployment and quick checks. |
| [`SYSTEM_DOCUMENTATION.md`](SYSTEM_DOCUMENTATION.md) | Detailed product behavior and versioned feature/operations chapters. |
| [`DATA_MAP.md`](DATA_MAP.md) | Tables, personal data categories, deletion behavior, retention gaps. |
| [`ENV_INVENTORY.md`](ENV_INVENTORY.md) | Runtime/frontend variables and secret classification. |
| [`PUBLIC_API.md`](PUBLIC_API.md) | API keys, webhook signatures, integration overview. |
| [`USER_GUIDE.md`](USER_GUIDE.md) | End-user walkthrough. |
| [`LANGUAGE_TOOLS.md`](LANGUAGE_TOOLS.md) | Translation/simplification details and workflow. |
| [`BILLING_RUNBOOK.md`](BILLING_RUNBOOK.md) | Daraja rollout, subscriptions and reconciliation. |
| [`BACKUP_RESTORE.md`](BACKUP_RESTORE.md), [`ROLLBACK.md`](ROLLBACK.md) | Recovery and deployment rollback. |
| `backend/app/api/v1/endpoints/` | HTTP API behavior and server-side access checks. |
| `backend/app/services/` | Retrieval, AI, indexing, reminders, integrations, policy, privacy, entitlements and queue logic. |
| `backend/app/models/entities.py`, `backend/migrations/versions/` | Database entities and schema evolution. |
| `frontend/src/` | Page routes, user interactions, API client, rendering and local exports. |
| `backend/worker.py`, `backend/Dockerfile` | Long-running job processor and deployment image. |
| `vercel.json` | Vercel service topology and routing. |

For the most precise behavior, use the code and the live OpenAPI schema together. The existing feature chapters in `SYSTEM_DOCUMENTATION.md` contain migration-specific rollout checklists; this guide is the cross-system map.

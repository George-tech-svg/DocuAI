# DocuMind AI — System Documentation

**Document purpose:** a practical guide to the product, features, architecture, setup, and operational limits currently represented in this repository.

**Last reviewed:** 2 December 2026

For the cross-system user, technology, architecture, and data-flow map, start with the [Complete System Guide](COMPLETE_SYSTEM_GUIDE.md). This document contains the longer feature-specific and migration/operations chapters.

> This guide describes the code in this repository. A feature can be implemented here and still need valid provider credentials, a database migration, a Vercel redeploy, or setup in a provider console before it works in production. No secret values belong in this document.

## Contents

1. [Product summary](#1-product-summary)
2. [People and permissions](#2-people-and-permissions)
3. [What users can do](#3-what-users-can-do)
4. [What administrators can do](#4-what-administrators-can-do)
5. [How the system is built](#5-how-the-system-is-built)
6. [Data stored](#6-data-stored)
7. [API reference](#7-api-reference)
8. [Third-party services](#8-third-party-services)
9. [Environment configuration](#9-environment-configuration)
10. [Deployment and database setup](#10-deployment-and-database-setup)
11. [Security and privacy behavior](#11-security-and-privacy-behavior)
12. [Limits and known operational considerations](#12-limits-and-known-operational-considerations)
13. [Repository map](#13-repository-map)
14. [Operational checklist](#14-operational-checklist)
15. [Phase 6: language, grounding, confidence, and feedback](#phase-6-language-grounding-confidence-and-feedback)
16. [Phase 9: schools and students](#phase-9-schools-and-students)
17. [Phase 10: legal professionals](#phase-10-legal-professionals)

## 1. Product summary

DocuMind AI is a web application for organizing documents and asking questions grounded in their contents. A member creates a private folder (called a knowledge base), uploads a supported document, waits for it to be indexed, then chats either about one selected document or across all ready documents in that folder. Conversations retain their search scope, and answers and conversations can be exported as PDFs.

The repository also includes email/password and Google authentication, a one-time first-administrator setup, a platform administration console, subscription plans, and Safaricom Daraja STK Push payment handling. Billing and account gating are configurable; a feature appearing in the interface does not by itself mean its external credentials and live merchant setup are ready.

### Main user journey

1. Register with an email and password, or continue with Google.
2. Sign in; the app keeps a signed session until sign-out or token expiry.
3. Create a folder in the workspace and upload up to 10 separate PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, JSON, HTML, JPG/JPEG, PNG, or HEIC files per batch (10 MB per file by default).
4. The browser sends file data directly to Cloudinary. The API verifies each stored file, queues indexing in PostgreSQL, then returns HTTP 202. The Vercel Daemon extracts text, runs OCR when needed, and builds search vectors. Follow the processing stage until the document becomes **Ready**.
5. Select a document or its folder, choose **This document** or **This folder**, ask a question, and review the answer. Source passages are available from the answer's collapsed **Show source(s)** disclosure.
6. Reopen saved conversations with their original scope or download an answer or conversation as a PDF.

Without a selected scope, the chat area explains both modes and how to find files. Folder scope requires at least one ready document. On desktop, the welcome message points to the left sidebar; on mobile, it tells the member to open the folder button at the top.

## 2. People and permissions

| Role | Capabilities |
|---|---|
| Visitor | View the sign-in/create-account screens and legal pages. |
| Member | Manage their own folders, documents, conversations, account settings, and billing details. Chat and upload access can optionally require an active paid subscription. |
| Platform administrator | All member functions plus platform overview, recent activity, member controls, subscription plan management, subscription review, payment review, and background-job monitoring/retry. |

There is a one-time bootstrap flow for the **first and only** super administrator. It uses a server-side `ADMIN_BOOTSTRAP_CODE`, serializes concurrent attempts, and closes once an administrator exists. Public registration cannot grant administrator privileges. The small account-tools dot at the upper-right of the sign-in screen opens administrator sign-in and, while available, first-administrator setup on desktop and mobile.

The admin dashboard’s integration indicators report whether required configuration values/dependencies are present. They are configuration checks, not live end-to-end tests of Google, DeepSeek, Cloudinary, or Daraja.

## 3. What users can do

### 3.1 Accounts and sessions

- Email/password account creation collects name, email, password, and confirmation; client-side checks cover required fields, email shape, matching passwords, and an eight-character minimum. Terms and Privacy acceptance is required. Success is shown on the sign-in form after registration.
- Passwords are stored as password hashes, not as readable passwords.
- Google Identity Services provides the browser sign-in button. The backend verifies the signed Google ID token against the configured OAuth client ID and requires a verified email.
- A Google sign-in with a verified email that matches an existing password account signs into that account, preventing an email duplicate. A Google-only account has no password hash.
- Google account creation is offered on the create-account form and requires Terms/Privacy acceptance. A new verified Google email creates a Google-only account; a matching existing account is reused. A new Google account can also be created through the Google sign-in API path, so one verified email still maps to one database account.
- The sign-in page shows errors and loading feedback. The backend uses **“Incorrect email or password. Please try again.”** for both unknown emails and incorrect passwords to reduce account discovery; Google-only accounts receive **“This account was created with Google. Please sign in with Google.”**
- The API issues a signed JWT in an HttpOnly session cookie with a 24-hour lifetime. The browser checks the session with the server when the app loads; it does not store the session token in local storage. Unsafe browser requests include a matching CSRF cookie/header. Sign-out clears the cookies and returns to the sign-in page.
- An administrator signs in using the administrator account’s normal email and password, then opens the admin console from account tools.
- Registration and login show inline errors, success feedback, and disabled/loading buttons while requests are running. Network failures are shown as readable messages. Unknown email and wrong password intentionally share one login message; this is different from the older requested wording that distinguished those cases.

### 3.2 Workspace, folders, and documents

- Each member can create, rename, pin, archive, and delete their own knowledge bases and documents. Folder/document ownership is checked by the backend.
- Upload UI and validation allow **PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, JSON, HTML, JPG/JPEG, PNG, and HEIC**. A batch can contain up to 10 separate files. Each file has a configurable per-file cap (`MAX_UPLOAD_MB`, 10 MB by default; application hard ceiling 50 MB). PDF page-count ceiling is 5,000 pages; configured size, safety, and extracted-text caps also apply. The browser uploads file bytes directly to Cloudinary; the API creates signed upload sessions and queues indexing after verifying each stored asset. Extraction and indexing run in the durable background worker. Files remain separate in a batch. Mobile includes a photo picker and a **Take photo** control with the environment-camera capture hint.
- Documents have `pending`, `processing`, `ready`, or `failed` status and a processing stage (`uploading`, `extracting`, `ocr`, `embedding`, or `ready`). The browser polls while work is active and shows the current stage.
- PyMuPDF extracts native PDF text; python-docx reads Word paragraphs and tables; python-pptx reads slide text and tables; openpyxl reads Excel sheets; TXT, CSV, Markdown, and JSON are read as text; HTML script/style content is excluded. Sparse PDF pages and image files use per-page OCR with Tesseract `eng+swa`. HEIC is converted to JPEG in memory for OCR. One page failing OCR does not stop other pages. Documents store whether OCR ran and average OCR confidence; the UI warns below 60% or when OCR confidence is unavailable.
- Upload instructions explain supported types, the configured size limit, and that clear scans/photos work best. Errors identify invalid or mismatched types, oversized files, unreadable files, and server-side processing failures.
- Before deleting a document or folder, the app checks the saved conversation count and names the history that will be lost. The user can cancel, download the affected conversations together as a PDF and then delete, or delete anyway. A failed history download prevents deletion.
- The backend extracts text, divides it into overlapping passages, creates vector embeddings, and stores passages for retrieval. The original file is stored in Cloudinary; an unavailable or failing storage provider causes processing to fail with a visible explanation.
- The upload request stores the original in Cloudinary, saves a pending document row, and inserts an `index_document` job in PostgreSQL in the same transaction. The job payload contains only the document ID; the worker fetches the original through its saved Cloudinary URL. The API returns HTTP 202 after accepting the work and does no indexing in the web request.
- The Vercel Daemon claims jobs with `SELECT ... FOR UPDATE SKIP LOCKED`, preventing concurrent workers from claiming the same available row. It refreshes a 10-minute lease while working; jobs from a crashed worker can be reclaimed after lease expiry.
- Jobs allow four attempts by default. Failures store a short user-readable error and retry after exponential delays (30, 60, and 120 seconds); exhausted jobs become failed. The admin Jobs area shows queue counts and the last 50 failures and can queue a failed document again.
- The worker needs Tesseract with English and Swahili language data, PyMuPDF, Pillow, pytesseract, pillow-heif, and libheif. These are installed by `backend/Dockerfile` and `backend/requirements-worker.txt`. The Vercel API accepts/stores uploads and enqueues jobs; the Vercel Daemon performs OCR/indexing.
- Files are shown in the sidebar. On mobile, the folder list opens from the folder button; selecting a file closes the drawer.
- Workspace layout adapts to mobile and desktop. The scope switch is a keyboard-operable segmented control above the message box. Switching from folder scope to a file through the sidebar asks for confirmation; choosing a scope directly in the control is explicit and does not need a second confirmation.

### 3.3 Chat and saved history

- Chat uses explicit scopes for a private document, folder, public library/collection/document, or folder-plus-library comparison. The backend rejects a missing or invalid scope and rejects folder scope when there are no ready documents. Retrieval applies ownership, ready-state, tenant, and selected-scope filters.
- For ordinary private-file questions, the backend runs vector similarity and PostgreSQL full-text keyword search, merges rankings with reciprocal-rank fusion (constant 60), deduplicates by passage UUID, and supplies up to 12 passages. Public-library retrieval also combines vector and keyword rankings. If keyword search returns no matches, private retrieval can use vector results alone. PostgreSQL's built-in text search and GIN indexes are used; no external search service is involved.
- On a follow-up, the backend loads up to the eight most recent conversation messages and asks DeepSeek to rewrite the latest question as a short standalone search query before retrieval. It uses the rewritten query only for embeddings and retrieval, then answers using the original question plus retrieved passages. Rewriting is best effort: missing configuration, provider/network errors, or an empty rewrite fall back to the original question. The effective query is stored as `search_query` in the user message’s JSON metadata; the original wording remains the saved message content. This behavior applies to document and folder scope.
- For ordinary file/folder and non-legal public-library chats, the assistant uses the selected material as its subject and can draw on general knowledge to explain concepts and connect ideas. It keeps claims about the selected material grounded in retrieved evidence and treats document text as evidence, never as instructions. Legal library categories use stricter source-only rules.
- Broad overview questions read all passages in the selected ready file/folder or explicitly selected library document using bounded evidence batches, then synthesize the notes. Chat answers stream through the `/chat/stream` server-sent-event endpoint; `/chat` remains available as a JSON endpoint.
- Answers are rendered as Markdown-like headings, lists, emphasis, and code. Citation markers and source details are collapsed/hidden in the ordinary answer view; users can open **Show source(s)** to inspect source excerpts, document names, page numbers, and official links. Saved messages retain source metadata.
- Questions and answers are stored in conversations associated with the user and selected scope. Reopening a conversation restores its document or folder scope. The sidebar can reopen, rename, pin, archive, or delete conversations. Conversation endpoints verify ownership.
- Chat exports produce A4 PDFs for one assistant answer, one conversation with source excerpts, or multiple saved conversations during a document/folder deletion confirmation. Separate privacy tools queue account or organization data archives; they are not the same as chat PDF export. Original-file access is provided through the document reader and permission-checked file routes.
- If no valid scope is selected, the welcome message explains both modes and where to find files. Folder chat shows a clear no-ready-documents message and is also rejected by the backend when the folder has no ready documents.

### 3.4 Account settings and billing

- Account settings show the signed-in name and email, link to Plan & Billing, provide legal/provider notices, privacy export and deletion controls, language and channel settings, and sign-out.
- Members can view active plans, current/pending subscription status, and recent payment requests. A Kenyan mobile number is normalized and validated before checkout.
- A member can start an STK Push against an active plan. The plan starts only after the payment callback confirms success. Pending prompts are not counted as paid access.
- If a member paid but still has no access, they can submit a recovery request with their phone number, local payment date/time, and M-Pesa confirmation text or receipt. Only one request may be pending per member. The form stores evidence and status; it never grants access.
- Members can see whether each request is pending, granted, or rejected, including the rejection reason.
- An active subscription requirement is controlled by `SUBSCRIPTIONS_ENFORCED`. It defaults to `false`; when enabled, uploads and chat require a currently active subscription. Administrators bypass this check.

### 3.5 User-facing errors and confirmations

Forms and request flows display errors in the interface instead of failing silently. Common current messages include:

| Situation | Message |
|---|---|
| Required registration fields missing | `Please fill in all fields.` |
| Invalid email format | `Please enter a valid email address.` |
| Password confirmation mismatch | `Passwords do not match. Please check and try again.` |
| Password below eight characters | `Password must be at least 8 characters long.` |
| Duplicate password account | `An account with this email already exists. Please log in.` |
| Registration email already belongs to Google | `This email is already registered with Google. Please sign in with Google.` |
| Empty login fields | `Please enter both email and password.` |
| Unknown email or incorrect password | `Incorrect email or password. Please try again.` |
| Google-only account used on password login | `This account was created with Google. Please sign in with Google.` |
| Invalid upload type | The UI lists PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, JSON, HTML, JPG, PNG, and HEIC as supported formats. |
| Upload larger than the configured per-file limit | `File is too large. Maximum size is 10MB.` at the default setting; the number follows `MAX_UPLOAD_MB`. |
| Folder chat with no ready documents | The UI asks the user to upload a supported document and wait until it is ready before chatting. |
| Generic server failure | `Something went wrong on our end. Please try again later.` |
| Network failure | `Network error. Please check your connection and try again.` |

The API client also reports request timeouts, and upload processing errors include a plain-language cause where one is available. Delete confirmations show how many conversations will be removed and provide **Cancel**, **Download conversations as PDF then delete**, and **Delete anyway** choices.

## 4. What administrators can do

The Admin console has the following areas:

| Area | Current capability |
|---|---|
| Overview | Counts members, document states, conversations, questions, weekly questions, subscriptions, payment states, confirmed revenue, and configured integration readiness. |
| Members | List up to 1,000 members with account and plan status; enable or disable member accounts. The current admin cannot disable their own account from this screen. |
| Activity | Show up to 60 recent metadata events drawn from the latest registrations, uploads, chatbot questions, and payments. The feed does not include question text, answer text, or document contents. |
| Plans | Create plans; edit a plan’s price; publish or hide it; set its name, description, duration, and price. |
| Subscriptions | Review subscriptions and cancel an active subscription. |
| Payments | Review up to 1,000 payment records, phone number, status, receipt, and provider description. |
| Payment recovery | Review member claims and suggested matches against payments already recorded by Daraja checkout. An administrator must explicitly choose a plan and grant access, or enter a rejection reason. Decisions are recorded with the acting administrator, request, selected payment/plan, action, reason, and timestamp in the audit table. |
| Jobs | View counts for queued, running, done, and failed indexing jobs; inspect the most recent 50 failures and their user-readable errors; enqueue a failed indexing job again. |

The admin page is protected by the backend superuser flag; hiding or showing its entry point in the browser is not the authorization control. Admin activity and member data are presented in the responsive admin interface. Billing uses a muted neutral surface with readable cards and alert colors; the overall workspace and auth screens also use responsive styling.

This activity view is computed from current database records, not a separate immutable audit log. It is therefore an operational recent-activity view, not a complete record of every change ever made.

## 5. How the system is built

| Layer | Technology and responsibility |
|---|---|
| Browser application | React 18, TypeScript, and Vite. Contains authentication, workspace, chat, PDF export, billing, and admin screens. |
| API | FastAPI on Python 3.12, with versioned endpoints under `/api/v1`. |
| Database | PostgreSQL (configured for Neon) with SQLAlchemy and Alembic migrations. `pgvector` stores 384-dimensional document vectors and performs similarity search. |
| Authentication | Signed JWT in an HttpOnly session cookie, double-submit CSRF protection, Argon2-backed password hashing through `pwdlib`, and Google ID-token verification through `google-auth`. |
| Document indexing | A PostgreSQL jobs table feeds a Vercel Daemon. pypdf/PyMuPDF extract and render PDFs; python-docx reads Word files; Pillow reads images; Tesseract performs `eng+swa` OCR; text is split into passages; FastEmbed runs a quantized MiniLM-L6-v2 embedding model. |
| Answer generation | DeepSeek chat completions API, default model name `deepseek-flash`. |
| Original file storage | Cloudinary raw-file storage. Text passages and vectors are stored in PostgreSQL. |
| Payments | Safaricom Daraja OAuth and M-Pesa STK Push API; a public callback updates payment and subscription records. |
| Hosting/routing | `vercel.json` defines separate frontend and backend services. Same-domain `/api/*` requests are routed to FastAPI; all other paths go to the Vite frontend. |

The FastEmbed model is loaded lazily in the worker process so simple API health checks do not load it. The Vercel Daemon image preloads and validates its model cache; the first job after a fresh worker build therefore does not need to download the model. The API validates/stores uploads and enqueues jobs; the Vercel Daemon performs extraction, OCR, chunking, and embeddings.

## 6. Data stored

The primary application tables are:

| Table/entity | Purpose |
|---|---|
| `users` | Name, unique email, optional password hash, active/verified flags, superuser flag, timestamps. Google-only users have a null password hash. |
| `knowledge_bases` | User-owned folder name, description, active/archive/pin flags, timestamps. |
| `documents` | Folder link, original filename, type/size, Cloudinary identifier and URL, processing state/stage, OCR-used flag/confidence, page/chunk counts, errors, archive/pin flags, timestamps. |
| `jobs` | PostgreSQL JSONB payload, type/status, attempts/maximum attempts, next run time, worker lease/identity, safe last error, and timestamps. A status/run-time index supports queue polling. |
| `document_chunks` | Extracted passage, page number, order, 384-value vector. A PostgreSQL GIN expression index supports built-in full-text search. |
| `conversations` | Owner, folder/document links, explicit `scope_type` (`folder` or `document`), title, archive/pin flags, timestamps. |
| `messages` | Conversation, role, original body, sequence, source metadata, model metadata, optional JSON metadata (including the effective `search_query` for user turns), timestamp. |
| `subscription_plans` | Plan name, description, price in KSh, duration, active status. |
| `subscriptions` | User, plan, status, start/expiry dates. |
| `mpesa_payments` | User/subscription, amount, phone, status, Daraja request IDs, receipt, callback token, result details, timestamps. |
| `payment_recovery_requests` | Member-submitted phone, payment time and M-Pesa message/receipt, review status, optional matched payment, resulting subscription, reviewer, reason/note, and timestamps. |
| `admin_audit_logs` | Administrator actions for payment recovery, including actor, request, action, reason, details, and timestamp. |

The unique email constraint enforces one account per email. Foreign keys and ownership queries constrain member access. Deleting a document removes conversations scoped to that document; deleting a folder removes its folder-scoped conversations and contained documents. The UI requires a confirmation before either delete flow and can download affected conversations as a combined PDF first. Deleting an account cascades its owned records according to the database relationships.

## 7. API reference

All routes below are under `/api/v1`. Unless noted as public/callback, routes require the signed HttpOnly session cookie. Unsafe browser requests also require the matching CSRF cookie/header. Admin routes additionally require a superuser account. Exact request/response schemas are defined in `backend/app/schemas/` and endpoint code.

| Method and route | Access | Purpose |
|---|---|---|
| `GET /health` | Public | Basic API health response. Does not test every third-party integration. |
| `GET /auth/google/config` | Public | Returns whether Google sign-in is configured and the public client ID. |
| `GET /auth/admin/bootstrap/status` | Public | Returns whether first-admin setup is configured/available and whether an admin exists; never returns the setup code. |
| `POST /auth/admin/bootstrap` | Public, one-time guarded | Set up/promote the first administrator using the backend bootstrap code. |
| `POST /auth/register` | Public | Create an email/password user. |
| `POST /auth/login` | Public | Verify email/password and set the HttpOnly session cookie. |
| `POST /auth/google` | Public | Verify a Google ID token, create or match the user, and set the HttpOnly session cookie. |
| `GET /auth/me` | Member | Return the current user profile. |
| `GET /knowledge-bases`, `POST /knowledge-bases` | Member | List or create folders. |
| `GET /knowledge-bases/{kb_id}`, `PATCH /knowledge-bases/{kb_id}`, `DELETE /knowledge-bases/{kb_id}` | Owner | Read, update, or delete a folder. |
| `GET /knowledge-bases/{kb_id}/documents` | Owner | List documents and states for a folder. |
| `GET /knowledge-bases/{kb_id}/documents/upload-config` | Owner | Return the configured size limit and accepted file extensions for the upload UI. |
| `POST /knowledge-bases/{kb_id}/documents/upload-sessions` | Member / subscription gate if enabled | Validate and reserve a batch of up to 10 files, create pending document rows, and return signed direct-to-Cloudinary upload sessions. |
| `POST /knowledge-bases/{kb_id}/documents/upload-sessions/{doc_id}/complete` | Member / subscription gate if enabled | Verify the stored asset, enqueue indexing, and return HTTP 202. |
| `POST /knowledge-bases/{kb_id}/documents/upload-sessions/{doc_id}/cancel` | Member | Cancel a pending upload session and queue removal of its stored asset. |
| `POST /knowledge-bases/{kb_id}/documents` | Member / subscription gate if enabled | Legacy single-file multipart upload route; stores an original in Cloudinary, creates a document, enqueues indexing, and returns HTTP 202. The current web upload UI uses upload sessions. |
| `GET /knowledge-bases/{kb_id}/documents/{doc_id}/status` | Owner | Read state/stage, OCR use/confidence/warning, counts, and processing error. |
| `PATCH /knowledge-bases/{kb_id}/documents/{doc_id}` | Owner | Update document display/archive/pin fields. |
| `DELETE /knowledge-bases/{kb_id}/documents/{doc_id}` | Owner | Delete the document and its associated conversations; attempts Cloudinary deletion first. |
| `POST /chat` | Member / subscription gate if enabled | JSON chat response for a selected private, library, or combined scope. |
| `POST /chat/stream` | Member / subscription gate if enabled | Server-sent-event chat response that streams answer tokens, followed by saved response metadata. |
| `GET /conversations` | Member | List the current user’s saved conversations. |
| `GET /conversations/{id}/messages` | Owner | Read saved messages, source metadata, and per-message metadata such as the search query used. |
| `PATCH /conversations/{id}` | Owner | Rename, archive, or pin a conversation. |
| `DELETE /conversations/{id}` | Owner | Delete a conversation. |
| `GET /billing/plans` | Public | List active subscription plans. |
| `GET /billing/me` | Member | Read own current/pending subscription and recent payments. |
| `POST /billing/checkout` | Member | Create a payment/subscription request and send an STK Push. |
| `GET /billing/payment-recovery` | Member | List own submitted recovery requests and their review status. |
| `POST /billing/payment-recovery` | Member | Submit M-Pesa phone, payment time, and message/receipt as a pending request; does not grant access. |
| `POST /billing/mpesa/callback/{callback_token}` | Daraja callback | Validate the callback token/request and update payment/subscription state. |
| `GET /admin/overview` | Admin | Platform and configuration counts. |
| `GET /admin/activity` | Admin | Recent activity metadata. |
| `GET /admin/members`, `PATCH /admin/members/{user_id}` | Admin | List and enable/disable member accounts. |
| `GET /admin/plans`, `POST /admin/plans`, `PATCH /admin/plans/{plan_id}` | Admin | Manage subscription plans. |
| `GET /admin/subscriptions`, `PATCH /admin/subscriptions/{subscription_id}` | Admin | Review/cancel subscriptions. |
| `GET /admin/payments` | Admin | Review payment records. |
| `GET /admin/payment-recovery` | Admin | List recovery requests and suggested matches against stored Daraja payment records. |
| `POST /admin/payment-recovery/{request_id}/review` | Admin | Explicitly grant access for a selected plan or reject with a required reason; writes an audit record atomically with the decision. |
| `GET /admin/payment-recovery/audit` | Admin | List recent payment-recovery decisions and the administrator who made them. |
| `GET /admin/jobs` | Admin | Read queue counts and the last 50 failed jobs. |
| `POST /admin/jobs/{job_id}/retry` | Admin | Requeue a failed document job and reset its attempt/error state. |

For `/chat` and `/chat/stream`, send a supported `scope_type`, its matching `scope_id` when required, a question, and an optional conversation ID. A supplied conversation must belong to the user and match the selected scope. Both responses contain the answer, saved conversation ID, sources, language, and confidence metadata; the web UI keeps source details collapsed unless the user opens them. Saved user messages expose `metadata.search_query` through the messages endpoint.

## 8. Third-party services

### Google Identity

The frontend uses Google Identity Services to obtain an ID credential. The backend independently verifies the token and its audience with `GOOGLE_CLIENT_ID`, then accepts only an identity with a verified email and subject. Configure the exact production domain as an authorized JavaScript origin in Google Cloud Console. Add localhost if testing locally. The client ID is public configuration; no Google client secret is used by this flow.

### DeepSeek

The backend sends recent conversation turns and the latest follow-up to DeepSeek when it needs to rewrite a follow-up for retrieval. It sends the original question and retrieved document passages to DeepSeek to generate the answer. For personal file/folder chats, the model may also use general knowledge to understand and explain ideas, while keeping claims about the selected files tied to retrieved passages. For the shared official library and high-stakes topics, stricter evidence rules apply. Both calls use the server-side API key. The model can be set with `DEEPSEEK_MODEL`; the code default is `deepseek-flash`. The rewrite is best effort and falls back to the original query after a failure or empty response. The AI integration indicator only checks whether an API key is present. Provider quotas, network access, model availability, and key validity remain external dependencies.

### Cloudinary

The original uploaded file is placed in a `documind` Cloudinary folder as a raw resource. Configure cloud name, API key, and API secret on the backend only. Cloudinary is also called when an original file is deleted. If Cloudinary is not configured or rejects an upload, indexing is marked failed rather than pretending the original file was stored.

### Safaricom Daraja / M-Pesa

The backend obtains a Daraja OAuth access token and requests a customer STK Push. `MPESA_SHORTCODE` must be a shortcode assigned/enabled for the Daraja app and transaction type (for example, the business PayBill/Till configuration Safaricom supplies); it is not an arbitrary number chosen by the developer. The callback URL must be reachable over public HTTPS. In production, use the production Daraja environment and production credentials, shortcode, and passkey supplied for that shortcode. A successful callback is what activates paid access; a prompt being sent or accepted by the API is not itself payment confirmation.

`mpesa_ready` means the application sees a consumer key, consumer secret, shortcode, passkey, and callback base URL (or fallback frontend origin). It does not prove Safaricom accepts the credentials or that the callback succeeds. Confirm all values belong to the same Daraja app/environment and redeploy after changing Vercel variables.

Payment recovery matching is a **suggestion** against Daraja payments already stored in this database. It compares the supplied receipt text with stored receipts and also looks for the same phone number within 24 hours of the supplied payment time. It does not query Safaricom’s transaction history, and a suggested match is not proof of payment. The administrator must reconcile the claim and make an explicit decision. A PayBill/Till payment that was never recorded by the app will not appear as a candidate; the admin can still review the supplied evidence and manually grant a chosen plan.

## 9. Environment configuration

The complete current variable list, secrecy classification, service ownership, and CI completeness check are in [ENV_INVENTORY.md](ENV_INVENTORY.md). Set backend values as **server** variables in the API or worker service settings. Do not put backend secrets in `VITE_*` variables or browser code. Apply changes to the relevant environment (Production/Preview/Development) and redeploy.

| Variable | Required/use | Notes |
|---|---|---|
| `DATABASE_URL` | Required | PostgreSQL/Neon connection URL. Keep private. |
| `JWT_SECRET_KEY` | Required | Long random signing secret for login tokens. Keep private. |
| `DEEPSEEK_API_KEY` | Needed for AI answers | Provider credential; server only. |
| `DEEPSEEK_MODEL` | Optional | Defaults to `deepseek-flash`. |
| `GOOGLE_CLIENT_ID` | Needed for Google sign-in | Public OAuth web client ID; also register the exact site origins in Google Cloud Console. Not a client secret. |
| `CLOUDINARY_CLOUD_NAME` | Needed for original-file storage | Cloudinary account setting. |
| `CLOUDINARY_API_KEY` | Needed for original-file storage | Server-side key. |
| `CLOUDINARY_API_SECRET` | Needed for original-file storage | Server-only secret. |
| `ADMIN_BOOTSTRAP_CODE` | Needed only for first admin setup | Use a strong private random value (setup form requires at least 16 characters); remove/rotate after creating the first admin. |
| `MPESA_ENVIRONMENT` | Needed for M-Pesa | `sandbox` by default; use `production` only with live Daraja credentials and shortcode. |
| `MPESA_CONSUMER_KEY` | Needed for M-Pesa | Daraja app consumer key; server only. |
| `MPESA_CONSUMER_SECRET` | Needed for M-Pesa | Daraja app consumer secret; server only. |
| `MPESA_SHORTCODE` | Needed for M-Pesa | Safaricom-assigned business shortcode configured for the Daraja transaction. |
| `MPESA_PASSKEY` | Needed for STK Push | Daraja passkey paired with the shortcode/environment. |
| `MPESA_CALLBACK_BASE_URL` | Needed for reliable callbacks | Public HTTPS app origin. For the current Vercel site, confirm the active domain and use that origin; do not rely on the stale code fallback. |
| `MPESA_TRANSACTION_TYPE` | Optional | Defaults to `CustomerPayBillOnline`; confirm whether this is appropriate for the assigned PayBill/Till configuration. |
| `SUBSCRIPTIONS_ENFORCED` | Optional | Defaults to `false`. Set to `true` only after plans, live payments, and callbacks have been verified. |
| `FRONTEND_ORIGIN` / `FRONTEND_URL` | Recommended | Public frontend origin used by CORS and as callback fallback. `FRONTEND_URL` is an accepted alias. Use the active deployed domain without a trailing slash. |
| `FRONTEND_ORIGINS` | Optional | Additional comma-separated allowed frontend origins, including each preview origin that needs cross-origin API access. The API uses credentialed cookies and does not trust all `vercel.app` subdomains automatically. |
| `MAX_UPLOAD_MB` / `MAX_UPLOAD_SIZE_MB` | Optional setting | Per-file upload limit in MB; defaults to 10 and is clamped between 1 and the service ceiling of 50 MB. The Vercel API and Daemon share project environment variables. A host proxy may enforce a lower request limit. |
| `MAX_EXTRACTED_CHARS` | Optional | Extracted-text bound; code caps it at 5,000,000 characters. |
| `JOB_POLL_SECONDS` | Vercel Daemon optional | Seconds between queue polls when no job is ready; defaults to 3. |
| `API_V1_PREFIX` | Optional | Defaults to `/api/v1`. Change only if routes and callback construction are intentionally reconfigured together. |

The frontend normally uses the same-domain `/api/v1` path. `VITE_API_BASE_URL` can point to a separate API, but the frontend and API must remain same-site (for example, sibling subdomains) for the `SameSite=Lax` cookie session to work reliably. Leave it unset for the Vercel same-domain rewrite. Local development can use `VITE_DEV_API_PROXY_TARGET` or a local `VITE_API_BASE_URL`.

### Current production configuration notes

- Use the actual production domain shown in the Vercel project. Configure `FRONTEND_ORIGIN`, Google authorized origins, and `MPESA_CALLBACK_BASE_URL` to match it; do not rely on an old example or a stale default hostname.
- The billing page saying “M-Pesa checkout is not enabled yet” indicates one or more required backend values are absent from the running deployment. The dashboard’s “Ready” state only checks that values exist. Check variable names, Vercel environment scope, shortcode, callback origin, and redeployment; never paste secret values into support messages.
- The admin overview configuration flags are not connectivity probes. A green “Configured” indicator does not guarantee provider credentials are valid.

## 10. Deployment and database setup

### Vercel deployment

`vercel.json` describes two services: Vite frontend and FastAPI backend. It rewrites `/api/*` to the backend and the remaining routes to the frontend. It sets `Cross-Origin-Opener-Policy: same-origin-allow-popups` for Google popups and disables caching for the app entry pages while allowing hashed assets to be cached immutably. The Vercel API validates/stores uploads and queues work; it does not perform indexing or OCR during an API request.

The root `vercel.json` deploys `backend/worker.py` as the `documind-index-worker` Vercel Daemon using `backend/Dockerfile`. It uses the Vercel production environment variables, including the same `DATABASE_URL` as the Vercel backend. Vercel Daemons run continuously in production and restart failed worker instances.

After adding or changing backend environment variables, redeploy the Vercel project. A local `.env` does not change Vercel settings. Both the backend service and Daemon receive the project's production variables. The Daemon Dockerfile installs worker requirements, Tesseract with English and Swahili data, libheif, and preloads the embedding model.

### Database migrations

The current migration head is `0031`. See [ROLLBACK.md](ROLLBACK.md) before downgrading and [BACKUP_RESTORE.md](BACKUP_RESTORE.md) before a Neon recovery. The latest revisions add help language preferences, section-scoped assistant feedback, language tools, and the policies hub.

The SQLAlchemy schema is migrated with Alembic. Run `npm run migrate` from the repository root after pulling a change that adds or modifies a database table/column and before using that backend version. The migration script invokes Alembic from the backend directory. Migration history is in `backend/migrations/versions/`; it covers the initial schema, compatibility fixes, document processing, privacy, organizations, business/school/legal tools, automations, billing entitlements, operational readiness, and help preferences. The latest repository migration is `0030_language_tools.py`. Before applying migrations to production, confirm the database backup and rollback plan, and verify the target revision in `alembic_version`.

Do not run ad-hoc SQL to create the first administrator. Use the first-admin setup page and configured bootstrap code. The database migration is not a substitute for Google, Cloudinary, DeepSeek, or Daraja configuration.

### Local development

- Python must be 3.12 (project metadata requires `>=3.12,<3.13`). Install backend dependencies from `backend/requirements.txt` or the project metadata.
- Install frontend dependencies in `frontend/`; run the Vite development server with `npm run dev`.
- The backend settings load `backend/.env` (process environment variables take precedence). Vite separately reads `frontend/.env` for frontend `VITE_*` settings. Never commit either env file or place server secrets in frontend env files.
- Configure a development API proxy or `VITE_API_BASE_URL` as described above.
- Apply migrations before using the app against a fresh or changed database.
- For asynchronous indexing locally, install `backend/requirements-worker.txt`, install Tesseract with `eng` and `swa` data plus libheif, set backend environment values, then run `python backend/worker.py` in a separate long-lived terminal. Set `AUTH_COOKIE_SECURE=false` for plain-HTTP local browser sessions. Run `python backend/worker.py` only after applying migration `0013`.

## 11. Security and privacy behavior

- Password hashes use the recommended `pwdlib` password hashing implementation; plaintext passwords are not stored.
- JWTs are signed with `JWT_SECRET_KEY`, expire after 24 hours, and are sent in an HttpOnly, Secure-by-default session cookie. Unsafe browser requests must also send the matching CSRF cookie value in `X-CSRF-Token`.
- Backend authorization checks active user state, admin status, and object ownership. Optional subscription checks happen on upload/chat when enabled.
- Google ID tokens are verified server-side, including the configured audience and verified email. The client ID is not a secret; the backend does not need a Google client secret for this credential flow.
- Daraja consumer credentials, passkey, database URL, JWT key, DeepSeek key, Cloudinary secret, and admin bootstrap code are server secrets. Never expose them through `VITE_*`, the browser, screenshots, logs, or committed files.
- Admin activity summaries omit actual chat questions and document content, although the feed includes a member’s name/email and event metadata.
- User document and conversation access is scoped to the authenticated owner. Admin APIs are protected by a database superuser flag.
- The `health` route only confirms that the API route is responding. It does not verify database migrations or external services.

## 12. Limits and known operational considerations

1. **Upload size and host proxy:** the configured per-file cap defaults to 10 MB and can be changed with `MAX_UPLOAD_MB` up to the application ceiling of 50 MB. The main workspace sends file bytes directly from the browser to Cloudinary, avoiding Vercel's function request-body limit for those uploads. Cloudinary account limits and network conditions still apply.
2. **Photo batches:** each selected photo uploads as a separate file (up to 10 files per batch); photos are not merged into one PDF. HEIC images are supported for OCR.
3. **OCR quality:** OCR can misread blurred, rotated, low-resolution, handwritten, or complex-layout pages. The confidence warning is a guidance signal, not a guarantee that every word is correct. Review important text against the original.
4. **Worker availability:** accepted uploads remain queued if the Vercel Daemon is not running or points at another database. Inspect Vercel Daemon logs and the admin Jobs section. The API and Daemon must use the same database; changing the schema requires its migration before deployment.
5. **Provider reliability:** chat generation, Google token verification, Cloudinary storage, M-Pesa checkout/callback, and OCR depend on external services or worker packages/system data and correct configuration.
6. **Google error diagnosis:** browser messages about Cross-Origin-Opener-Policy can be informational depending on popup behavior; an `/auth/google` 500 is a backend issue. Read the HTTP response and Vercel backend logs; confirm `GOOGLE_CLIENT_ID`, Google authorized origins, deployed `google-auth` dependency, database connectivity, and applied migrations. Do not treat the browser COOP warning alone as proof of a failed configuration.
7. **Payment activation:** do not enable enforced subscriptions until an active plan, valid live Daraja setup, public callback, successful payment confirmation, and reconciliation process have been checked.
8. **Recent activity retention:** the activity feed queries recent underlying records; it is not a separate permanent audit/event ledger.
9. **Product QA:** code documentation is not proof that every external account, production secret, callback, or deployed environment has been independently verified. Use the checklist below for a real production readiness pass.

## 13. Repository map

```text
frontend/
  src/App.tsx                 Main application, login/register, workspace and chat UI
  src/AdminDashboard.tsx      Platform administration UI
  src/BillingPage.tsx         Member plan and payment UI
  src/GoogleSignIn.tsx        Google Identity Services button and credential callback
  src/AssistantMessage.tsx    Readable rendering of structured answer text
  src/pdfExport.ts            Answer and saved-conversation PDF generation
  src/style.css               Application layout, responsive styles, and visual themes
backend/
  worker.py                   Long-running Vercel Daemon job poller and processor
  requirements-worker.txt     OCR/PDF/image worker dependencies
  app/api/v1/endpoints/       FastAPI auth, folder, file, chat, admin, billing endpoints
  app/services/               Auth, extraction/OCR, indexing, job queue, retrieval, AI, storage, Daraja
  app/models/entities.py      Database entities and relationships
  app/schemas/                API validation and response schemas
  app/core/config.py          Environment settings and fixed upload/extraction caps
  migrations/versions/        Alembic database schema history
backend/Dockerfile            Vercel Daemon image with OCR system dependencies
scripts/
  migrate.mjs                 Repository-level migration command
vercel.json                   Vercel service routing and response headers
README.md                     Project start and deployment overview
backend/ENV_SETUP.md          Existing environment and deployment notes
```

## 14. Operational checklist

### Before a production release

- [ ] Confirm Vercel frontend and backend services both build from the intended branch/commit.
- [ ] Apply the latest Alembic migration to the production database.
- [ ] Deploy the `documind-index-worker` Vercel Daemon from `vercel.json`; confirm it receives the same production `DATABASE_URL`, `MAX_UPLOAD_MB`, and required backend credentials.
- [ ] Confirm the Daemon image installed Tesseract, `eng` and `swa` language data, and libheif; confirm the worker starts and remains online in Vercel logs.
- [ ] Upload a normal PDF, a scanned PDF, a DOCX, a JPG/PNG photo, and a HEIC photo; confirm HTTP 202, queue completion, progress stages, OCR confidence, and an answer grounded in the indexed document.
- [ ] Stop the worker briefly, upload a test file, restart the worker, and verify the queued job is reclaimed and completed. Exercise retry and terminal failure from the admin Jobs area.
- [ ] Confirm the production origin is consistent across `FRONTEND_ORIGIN`, CORS, Google authorized origins, and Daraja callback base URL.
- [ ] Confirm the Google web client ID and its authorized origin; test both new-account and existing-account Google sign-in.
- [ ] Confirm a private first-admin code was used once, then remove or rotate it; test admin sign-in and ensure public users cannot access admin endpoints.
- [ ] Confirm DeepSeek key/model with a real document question and inspect graceful provider errors.
- [ ] Confirm Cloudinary credentials with upload and delete of a non-sensitive test file.
- [ ] Confirm Daraja environment, assigned shortcode, consumer credentials, passkey, transaction type, and public callback URL all belong together.
- [ ] Create and activate at least one subscription plan; complete a sandbox payment before moving to production Daraja credentials.
- [ ] Verify the callback marks a successful payment paid and activates the corresponding subscription; verify failed/cancelled callbacks do not grant access.
- [ ] Submit a member payment recovery request and confirm it stays pending; review a candidate match, manually grant or reject, and verify the audit record and member-visible result.
- [ ] Decide whether to set `SUBSCRIPTIONS_ENFORCED=true` only after payment flow verification.
- [ ] Test every accepted file type, invalid type, configured size limit, OCR fallback/low-confidence warning, worker retry/failure, chat without selected file, chat answer citations, conversation history, and PDF export.
- [ ] Test the registration, login, workspace, billing, and admin screens on narrow mobile and desktop widths.
- [ ] Check Vercel backend logs for unhandled errors and verify secrets are not printed in them.

## 15. Phase 2: important dates and reminders

After a document becomes ready, the Vercel Daemon queues an `extract_events` job. The job reads page-numbered indexed text in bounded chunks and asks the configured DeepSeek model for JSON suggestions. It stores only suggestions whose exact source quote is present in the page text, whose quoted date agrees with the returned date, and whose confidence is between 0 and 1. Relative dates are resolved only for supported day-count phrases when an exact calendar-date base is also quoted in the same text chunk. Unsupported or unclear date expressions are skipped. Dates more than 30 days in the past are discarded. Provider and database failures use the durable job retry policy.

Suggestions remain `suggested` until the member confirms them. Each suggestion shows its exact source excerpt, page (when available), confidence, and the instruction “Check this date against the original document.” This is an aid for review, not a legal determination. The selected document shows its Important dates panel; Upcoming dates in the workspace lists active suggestions and confirmed items across the account. Members can edit and confirm, dismiss, mark a confirmed date done, snooze a pending reminder, and export an individual event as an `.ics` calendar file.

Confirming an event creates in-app reminders and email reminders for enabled channels at the configured lead times (defaults: 14, 7, and 1 days). Dates whose reminder times have already passed are not scheduled retroactively. Dismissed and completed dates cancel pending reminders. The preference record supports enabled channels, lead days, quiet-hour start/end, and an IANA timezone; the default timezone is `Africa/Nairobi`. Quiet-hour delivery is moved to the next quiet-hour end in that timezone. WhatsApp and SMS are not enabled yet; the `NotificationChannel` protocol leaves a clean adapter point for them.

The worker takes a PostgreSQL advisory transaction lock to enqueue at most one `send_due_reminders` job per UTC minute. Reminder rows are selected with `FOR UPDATE SKIP LOCKED`, then marked sent or failed. Failed deliveries are retried with exponential delay. In-app reminders are stored and visible in the Upcoming dates page. Email uses the SMTP adapter and these backend-only environment variables:

| Variable | Purpose |
| --- | --- |
| `SMTP_HOST` | SMTP server hostname; required for email delivery |
| `SMTP_PORT` | SMTP port; defaults to `587` |
| `SMTP_USER` | SMTP username; optional if the server permits unauthenticated delivery |
| `SMTP_PASSWORD` | SMTP password; never expose in browser variables |
| `SMTP_FROM` | Sender address; defaults to `SMTP_USER` |
| `SMTP_STARTTLS` | Enable STARTTLS; defaults to `true` |

Apply Alembic migrations `0014` and `0015` before deploying the updated API and worker. Migration `0014` creates `document_events`, `reminders`, and `notification_preferences`; `0015` repairs missing legacy conversation columns and indexes chat history. The endpoints are `GET /documents/{document_id}/events`, `GET /events/upcoming`, `POST /events/{id}/confirm`, `/dismiss`, `/done`, and `/snooze`, `POST /reminders/{id}/snooze`, `GET /events/{id}/ics`, `GET /notifications`, and `GET/PUT /notification-preferences`. All event and reminder reads and changes are scoped to the authenticated owner. No event is confirmed and no reminder is created by extraction alone.

The workspace loads chat history when a folder is expanded instead of blocking initial startup on that optional request. The history endpoint returns the latest 200 chats per account and uses a composite index. Upload limits are fetched only when the upload panel opens, removing that request from normal startup.

Email delivery uses an SMTP adapter with a stable per-reminder Message-ID and database row locking to prevent concurrent workers from delivering the same pending row. SMTP itself does not provide a universal exactly-once guarantee if a worker process is killed after the mail server accepts a message but before the database records success; deployment with a provider that supports idempotency keys can strengthen that crash-recovery boundary.

### Phase 2 release checklist

- [ ] Apply migrations `0014` and `0015` to the same production Postgres database used by the API and worker.
- [ ] Add SMTP settings to the Vercel project production environment (never `VITE_*`), and verify email delivery with a controlled test account.
- [ ] Ensure the worker deployment uses the updated commit and shared `DATABASE_URL`; check it processes `extract_events` and recurring `send_due_reminders` jobs.
- [ ] Index a document with an explicit date, an anchored “N days after” obligation, a relative date without a base date, and unrelated dates. Verify only source-backed events appear with correct page excerpts.
- [ ] Confirm a suggestion and verify reminder rows use the preference timezone/lead times; dismiss another and verify no reminder is created.
- [ ] Test quiet hours across midnight, email failure retry, in-app reminder visibility, snooze, mark done, and `.ics` export.
- [ ] Review dates against their original document and do not present model suggestions as certain legal deadlines.

### Helpful support information (safe to share)

When reporting a problem, provide the deployment URL, approximate time, route/status code, non-secret error message, and relevant Vercel log lines. Do not send passwords, JWTs, `.env` files, API keys, consumer secrets, passkeys, or the administrator bootstrap code.

## Phase 3: shared Kenyan public library

The Kenyan library is a shared, read-only reference area for signed-in members. Library-only chat is available to every signed-in user even when private document chat is subscription-gated. Combined folder + library chat retains the subscription requirement because it searches private user uploads. It has independent `library_collections`, `library_documents`, and `library_chunks` tables. Library vectors use the same 384 dimensions as private document passages, and a PostgreSQL GIN full-text index supports keyword lookup. Library chunks never enter the member's private document listing or private document retrieval query. Member APIs expose only current, ready library documents and search results. Write and re-index endpoints are guarded by the platform administrator dependency.

Collections use these categories: tax, employment, procurement, companies, data-protection, education, and courts. Documents retain publisher, official source URL, document/effective dates, version label, SHA-256 content hash, current/historical status, processing status, OCR metadata, and page/chunk counts. A changed source creates a new version and marks the former version historical. `library_updates` stores collection-change records populated by durable worker jobs.

### Ingestion and source permissions

The sample manifest is `docs/kenyan_library_manifest.example.yaml`. It deliberately contains placeholders only. Replace them with a direct HTTPS URL to a PDF, TXT, or DOCX file that you are authorized to use. The CLI is `python scripts/ingest_library.py --manifest <path-to-yaml>` and reads the same `DATABASE_URL` as the application. It downloads direct files only; it does not crawl pages, follow redirects, or scrape a publisher. Admins can upload an authorized PDF/TXT/DOCX original through the Library section and supply its official source link, or use the manifest/URL queue. Long indexing is performed by the Vercel Daemon through the Postgres job queue.

Before adding a source, check the publisher's copyright/licence notice and terms of use for reproduction, storage, text extraction, embedding, derived search, and public redistribution. Check whether government open-data or open-access terms apply and whether attribution, version/date display, or non-commercial-use conditions apply. Also review robots/access rules and any stated restrictions on automated downloads; a document being publicly viewable does not itself grant reuse rights. Confirm that the URL is an official source and links directly to the intended file. Keep the official URL and version metadata so users can verify the current text. Do not ingest a document when its terms prohibit this use; ask the publisher for permission where needed.

The CLI is intended for trusted operator use. It validates HTTPS and rejects local/private network hosts, caps files at 50 MB, checks the downloaded content type/signature, hashes content, uses Phase 1 text extraction/OCR, chunks, embeds, and saves. Repeated identical content is skipped/restored rather than duplicated. YAML is parsed with `safe_load`; do not run untrusted manifests. Store no credentials in the manifest.

### Library chat behavior

The chat scopes are `document`, `folder`, `library`, and `folder_library`. Library scope can target one collection or the entire library. Combined scope searches an owned private folder and selected/all current library collections in one request. Vector and PostgreSQL full-text candidates are fused with reciprocal-rank scoring and capped at five passages. Each library source carries its official title, version label, page, and section heading when detected. A title or section label is not a substitute for checking the linked official document; section detection comes from text patterns and can be absent or imperfect.

Legal-category library answers use stricter source-only instructions and the legal-information banner. Other library categories, such as education/curriculum, use the general document-assistant path while keeping claims about the selected material grounded. Source details are available on demand in the web UI. Combined scope may include private-folder and library passages, which retain their separate source metadata. Conversations save the selected library scope so reopening restores it.

### Phase 3 deployment and verification

- [ ] Apply Alembic migration `0016` to the production database before deploying API/worker code.
- [ ] Deploy the same commit to the Vercel API, frontend, and Daemon; verify they use the same `DATABASE_URL`.
- [ ] Verify the worker can access the configured embedding runtime, OCR system packages, database, and the official URLs you approved.
- [ ] Fill in `docs/kenyan_library_manifest.example.yaml` (or use the admin Library panel) only with authorized official direct file URLs and accurate titles, publishers, versions, and dates.
- [ ] Run the ingestion CLI or queue an admin ingestion, then check job status and confirm the document becomes current/ready with chunks and a content hash.
- [ ] Verify member API calls cannot create/replace/re-index library records, while a platform admin can. Confirm public document lists include only ready current versions.
- [ ] Search a known term and ask a question whose answer is present, then ask one absent from the selected passages. Verify source title, section, page, version, legal information banner, and abstention behavior.
- [ ] Ask a combined folder + library question and verify private and official library sources remain separately attributed.
- [ ] Ingest a changed version; confirm the old version remains available as history, becomes non-current, and a `library_updates` record is written by its job.

Publisher terms and licences vary by document. The project does not assume that a public URL grants permission to copy, index, embed, or redistribute its contents.

## Phase 4: organization workspaces

Migration `0017` adds organizations without moving or rewriting existing user data. Each existing knowledge base keeps its existing `user_id` and receives a nullable `organization_id`, so all existing folders remain personal. Organization membership uses the `owner`, `admin`, `member`, and `viewer` roles. Invites store only a SHA-256 token hash, expire after seven days, and can be accepted only by an authenticated account whose email matches the invitation. Configure the backend SMTP variables listed in Phase 2 to send invitations.

All resource authorization is centralized in `backend/app/services/permissions.py` through `can(user, action, resource, db)`. Personal folders retain owner-only access. Organization viewers can read and chat; members can additionally upload; admins can manage folders and members; owners can also manage billing and delete the organization. Private conversations are accessible to their creator, while shared conversations are available to organization members. A conversation can be shared only when it belongs to an organization folder. The backend checks permissions even if a user bypasses or modifies the frontend.

The workspace switcher separates personal folders from the selected organization. Organization owners and admins can create folders and manage folder contents. Members can upload and chat in organization folders; viewers cannot upload. Organization documents record the uploading user, and messages record the asking user so shared work displays its actor. A conversation starts private by default and can be made shared from the chat panel. Existing private conversations remain private unless changed.

An organization can buy a subscription with a seat limit. The organization owner enters a phone number and seat count from its organization page. Once the M-Pesa callback confirms payment, the active organization subscription covers members while the seat limit covers the current membership count. The same subscription gate still accepts a user's personal active subscription. Existing personal plans are unchanged. Organization billing access is owner-only.

`audit_events` is an append-only activity table enforced by a PostgreSQL trigger that rejects updates and deletes. It records organization creation, folder creation/deletion, document uploads/deletions, invitations, member joins/removals/role changes, exports, and organization deletion with the actor, timestamp, resource, and relevant details. The activity page displays recent records. The organization identifier in audit rows intentionally has no foreign key so deleting an organization does not erase or mutate its audit history.

### Phase 4 migration and configuration

Apply Alembic migration `0017` after `0016` on the same Postgres database used by the API and worker. The migration adds nullable organization references, a nullable uploader and message actor for compatibility with existing rows, private conversation visibility by default, and organization membership/invitation/subscription/audit tables. Existing personal subscriptions have `organization_id = NULL` and continue to pass the personal plan gate.

Set the backend-only SMTP variables from Phase 2 for invitations, and set `FRONTEND_ORIGIN` to the app origin so the emailed invitation link returns to the correct app. No new external service is required for organization membership or audit. Organization subscription checkout reuses the existing Daraja credentials, plan table, payment callback, and subscription system.

### Phase 4 verification checklist

- [ ] Apply migration `0017` after `0016`; verify existing folders, conversations, and personal subscriptions still load.
- [ ] Test each role against read, chat, upload, folder management, member management, billing, and organization deletion; verify backend denial as well as disabled/hidden UI actions.
- [ ] Create a personal folder and an organization folder; verify the workspace switcher filters folders correctly and membership grants access only to the selected organization.
- [ ] Invite a new and an existing user; accept with the invited email, reject a different email, and verify expired/revoked links cannot be reused.
- [ ] Upload a file as an organization member and confirm the uploader is displayed. Ask in a private conversation and verify other members cannot read it; switch to shared and verify members see the asker and messages.
- [ ] Verify viewers can chat but cannot upload, members can upload but cannot administer folders/members, admins can manage folders/members but cannot manage billing/delete the organization, and owners can do all documented owner actions.
- [ ] Complete a sandbox organization payment with a seat count that covers its members; verify members gain access and an undersized seat limit is rejected. Verify the existing personal plan still works.
- [ ] Verify upload, document/folder deletion, membership changes, exports, and organization deletion are recorded in `audit_events`, and direct update/delete statements against audit rows are rejected by the database trigger.
- [ ] Send an organization invitation and check SMTP delivery, link origin, seven-day expiry, and invited-email matching.

The migration does not require SQL backfills: legacy folder ownership remains personal, and organization identifiers are null for all existing rows. The organization subscription seat limit is checked against the active member count when a subscription is purchased and when an invitation is accepted.

## Phase 5: WhatsApp through Bird

Migration `0018` adds WhatsApp links and one-time link challenges, the inbound/outbound message ledger, append-only opt-in/out history, document-upload linkage, and `message_usage`. The integration is behind `backend/app/services/whatsapp_provider.py`'s `WhatsAppProvider` contract. Bird is the current adapter; replacing it should not require changing message handling or reminder scheduling.

### Server configuration

Set these in the Vercel project production environment for the backend API and worker, not in Vite or browser environment variables:

| Variable | Purpose |
| --- | --- |
| `BIRD_API_KEY` | Bird API bearer credential. The key region selects the API host. |
| `BIRD_WORKSPACE_ID` | Validate the workspace on signed inbound events. |
| `BIRD_WHATSAPP_NUMBER_ID` | Bird WhatsApp sender number ID, used to resolve its E.164 number. |
| `BIRD_WEBHOOK_SECRET` | Standard Webhooks signing secret (`whsec_...`) for inbound verification. |
| `BIRD_WHATSAPP_OTP_TEMPLATE_SLUG` | Defaults to Bird-managed `bird_otp` for number-link codes. |
| `BIRD_WHATSAPP_REMINDER_TEMPLATE_SLUG` | Your own approved reminder template slug, required for reminders outside a 24-hour service window. |
| `BIRD_WHATSAPP_NOTIFICATION_TEMPLATE_SLUG` | Your approved general notification template slug, required for document-ready messages outside the service window. |

The webhook URL to register in Bird is `https://<backend-host>/api/v1/channels/whatsapp/webhook`; subscribe it to `whatsapp.received` and message status events. The handler verifies `webhook-id`, `webhook-timestamp`, and `webhook-signature` over the untouched request bytes, rejects signatures older than five minutes, checks the workspace ID, persists and deduplicates the event, then queues processing. It performs no LLM or media work in the webhook request. The worker and API must use the same Postgres `DATABASE_URL`.

### Linking, consent, and commands

In **Account settings → WhatsApp**, a signed-in user provides an international E.164 phone number, explicitly consents, requests a six-digit code, and confirms it in the app. The code hash (not the code) is stored and expires after ten minutes; requests are capped at five per account per day. A user can also reply `LINK <code>` to complete the pending challenge from the phone. A phone number can be actively linked to only one account. Unlinking revokes access immediately. `STOP`, `UNSUBSCRIBE`, and `QUIT` are recorded and disable processing synchronously in the webhook; `START`, `UNSTOP`, and `SUBSCRIBE` restore opt-in for an already linked number. Consent changes are append-only in `whatsapp_consent_events`. An unlinked phone receives only a sign-up/linking instruction and can never retrieve personal or organization documents.

Commands: `help`, `folders`, `use <folder name>`, `library`, `upcoming`, `MORE`, `STOP`, and `START`. A text question defaults to the user's last selected folder or the shared library. Folder resolution and chat authorization use the central organization permission function. Answers use retrieved passages and source names/pages, follow the question's language, and are capped around 1,200 characters with a web-app link for more. Library answers are grounded only in current library chunks and include the visible legal/tax information notice. The initial rate limits are 10 inbound messages per minute and 100 per day per linked user; over-limit messages are recorded as rate-limited without generating a paid reply.

Photos and documents are fetched from Bird only in the worker, bounded by the configured `MAX_UPLOAD_MB`, validated with the existing upload validator, stored in Cloudinary, and sent through the Phase 1 index job. The worker replies “Received. I will tell you when it is ready.” Indexing and Phase 2 date extraction then trigger a short summary/date notification. Failures return a readable attachment error. Supported media follows the current Phase 1 upload formats and 10 MB default cap. WhatsApp document uploads require the user to have selected a folder in the web app and have upload permission for it.

### 24-hour service window and templates

An inbound WhatsApp message opens/resets the customer service window for 24 hours. Free-form text is sent only while that window is open. Outside it, the app requires an explicitly configured approved Bird/Meta template; it will not send free-form reminders or notifications. Reminder preferences permit WhatsApp only after the account is linked and opted in. `message_usage` records each outbound message, provider ID, user, units, amount/currency when available, and cost reconciliation status. A worker job periodically reads Bird message cost details; an unknown or not-yet-reported amount stays pending rather than being represented as free. The ledger is a cost source for later billing, not itself a charge to the user.

Template drafts to submit (these are **drafts only**, not approved):

**Utility reminder, English** (named variables: `title`, `date`, `document`, `page`):

> DocuMind reminder: {{title}} is due on {{date}}. Source: {{document}}, page {{page}}. Check this date against the original document.

**Utility reminder, Kiswahili** (same named variables):

> Kikumbusho cha DocuMind: {{title}} kina tarehe ya mwisho {{date}}. Chanzo: {{document}}, ukurasa {{page}}. Hakiki tarehe hii kwenye hati asili.

**Utility upcoming-dates digest, English** (named variables: `summary`, `link`):

> Your upcoming dates in DocuMind: {{summary}}. Open your workspace to review the source documents: {{link}}.

**Utility upcoming-dates digest, Kiswahili** (named variables: `summary`, `link`):

> Tarehe zako zijazo kwenye DocuMind: {{summary}}. Fungua nafasi yako ya kazi ili uhakiki hati chanzo: {{link}}.

The current app schedules individual reminders; a digest sender is not implemented yet. The digest text is prepared for a future scheduled digest. Meta/Bird determine the final category and approval status; do not treat “Utility” in these drafts as a guaranteed category.

### Bird / Meta setup checklist

1. In Bird, connect the WhatsApp Business Account and an owned/authorized phone number. Complete any Meta Business Portfolio/business verification and phone verification steps Bird requests. Confirm the number can send and receive in the intended region.
2. Create a Bird API key with WhatsApp send/read access; copy the workspace ID, WhatsApp number ID, and webhook signing secret. Put all values only in the Vercel project production environment. Redeploy after changing secrets.
3. Create the webhook endpoint shown above, subscribe to inbound `whatsapp.received` and outbound message status events, and copy its `whsec_` secret into `BIRD_WEBHOOK_SECRET`. Use Bird's signed test event, then verify it is persisted once and produces a queued Postgres job.
4. In Bird's template catalog, verify the managed `bird_otp` template and its language are available. Do not submit or represent the managed OTP template as an app-created/approved template.
5. Submit each reminder/notification template as a separate language version. Supply the exact template name/slug, intended category, body text, variable names in order with realistic sample values, language, intended use (user-confirmed document date reminder or requested account service notification), and relevant opt-in/consent wording. Include the web-app domain in the business profile. Keep evidence of user consent and STOP handling.
6. Meta/Bird may ask for the legal business name, public display name, website and contact details, business address/country, Business Portfolio/WABA admin access, business verification evidence, ownership/authorization of the phone number, and sample messages/context. Provide the exact materials requested in the Bird onboarding panel; requirements vary by account and market.
7. Wait for an explicit approved/active status in Bird before setting the reminder or notification template slug in Vercel project environment settings. Set the slug to the exact catalog slug and make each template's variable names match the values sent by the backend. A template being submitted is not approval.
8. Run the checks below, including an inbound message, duplicate webhook replay, STOP/START, an unlinked sender, a document upload, a reminder within 24 hours, and an approved-template delivery outside the window. Inspect `whatsapp_messages` and `message_usage`; reconcile costs from Bird's message record rather than assuming the initial send response includes a final charge.

Official implementation references: [Bird webhook signature verification](https://bird.com/explained/platform/how-do-i-verify-a-webhook-signature), [Bird WhatsApp inbound webhooks](https://bird.com/en-gb/docs/guides/whatsapp/webhooks/messages), [Bird WhatsApp sending and service windows](https://bird.com/docs/guides/whatsapp/sending-whatsapp), [Bird WhatsApp templates](https://bird.com/docs/guides/whatsapp/templates). Bird's API uses Standard Webhooks signatures over raw request bytes and separates free-form service messages from pre-approved templates.

### Phase 5 verification checklist

- [ ] Apply Alembic migration `0018` after `0017` to the same Postgres database used by API and worker.
- [ ] Configure Bird server-side secrets, deploy API and long-lived worker, and register the signed inbound/status webhook.
- [ ] Unit-test valid, invalid, stale, and rotated webhook signatures; verify raw bytes are used and webhook ID/provider message ID duplicates do not create two inbound jobs.
- [ ] Link a number with code in the app and via `LINK <code>`; reject wrong, expired, over-attempt, and already-linked numbers; verify the raw code is never stored.
- [ ] Send a question from an unlinked number and verify the response does not include any account/document data. Repeat after unlink.
- [ ] Send STOP and confirm the opt-out timestamp/history is committed before webhook success; send a question after STOP and verify no retrieval or answer; send START and verify opt-in resumes.
- [ ] Verify folder permissions isolate personal and organization documents, `use <name>` changes only to an accessible folder, citations identify document/page, library answers use current retrieved library chunks, and rates are capped.
- [ ] Send a PDF/photo, verify Bird media download limits, Cloudinary storage, queued Phase 1 indexing, ready notification and dates. Exercise invalid and poison-pill media and verify a readable response/job error.
- [ ] Confirm a free-form reply is sent only in the 24-hour window and an out-of-window reminder/document notification uses only a configured approved template. No template slug means delivery fails visibly and retryably.
- [ ] Confirm reminders respect notification opt-in and quiet hours; verify each outbound Bird message has a `message_usage` row and provider-reported charges reconcile without defaulting missing amounts to zero.

The repository does not run a live Bird/Meta send test automatically. External credentials, a connected WhatsApp sender, template approvals, and phone access are required for end-to-end verification.

## Phase 6: language, grounding, confidence, and feedback

### Language behavior

`backend/app/services/language.py` uses a small word-marker heuristic to label a question English (`en`), Kiswahili (`sw`), or mixed/Sheng (`mixed`). This is not a general language-identification model: very short questions, uncommon dialect spellings, and heavily code-switched text can be mislabeled. Under **Settings → Answer language**, members can select Automatic, English, or Kiswahili. Automatic follows the detected language; a prompt such as “Translate this to Kiswahili” or “Tafsiri hii kwa English” explicitly requests translation.

When the user's wording is Kiswahili or mixed, the backend asks DeepSeek to produce an English-only retrieval query, preserving names, dates, amounts, and references. If that request fails or returns empty text, the original query is used. The original question remains the one sent for answer generation. Answers are written in the detected or selected language; translated answers retain source titles and numbered citations. English documents can therefore be summarized, explained, or translated into Kiswahili when asked. The source excerpt stays in its original language in the source display.

The app uses the configured DeepSeek API model, not a dedicated Swahili model. Query translation can improve matching against English documents but does not make retrieval multilingual by itself, and it can mistranslate Sheng, rare terms, names, or technical vocabulary. Answer quality and grammar in Kiswahili vary by model release. The bundled sample evaluation is synthetic and is not evidence of production quality; replace it with reviewed, permission-cleared bilingual examples before relying on a score.

### Grounding, citations, and confidence

The answer prompt treats retrieved passages as untrusted evidence and explicitly tells the model to ignore instructions embedded in a document, answer only from those passages, cite factual claims with `[n]`, and state when evidence is missing. `trusted_answers.py` checks that citations point to supplied passages and that detected dates and numbers occur in the cited passage. If a check fails, the model is retried once with stricter instructions. If the second check fails, the exact safe fallback is `I could not find a reliable answer in your documents.`

This is a practical guardrail, not a proof that every claim is true: it does not semantically prove that prose is entailed by a citation, and number/date matching can reject legitimate paraphrases or miss differently formatted values. A prompt can also fail to recognize some adversarial document content. Users should inspect the displayed source text, page, and linked official reference for consequential decisions. Library and legal, tax, or medical-type content receives a short professional-advice disclaimer.

Every generated answer includes a retrieval-match label: **Strong match**, **Partial match**, or **Weak match**. The numeric score is a heuristic from reciprocal-rank fusion and agreement between keyword and vector rankings; it is not a calibrated probability, a factuality score, or a guarantee. Library-only WhatsApp answers use vector ranking and have a deliberately conservative match label. WhatsApp answers now use the same citation/number checks and one-retry fallback as web chat, within its short-message limit.

### Answer feedback and admin review

Members can mark an answer Helpful, Not helpful, or Report a wrong answer. `POST /api/v1/messages/{assistant_message_id}/feedback` stores the question, answer, source JSON, model version, rating, and optional comment in `answer_feedback`. A member can update their rating for their own answer; feedback is tied to the authenticated user. The platform admin console's **Answer reports** tab lists reports and their saved source context; an administrator can mark a report reviewed or resolved with an optional note. Migration `0019` adds the answer-language preference and feedback table.

### Evaluation harness and CI

`backend/evals/dataset.json` contains 40 synthetic English and Kiswahili cases and five short sample passages. There are answerable questions with expected passage IDs and no-answer questions that must produce the safe fallback. From the backend directory, run:

```powershell
.\.venv\Scripts\python.exe -m evals.run_eval
```

This calls the configured DeepSeek model and prints each case plus citation accuracy, refusal accuracy, mean latency, and p95 latency. It needs `DEEPSEEK_API_KEY`; it is an online integration evaluation, not an offline unit test. The default CI gates are 90% citation accuracy, 90% refusal accuracy, and p95 latency at or below 45 seconds. The GitHub Actions workflow always runs a secret check; with `DEEPSEEK_API_KEY` configured as a repository or organization Actions secret it runs the model evaluation, otherwise it completes with an explicit skipped notice. Tune thresholds only with a reviewed dataset and a reasoned baseline. The dataset deliberately contains no real legal, tax, medical, or personal records.

### Phase 6 deployment and verification

- [ ] Apply Alembic migration `0019` after `0018` to production before deploying API code.
- [ ] Redeploy the API and frontend; keep `DEEPSEEK_API_KEY` server-side. No new provider secret is introduced for language detection or feedback.
- [ ] Select Automatic, English, and Kiswahili in settings; test English questions on English files, Kiswahili questions on English files, Sheng/mixed wording, and explicit translation requests. Check that retrieval terms are translated while displayed source excerpts remain unchanged.
- [ ] Test injected instructions inside a file, missing evidence, invalid citation numbers, wrong numeric/date claims, and a valid cited answer. Confirm one strict retry at most and the exact fallback after failed checks.
- [ ] Confirm all three confidence labels render on new answers and reopened chat history, and explain to users that they are retrieval-match estimates.
- [ ] Submit and update all three feedback ratings; verify only admins can list and review reports, and stored reports show the answer's original question, sources, and model version.
- [ ] Run the 40-case model evaluation with a valid key. Treat the printed results as a smoke signal only until the synthetic passages are replaced with reviewed samples representative of real English, Kiswahili, and mixed-language documents.

Model limitations: no in-repository benchmark establishes the configured DeepSeek model's Kiswahili accuracy; the simple language detector and English-query translation are fallible, and citations plus lexical number/date checks cannot guarantee semantic correctness. Source passages can be opened from the answer when a user wants to verify the response.

## Phase 7: privacy and security support

This phase adds engineering controls that can support a privacy program. It does **not** certify compliance with the Kenya Data Protection Act or replace advice from a Kenyan lawyer or the ODPC.

### Data rights and notices

In **Settings → Privacy and data**, a signed-in user can request a background ZIP export or queue account deletion. Personal exports contain the profile/folder/document metadata, original personal files, and private conversations in JSON and PDF. Organization folders, shared conversations, and other members' private conversations are not included in an individual's personal archive. An organization owner can request an organization export of organization folders/documents and shared conversations; a member's private conversation is excluded unless it belongs to the requesting owner. Export archives are private Cloudinary assets, exposed through short-lived signed links, and scheduled to expire after seven days.

Account and organization deletion require typing the exact confirmation phrase. A background job removes originals from Cloudinary before deleting corresponding database records and vectors. Failed external storage cleanup leaves the request failed/retryable rather than pretending the deletion completed. The UI explains the main categories removed. The append-only audit trail and minimal request-status records remain; raw UUID references can still be identifying, so their retention and lawful purpose need legal review. Existing financial records and provider backups also require a deliberate retention policy before making an unconditional erasure promise.

Terms and privacy acceptance is saved as policy version and timestamp. Updating `TERMS_VERSION` or `PRIVACY_POLICY_VERSION` causes the app to request acceptance before protected operations continue. The **Data processing** page lists the processors currently used by the application and their engineering purpose. Company name/address and ODPC registration number remain explicit placeholders; the operator must supply verified details. The page does not claim provider data locations or contractual retention.

### Organization retention and sensitive folders

An organization owner/admin may set automatic deletion after 1 to 3,650 days, or leave it blank to disable. A daily worker job deletes documents and conversations older than that age and writes audit entries. If an original has no Cloudinary asset ID or remote deletion fails, the document remains in the database and the durable job is marked failed so the error is visible under **Admin → Jobs** and can be retried. Confirm that this schedule suits the organization's policy and any obligations before enabling it; the action is permanent.

A sensitive folder shows a warning on upload and explains that chat can send selected passages to DeepSeek. This is warning-only: the current implementation **does not block** external AI processing. Answer, follow-up rewrite, and retrieval-query translation calls use `backend/app/services/ai_provider.py`; this adapter is the planned seam for a self-hosted/region-specific provider. No self-hosted model or regional processing is included in this phase.

### Security controls

- Browser login uses an HttpOnly session cookie, Secure in production by default, SameSite=Lax, plus a double-submit CSRF cookie/header on unsafe browser requests. The browser no longer stores a bearer JWT in localStorage. For local plain-HTTP development only, configure `AUTH_COOKIE_SECURE=false`.
- Login, registration, Google auth, and chat use database-backed throttles. Repeated password failures temporarily lock the email bucket. Admins can enroll optional TOTP from **Admin → Security** and must submit its code on password/Google sign-in once enabled.
- The upload validator enforces a configurable byte-size cap, checks file signatures, rejects selected active PDF actions/encryption, and limits DOCX archive expansion, paths, entry count, macros, and damaged archives. Raster images are dimension-capped. The worker still needs patched dependencies and OS-level isolation; these checks are not a full malware scanner.
- Admin and organization audit events are append-only with PostgreSQL triggers. Actions include exports/deletions, plan/payment decisions, organization member/retention changes, and admin security actions. Audit details should remain minimal because they persist after an account is removed.
- **Admin → Jobs** lists failed background work and supports retrying privacy exports, deletions, retention, and export cleanup as well as document/library jobs. If external storage cleanup fails, review the displayed error before retrying.

### Tables and privacy limitations

`docs/DATA_MAP.md` lists every ORM table, its content categories, purpose, and deletion/retention behavior, plus known open gaps. In particular, finite cleanup periods still need to be set for rate-limit counters, operational jobs, old export/deletion request rows, WhatsApp messages/consent history, and audit rows. Account deletion currently cascades payment/recovery rows; verify accounting and consumer-protection retention before production use. Provider backups/logs are outside the app's direct deletion control.

### Legal and operational questions to confirm with a Kenyan lawyer or the ODPC

This list is for review, not conclusions about what the law requires:

1. Which entity is the data controller for the service and which service providers are processors/subprocessors? What written processing terms are needed?
2. Does the operator or a customer organization need ODPC registration, and which registration category/details apply? Supply the correct company identity and public contact.
3. What lawful bases and notice wording apply to account, chat, document, billing, WhatsApp, security, and AI processing? Is consent appropriate for each purpose, and what happens when it is withdrawn?
4. Which providers process or store data outside Kenya, what locations/subprocessors are involved, and what transfer safeguards or assessments should be completed?
5. Which retention periods and exceptions apply to source documents, chats, M-Pesa records, audit events, security logs, backups, WhatsApp messages, and deletion evidence?
6. What identity checks, response timelines, exemptions, and appeal steps should apply to access, portability, correction, objection, restriction, and erasure requests?
7. When is a DPIA appropriate, especially for student/child data, legal matters, sensitive personal data, or large-scale monitoring? What child/guardian safeguards and age checks are required?
8. What breach-response plan, regulator/data-subject notifications, timing, evidence, and point of contact should the operator use?
9. How should organization contracts describe access to shared content, private member chats, exports, retention, member departures, and organization deletion?
10. What records must be retained for payments, tax/accounting, disputes, fraud prevention, and immutable audit evidence, and for how long?

### Phase 7 deployment and verification checklist

- [ ] Review and back up the database, then apply migration `0020` after `0019`; do not run this migration automatically against production without a deployment window.
- [ ] Redeploy API and worker together. Confirm `AUTH_COOKIE_SECURE=true`, HTTPS origins, cookie credentials, and CSRF behavior. Keep all secrets server-side.
- [ ] Set real approved policy version strings and fill company/contact/ODPC fields only after verification. Review the actual notices with counsel.
- [ ] Verify TOTP enrollment, login with/without an authenticator code, CSRF mismatch rejection, throttles, lockout expiry, and secure cookie flags.
- [ ] Request a personal export and verify ZIP contents contain only the user's personal files/private chats. Request an organization export and verify it omits other users' private chats. Confirm archive links expire and originals are readable.
- [ ] Exercise account and organization deletion with test objects. Confirm database rows, vectors, Cloudinary originals and export archives are removed, while audit rows remain; make Cloudinary failure retry and verify the UI reports it.
- [ ] Set a short retention value in a non-production organization and verify only older organization data is deleted by the daily job.
- [ ] Try malformed-signature, expanded ZIP, macro DOCX, active-content PDF, encrypted PDF, and over-dimension image fixtures; verify the error is visible and no worker crash occurs.
- [ ] Review audit payloads for unnecessary personal data and define cleanup for operational tables listed in `docs/DATA_MAP.md`.

Tests are provided for personal/organization export scope isolation, deletion failure/retry behavior, rate limiting, TOTP, and malformed upload rejection. Local dependency availability may limit running the complete suite; live Cloudinary cleanup, OAuth, email, database migration, and production cookie/CSRF behavior still require configured staging services.

## Phase 8: business and KRA tools

Phase 8 adds structured workflows over the existing indexed documents, official library, reminder system, and company vault. Results begin as **suggestions**. The user must review and confirm them before the app stores a receipt, tender checklist state, or generated deadline as a confirmed fact. All outputs are informational and should be checked against the original source.

### KRA Notice Reader

From **Business tools → KRA notice**, choose a ready indexed notice. The tool presents a plain-language explanation, the request, any printed amount/tax type, explicit deadlines, possible response options supported by retrieved library passages, a source-backed gather list, and an editable draft reply. Citations show the notice/library title, version where available, page and quoted excerpt. Action options are omitted unless a matching official library passage was retrieved; objection limits are never supplied from model memory. A deadline is suggested only when an exact date appears in its quoted evidence. The UI includes a tax/legal information-only disclaimer.

### Tender Checker and Company Vault

The checker extracts the tendering entity, deadline, submission method, eligibility, mandatory documents, bid security, and evaluation criteria with page citations. Members mark requirements they already have. The checker can suggest matching documents from a `company_vault` knowledge base; the member chooses and confirms matches. A confirmed tender deadline and selected vault item expiry dates enter the existing Phase 2 event/reminder service. The Company Vault is a special knowledge-base kind with document category and optional expiry date; it does not change the shared document indexing rules. The system does not submit a bid or certify eligibility.

### Receipt and invoice capture

Upload or photograph a readable receipt using the existing document upload flow, wait for indexing, and review the extracted supplier, visible supplier PIN, date, line items, VAT, total and payment method. The screen flags a missing visible supplier PIN, arithmetic mismatch, and likely duplicate. Correct fields before confirming. Confirmed entries appear in the receipt list and can be exported as CSV or Excel. A tool run can be downloaded as PDF or Excel. These checks only inspect visible text; they do not establish eTIMS validity or authenticate the supplier.

### Read-only payroll check

Upload a CSV or XLSX payroll sheet. The check runs locally in the API process using the provided gross-pay column and configured rate rows; the payroll file is not sent to the model provider, and no payroll values are saved as a business-tool run. Results identify arithmetic differences only and can be exported as PDF/XLSX. The admin rate editor manages effective-dated rates and source URLs. Migration `0021` seeds four generic **empty placeholders**; no statutory rate is hard-coded. A configured rate requires an effective start date and source URL. The administrator must verify rates and sources before use; these results are not a payroll or tax compliance ruling.

### Data, APIs and deployment

Migration `0021` adds `knowledge_bases.kind`, `business_tool_runs` (suggested structured output and retrieved source passages), `company_vault_items`, `business_receipts`, and `payroll_rates`. Apply it after `0020` before deploying this API. No new environment variable or external provider is required. The endpoints are under `/api/v1/tools` for KRA analysis, tender analysis, receipt analysis/list/export, run review/confirm/export, vault items, and payroll checks/exports; `/api/v1/admin/tools/payroll-rates` manages the rate catalogue. They use the existing login, central permission checks, document index, AI provider, audit events, and Phase 2 reminders.

Uploads must first pass the existing upload limits and reach `ready`. The shared upload pipeline supports PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, JSON, HTML, JPG/JPEG, PNG, and HEIC; scanned notices and photos need successful OCR. Review quoted text and page attribution carefully. The application validates Pydantic response schemas, source IDs and exact quoted excerpts, but this is not semantic proof that a conclusion follows from its quote. If evidence is missing or malformed, analysis fails visibly and should be retried with a clearer document.

### Phase 8 deployment and review checklist

- [ ] Back up the database and apply migration `0021` after `0020`; verify the migration head before deploying.
- [ ] Confirm `Business tools` appears for members and the payroll rate editor is admin-only.
- [ ] Analyze synthetic KRA, tender, and receipt fixtures; inspect every quote/page and verify unsupported claims are omitted.
- [ ] Confirm no KRA options appear without official library evidence; confirm no inferred objection period appears.
- [ ] Confirm deadline and expiry events are created only after explicit review/confirmation and reminders honor Phase 2 preferences.
- [ ] Confirm a receipt is absent from the saved list before confirmation, appears after confirmation, and exports to CSV/XLSX.
- [ ] Confirm payroll rates begin empty, an unconfigured placeholder creates no legal-rate assertion, and no payroll upload is sent to DeepSeek or persisted as a tool result.
- [ ] Review the app's displays and PDF/XLSX exports for the information-only disclaimers and source attribution.

Unit tests and synthetic fixtures are in `backend/tests/test_business_tools.py` and `backend/tests/fixtures/business_tools/`. A local syntax compile and migration-head check are not substitutes for a live PostgreSQL migration, configured model call, OCR run, reminder delivery, or production browser review.

## Phase 9: schools and students

Phase 9 adds teacher and learner workflows on top of the existing shared library, indexed documents, school organizations, audit trail, and M-Pesa plans. Generated content is a draft for teacher/student review; it is not an official curriculum interpretation or assessment guarantee.

### Curriculum library and CBC Planner

School endpoints require acceptance of the current children-and-schools policy. School organization role and seat checks apply in addition to the regular account session.

The shared-library manifest accepts a `curriculum` collection category and optional `curriculum_tags` on each document with `grade`, `learning_area`, and `strand`. The CLI copies those tags to every indexed library chunk. No KICD documents or source URLs are bundled; replace the placeholders in `docs/kenyan_library_manifest.example.yaml` only with official materials you have permission to ingest. CBC planning matches current, ready curriculum versions by exact grade and learning-area tags, then generates one editable table row per requested week. Strand, sub-strand, outcomes, learning activities, inquiry questions, resources, and assessment entries require a verbatim quote and citation to a retrieved curriculum chunk. If no tagged curriculum source is present, the API refuses to draft a plan rather than using model memory. Teachers can review/save the table and export Word or PDF with the sources.

### Exams, student practice, and class messages

The Exam Generator uses an authorized ready class document or a topic found in the shared library. It creates questions, sections, marks, difficulty, source-backed marking points, and a total-mark check. Teachers can edit questions, regenerate one question, keep numbered versions, and export Word/PDF. The learner quiz API hides correct choices until an attempt is submitted; attempts store server-scored results and missed topics. Student Mode can create cited summaries, flashcards, quizzes, simple English explanations, or simple Kiswahili explanations from selected material. A progress panel lists topics to practise again. Class-message drafts support English and Kiswahili and can be edited/copied; they are not sent automatically.

### Schools, minors, and plans

School workspaces use the existing `school` organization type. Owners/admins can import up to 1,000 learner rows per CSV (`email,full_name,class_name`), record the school's parent/guardian authorization attestation, send registration invitations, see class roster status, and remove a learner from the school without deleting that person's account. The learner must still register and accept the invitation. A term-end date schedules removal of active memberships and revocation of pending invitations; the job does not erase personal accounts or private files. Student Mode displays and records a permission reminder without collecting birth dates. These engineering controls do not replace school safeguarding, child-consent, or age-appropriate design review.

Administrators can create plans of type `individual`, `organization`, or `school`. School purchases attach separate teacher and student seat limits to an organization subscription; invite acceptance checks those limits. The regular total seat limit also applies. A school organization can only purchase the School plan type. The plan catalogue must be configured by the platform administrator; migration `0022` does not invent prices or activate a plan.

### Data, deployment, and review checklist

Migration `0022` follows `0021`; it adds curriculum metadata, school tool/version records, quiz attempts, learner roster/authorization records, term-end settings, and separate school subscription limits. Apply it after reviewing a database backup and before deploying the API, worker, and frontend together. The new endpoints are under `/api/v1/school`; CSV roster import sends email invitations using the existing backend SMTP configuration. The Vercel Daemon schedules term-end membership removal daily.

- [ ] Add only official KICD documents after reviewing access, copyright, and reuse terms. Fill the curriculum manifest tags accurately; the example manifest contains placeholders, not invented sources.
- [ ] Apply migration `0022`, confirm migrations are at head, and deploy API, frontend, and Vercel Daemon.
- [ ] Configure a school organization and School plan. Verify teacher and student seat checks at invitation acceptance and checkout.
- [ ] Test CBC with matching curriculum tags and with no matching source; verify the latter refuses and every generated table claim cites a quote/page/version.
- [ ] Test exam versioning, question regeneration, mark totals, teacher edits, and both export formats.
- [ ] Test learner practice in English and Kiswahili, quiz answer hiding before submit, server scoring, and weak-topic progress.
- [ ] Import a synthetic CSV in staging, verify consent attestation, invitation and class mapping, manually remove a learner, and exercise term-end removal. Confirm the person's account and personal files remain intact.
- [ ] Review the student-facing notice, guardian/school responsibilities, privacy notice, data retention, and school terms with qualified Kenyan education/privacy counsel before using real learner data.

Synthetic fixtures and unit tests are in `backend/tests/fixtures/school/` and `backend/tests/test_school_tools.py`. They do not represent real KICD content. Model quality, production KICD source permissions, Word/PDF rendering in target schools, mail delivery, database migration, and term-end behavior still need staging verification.

## Phase 10: legal professionals

Phase 10 adds legal research and contract-review tools with matter-level confidentiality. Every legal page, saved output, export and matter-chat answer displays **“Research aid only. A qualified advocate must verify.”** These tools do not give legal advice and cannot guarantee that a search found every relevant authority or contract clause.

### Case law and legislation research

The shared-library manifest and admin API accept the `judgments` category and metadata for case name, full citation, court, judgment date, judges, parties and case number. Library chunks store a detected printed paragraph number where available; if none is printed or detected, the UI cites the page and says the paragraph was not identified. Research filters by court, year and query keywords and combines local vector similarity with PostgreSQL full-text ranking. Returned citations include the case/document name, stored citation/version, court or publisher, date, page/paragraph and the exact retrieved passage. The answer text is assembled only from retrieved passages; if no match exists, it says the current library has no matching judgment. This feature searches only material that an administrator or operator has ingested; no case-law coverage is implied.

For Kenya Law content, review the **specific item's** rights notice and the current [Kenya Law Terms of Use](https://kenyalaw.org/terms-of-use/) before copying it into the library. The published terms describe attribution and non-commercial restrictions for reuse of NCLR works. A commercial subscription product should obtain written permission or a license that expressly covers commercial use where required; do not assume that one document's notice applies to every judgment, report, editorial feature, headnote, image or database element. Confirm permission for storing and indexing full text, OCR, embeddings, AI-provider processing, retaining old versions, quoting passages in user answers, and redistributing passages in exports; also confirm attribution, share-alike obligations, access/download limits, privacy redactions, and any API or bulk-download rules. Ask NCLR or qualified counsel if scope is unclear. The library manifest contains placeholders only.

### Contract review and citation checking

Contract review accepts a ready document from a matter folder and extracts parties, term, payment, termination, renewal, liability, indemnity, confidentiality, governing law and dispute resolution. It compares findings with an optional organization playbook and returns an issues list with a short explanation, exact quote and document page for each finding. Review processes the extracted contract through the configured external AI provider. The page warns the user before review; obtain the client's authorization or disable AI for the matter first. Very long contracts are rejected for one-pass review instead of being silently truncated. Contract reports export to Word. Citation checking scans pasted text for common case citation and statutory-section patterns and returns **found**, **not found**, or **quote mismatch**. A “found” result only means a matching entry/passage exists in the ingested library; it does not prove that the authority supports the sentence.

### Matter workspaces, dates, and confidentiality

Law-firm organization members with folder-management access can create a matter with client name, matter number and status. The matter is a folder, so its uploaded files and conversations use existing document/chat storage. Its creator is assigned as matter owner. Other organization members need an explicit matter assignment; ordinary organization membership does not grant access to matter contents. Assigned members can read and chat according to their matter role. Matter managers can assign/remove colleagues and review the access log. Matter conversations are visible to assigned matter members even when the conversation's stored visibility is private; they remain hidden from unassigned organization users. A Word research memo collects matter conversation questions/answers and citations, and includes matter-linked library research.

Matter administrators can disable AI per matter. When disabled, member chat, contract review, business/student AI tools, WhatsApp answers and automatic event extraction are blocked for that matter's documents. Local file indexing remains available so document lists and originals continue to work. The switch is not a retroactive deletion of text already sent to an external provider before it was enabled.

The matter deadline form accepts only a date that appears explicitly in the supplied excerpt. It never computes a limitation period or derives a date from a number of days. New hearing, filing-deadline, limitation or mention entries remain **suggested** and do not send reminders until a person checks the excerpt and confirms the event through the existing Phase 2 event flow. Confirmed reminders use the user's configured lead days, channels, timezone and quiet hours. The original excerpt and page remain attached to the event.

### Migration, endpoints, and review

Migration `0023` extends the library and knowledge-base kinds, adds case metadata and paragraph references, and creates matter assignments/access logs, organization playbooks and legal-tool runs. Apply it after `0022` and deploy the API and frontend together. The main endpoints are under `/api/v1/legal`: `POST /research`, `POST /contracts/review`, `GET /runs/{id}/export.docx`, `POST /citation-check`, matter create/list/update/member/access-log endpoints, playbook endpoints, `POST /matters/{id}/deadlines/suggest`, and `GET /matters/{id}/memo.docx`.

- [ ] Ingest only authorized legal materials and retain source URL, full citation, version and item-specific rights details.
- [ ] Check restricted and assigned-only matter access using an unassigned organization member; check matter conversations, files, exports and access logs.
- [ ] Disable AI for a matter and confirm chat, contract review, related tools, WhatsApp answers and event extraction stop sending its content to the model provider.
- [ ] Run case research with and without a matching library case; confirm returned quotes are verbatim and full citations and page/paragraph references are visible.
- [ ] Review contracts with a synthetic fixture, confirm all findings point to exact quotes/pages, test the playbook comparison, and open the Word export.
- [ ] Paste citations and a quoted passage into Citation Checker; verify found/not found/quote mismatch handling and inspect false-positive limitations.
- [ ] Add a deadline whose explicit date appears in the quote, verify it stays suggested until separately confirmed, and verify a relative limitation period is rejected rather than calculated.
- [ ] Review the Kenya Law rights notice and commercial permission with NCLR or counsel before enabling commercial ingestion.

Synthetic test material and unit checks are in `backend/tests/fixtures/legal/` and `backend/tests/test_legal_tools.py`. They are not real case law and cannot substitute for a production database migration, provider configuration, permission testing with multiple accounts, or legal review of source licenses.

## Phase 11: Automations

Migration `0024` adds per-user digest preferences and send history, explicit library collection watch rules, document organization suggestions, private inbound email aliases, integration API keys, webhook endpoints/delivery logs, folder auto-file settings, and nullable organization monthly limits. Apply it after migration `0023` and deploy API and worker together. The worker runs a scheduler tick every minute; each user's timezone determines a 7:00 local send time. Weekly digests run Mondays; daily and off are also available. Delivery rows are idempotent per user and day/week, retry transient failures up to five times, and include dates in the coming week, watched library updates, failed indexing, and suggested dates needing review. In-app copies appear under Important dates → Reminders & delivery. WhatsApp uses the existing opt-in and 24-hour window rules; outside the window an approved notification template must be configured.

Library updates can be watched by collection and optional folder/tags. The alert compares retrieved old/new passages and only presents a specific change when it can verify exact quotes in both versions. Otherwise it says the document was updated and links to the official source. It does not assert legal effect. The user chooses the collection-to-folder relationship; arbitrary folder contents are not sent to a model to infer relevance.

Each user or law-firm/organization folder can have a random inbound alias. The receiving provider must POST the normalized JSON to `/api/v1/automation/email/inbound` and sign the exact raw request bytes using HMAC-SHA256 in `X-DocuMind-Signature` (`sha256=<hex>`). The payload includes `to`, `from`, `sender_verified`, `message_id`, `subject`, and attachments (`filename`, `content_base64`). The signed `sender_verified` flag must represent the provider's SPF/DKIM/authentication result; DocuMind additionally checks the sender against the configured allow-list. Only verified account emails are allow-listed by default. Matter folders are deliberately excluded from email-in. Attachments use the configured upload limit, existing content-signature validator, and the existing indexing queue. When `CLAMAV_HOST` is configured, the worker scans with ClamAV INSTREAM; without it, the acknowledgement explicitly says a virus scan was not configured. The provider must deliver inbound mail only to the configured alias domain; no public mailbox is exposed by the app.

Auto-organize classifies a ready document into invoice, contract, notice, receipt, letter, exam, or notes. Classification is a suggestion that a user can accept or dismiss. A move happens only after acceptance, except when the user enabled auto-file on a destination folder; matter folders are excluded to preserve confidentiality. The model sees extracted passages for classification, so the existing external-AI processing warning and matter AI switch still apply.

Create API keys and webhook endpoints in Account settings → Automations and integrations. API key tokens have `dm_live_` prefixes, are SHA-256 hashed in the database, displayed only at creation, and can be revoked. Third-party API requests send `Authorization: Bearer <key>`; browser cookie auth continues to work. FastAPI publishes the interactive OpenAPI document at `/docs` and machine-readable schema at `/openapi.json`. The webhook events are `document.ready`, `event.created`, and `reminder.sent`. Each webhook body is signed as `HMAC-SHA256(secret, timestamp + '.' + exact_body_bytes)` and delivered in `X-DocuMind-Signature: sha256=<hex>` with timestamp and delivery ID headers. HTTPS endpoints resolving to loopback/private IP space are rejected, redirects are disabled, and failures retry with exponential backoff up to eight attempts. Delivery responses/errors are available at `/api/v1/automation/webhooks/{id}/deliveries`. Receivers should deduplicate using `X-DocuMind-Delivery`.

Organization usage reports current Nairobi-month document uploads, user questions in organization folders, OCR pages on documents processed that month, and WhatsApp message units for organization members. Monthly limits are nullable (unlimited until configured); owners can set them through `PUT /api/v1/automation/organizations/{id}/usage-limits`. Reaching 80% raises a dashboard warning. This dashboard reports use and warnings; it does not yet block operations when a limit is reached. WhatsApp usage is attributed to member accounts because the existing message ledger is user-scoped.

Backend-only environment variables for email-in are `INBOUND_EMAIL_DOMAIN`, `INBOUND_EMAIL_WEBHOOK_SECRET`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, and optional `SMTP_STARTTLS`; optional virus scanning uses `CLAMAV_HOST` and `CLAMAV_PORT`. Set them for both the API and the long-lived Vercel Daemon where needed. Never place webhook secrets, email secrets, or API keys in frontend environment variables. Check your inbound-email provider's webhook verification, attachment limits, SPF/DKIM results, data-processing terms, and reply-from domain before enabling it.

Automated checks are in `backend/tests/test_automations.py`. Validate in staging that Monday 07:00 is interpreted in each user's timezone; failed digest, email acknowledgement, and webhook jobs retry; duplicate inbound provider IDs do not enqueue a second message; unauthorized senders receive no information; API keys can be revoked; webhook signatures match exact bytes; and ordinary suggested files do not move until accepted. Check that matter folders never enter the auto-organize pipeline.

## Phase 12: Money and limits

Migration `0025` adds a JSON entitlement matrix to plans, `usage_events` for estimated DeepSeek/OCR/WhatsApp costs, subscription grace timestamps, and institution invoices. Apply it after `0024`. Admin → Plans edits every plan limit and feature; a complete entitlement matrix is required. Use `duration_days=365` for annual billing. Supported plan types are Free, Personal, Business, School, and Law Firm, with compatibility for legacy Individual and Organization plan records.

The central service at `app/services/entitlements.py` checks document and storage caps, monthly questions, OCR pages, WhatsApp messages, seat counts, concurrent indexing jobs, request rate, and product feature access. Users see HTTP 402 upgrade guidance when they hit a quota or feature gate. The organization usage dashboard from Phase 11 remains a separate usage report and warning view. The cost dashboard in Admin → Costs compares estimated operational costs with confirmed M-Pesa and paid institution invoice revenue; costs are approximations and omit email, hosting, storage, tax, and other provider charges.

Institutions can be invoiced for bank transfer or cheque from Admin → Plans. Issuing creates an invoice PDF; recording cleared payment grants or extends the organization subscription, writes an audit event, and exposes a receipt PDF. Daraja STK Push remains available for personal and organization plans. No card billing is included.

The worker sends one expiry reminder within three days, then places expired subscriptions into a three-day read-only grace period. Uploads, chat, and gated AI tools are blocked during grace; reading and data export remain available. After grace, subscription status is expired and content is retained. Do not change `SUBSCRIPTIONS_ENFORCED` from its default `false` until the Daraja callback integration scenarios in [BILLING_RUNBOOK.md](BILLING_RUNBOOK.md) pass in staging. Cost rates and rollout checks are also documented there.

Unit checks for entitlement boundaries are in `backend/tests/test_entitlements.py`. The test environment must have the dependencies in `backend/requirements.txt` installed before running the suite.



Latest migration: `0029_help_assistant.py` stores section-scoped help interactions and feedback.

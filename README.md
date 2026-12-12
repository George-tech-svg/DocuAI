# DocuMind AI

DocuMind AI is a document workspace with a React frontend, FastAPI backend, PostgreSQL database, Cloudinary file storage, and a background worker. Users can upload files to a folder, ask questions about one selected file or the folder, and view cited passages from their documents. The assistant can also use general knowledge to explain the material in plain language while keeping the selected documents at the center of the answer.

This README covers setup, local development, migrations, and deployment. For the end-to-end product, role, technology, architecture, and data-flow guide, see [Complete System Guide](docs/COMPLETE_SYSTEM_GUIDE.md). For detailed feature, API, database, security, and operations notes, see [System Documentation](docs/SYSTEM_DOCUMENTATION.md). For environment variable names and secret classifications, see [Environment Inventory](docs/ENV_INVENTORY.md) and [Backend Environment Setup](backend/ENV_SETUP.md). Product direction is in [Product Vision](PRODUCT_VISION_KENYA.md).

## What the app supports

- Upload PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, JSON, HTML, JPG/JPEG, PNG, and HEIC files.
- Upload up to 10 separate files in one batch. The main workspace sends file data directly from the browser to Cloudinary; the API creates upload sessions and queues background indexing.
- The per-file limit defaults to 10 MB and can be raised with `MAX_UPLOAD_MB` up to the application limit of 50 MB. PDFs are limited to 5,000 pages; safe parsing and extracted-text limits also apply.
- Search and chat in the selected file or folder. The assistant uses retrieved passages for claims about the files and general knowledge to explain concepts. Source passages with file names/pages are available from the answer's source disclosure.
- Extract text from office documents and text files, and use Tesseract OCR for scanned PDF pages and images. Indexing runs in the background, so a successful upload is not immediately searchable.

The app does not accept every file format. Password-protected PDFs, macro-enabled Office files, and unsupported or damaged files can be rejected. OCR and AI answers can make mistakes; check important details against the original file.

## Screenshots

These screenshots show the public sign-in and registration screens. They were captured without signing in, so they contain no member documents or account data.

### Sign in

![DocuMind AI sign-in screen with Google and email/password options](docs/screenshots/01-sign-in.png)

Members can sign in with Google or with an email address and password. The page also links to help, the Terms of Service, and the Privacy Notice.

### Create an account and accept the terms

![DocuMind AI registration screen with the required Terms of Service and Privacy Policy checkbox](docs/screenshots/02-create-account.png)

Before creating an account, a new member must select the checkbox agreeing to both the Terms of Service and Privacy Policy. The same acceptance is required when registering with Google; the form stays blocked until consent is given.

### Open the shared Kenyan library

The Library page is inside the Admin console. Choose **Library** in the menu on the left. The **Shared Kenyan library** page is where an administrator adds public documents for people to search and ask questions about.

### Add a document to the library

Choose a group such as **Tax**, **Education**, or **Court cases**. Enter the document name, a short name, who published it, and its version or date. Choose the PDF, TXT, or DOCX file and press **Add document**. The official web link is optional; leave it blank if you do not have one. The file is added to the list while it is being indexed. After indexing finishes, people can find it and ask questions about it.

The empty group menu shown in the earlier admin screenshot was fixed by adding the standard groups to the database. If the menu is still empty in a new setup, run `npm run migrate` and press **Refresh**.

## Project layout

```text
backend/
  app/                    FastAPI routes, settings, database models, and services
  migrations/             Alembic database migrations
  requirements.txt        API and migration dependencies
  requirements-worker.txt API dependencies plus OCR and indexing dependencies
  worker.py               Durable background job worker
  Dockerfile              Worker image used by Vercel
  ENV_SETUP.md            Vercel variables and local environment instructions
frontend/
  src/                    React application and API client
  public/                 Static assets
  vercel.json             Frontend response headers
docs/
  SYSTEM_DOCUMENTATION.md Detailed architecture and operations guide
  ENV_INVENTORY.md        Runtime environment variable inventory
scripts/
  migrate.mjs             Repository-level Alembic migration command
vercel.json               Vercel services, API routing, and worker deployment
```

## Requirements

- Python 3.12 (the backend requires Python `>=3.12,<3.13`).
- Node.js and npm.
- PostgreSQL with the `pgvector` extension. Neon PostgreSQL is used by the hosted deployment.
- Cloudinary credentials to store uploaded files.
- A DeepSeek API key for chatbot answers.
- For local background indexing: Tesseract with English (`eng`) and Swahili (`swa`) data, libheif, and the Python packages in `backend/requirements-worker.txt`. The Vercel worker image installs these system packages itself.

## Local setup (PowerShell)

### 1. Configure the backend

Create `backend/.env`. The backend loads this file; operating-system environment variables override values in the file. Use your own database and provider credentials:

```dotenv
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST/DATABASE?sslmode=require
JWT_SECRET_KEY=replace-with-a-long-random-secret
FRONTEND_ORIGIN=http://127.0.0.1:3000
AUTH_COOKIE_SECURE=false
MAX_UPLOAD_MB=10
DEEPSEEK_API_KEY=
CLOUDINARY_CLOUD_NAME=
CLOUDINARY_API_KEY=
CLOUDINARY_API_SECRET=
```

Generate a private local JWT key with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Replace the database placeholder and JWT value before starting the backend. Cloudinary values are needed to upload files; `DEEPSEEK_API_KEY` is needed for AI answers. Keep real secrets in `backend/.env` and never place them in frontend variables or commit them.

Create a virtual environment and install the worker requirements (this file also installs the base API requirements):

```powershell
Set-Location .\backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-worker.txt
Set-Location ..
```

### 2. Configure the frontend development proxy

Create `frontend/.env` with:

```dotenv
VITE_DEV_API_PROXY_TARGET=http://127.0.0.1:8000
```

This makes Vite proxy `/api` requests to the local FastAPI server. For the normal same-origin setup, leave `VITE_API_BASE_URL` unset. Never put server secrets in a `VITE_*` variable; Vite embeds those values into the browser bundle.

### 3. Apply database migrations

From the repository root, with the backend virtual environment created and `DATABASE_URL` configured:

```powershell
npm run migrate
```

This applies pending Alembic migrations to the configured database without dropping existing tables or rows. Review [Database Rollback](docs/ROLLBACK.md) and [Backup and Restore](docs/BACKUP_RESTORE.md) before production database changes. Do not use `backend/sql/001_schema.sql` on an existing database; it is reference material for a new empty schema.

### 4. Start the services

Run each command in its own PowerShell terminal.

Backend API:

```powershell
Set-Location .\backend
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

Frontend:

```powershell
Set-Location .\frontend
npm install
npm run dev
```

Open <http://127.0.0.1:3000>. FastAPI is available at <http://127.0.0.1:8000> and its API docs at <http://127.0.0.1:8000/docs>.

Start the background worker in a third terminal after installing Tesseract, its `eng` and `swa` language data, and libheif:

```powershell
Set-Location .\backend
.\.venv\Scripts\Activate.ps1
python worker.py
```

Without a running worker, files can upload and be queued but will not finish indexing or become searchable. For Windows native OCR dependencies, follow the OS-specific instructions in [Backend Environment Setup](backend/ENV_SETUP.md).

## Environment variables

The local backend reads **only** `backend/.env` plus process environment variables. The frontend development server reads `frontend/.env` for `VITE_*` build/development settings. These files serve different purposes; `frontend/.env` is not a place for backend secrets.

Minimum hosted backend configuration:

| Variable | Needed for | Notes |
|---|---|---|
| `DATABASE_URL` | API, migration, worker | PostgreSQL/Neon URL for the same database across services. |
| `JWT_SECRET_KEY` | API, worker | Private, long random signing key. |
| `FRONTEND_ORIGIN` | API | Exact public site origin, such as `https://your-app.vercel.app`, with no trailing slash. |
| `DEEPSEEK_API_KEY` | AI answers | Keep server-side. |
| `CLOUDINARY_CLOUD_NAME` | Uploads | Cloudinary account name. |
| `CLOUDINARY_API_KEY` | Uploads | Server-side credential. |
| `CLOUDINARY_API_SECRET` | Uploads | Server-only secret; never use a `VITE_` prefix. |
| `AUTH_COOKIE_SECURE` | Hosted login | Leave enabled (`true`) for HTTPS production. Set `false` only for local plain-HTTP development. |
| `MAX_UPLOAD_MB` | Upload limit | Optional; defaults to 10 MB and is capped at 50 MB by the app. |

Google sign-in, email, WhatsApp, M-Pesa, and monitoring use additional optional variables. See the complete [environment inventory](docs/ENV_INVENTORY.md). Changing Vercel environment values requires a new deployment. Local `.env` changes never update Vercel settings.

## Deploy to Vercel

The repository-root [`vercel.json`](vercel.json) declares the Vite frontend, FastAPI backend, `/api/*` routing, and the `documind-index-worker` Daemon. Connect the GitHub repository to Vercel and keep the project root at the repository root so all three services can be built from this configuration.

1. Add the required backend variables from the table above in Vercel Project Settings → Environment Variables. Use Production (and Preview/Development only when those environments have their own credentials and databases).
2. Keep `DATABASE_URL` the same for the API and Daemon. The Daemon runs the OCR and indexing jobs queued by the API.
3. Set `FRONTEND_ORIGIN` to the active production domain. Leave `VITE_API_BASE_URL` unset when using the same-domain `/api/v1` route.
4. Confirm Cloudinary and DeepSeek credentials work. Add Google, email, payment, or WhatsApp settings only when enabling those features.
5. Run `npm run migrate` against the intended production database before deploying code that needs new schema changes. Keep the database URL in a private local environment variable or secret store; do not commit or paste it into source files.
6. Push or deploy the intended commit. Confirm the frontend, backend, and Daemon all build and use the same production environment/database. Check Daemon logs and upload a small test document to confirm it reaches `ready`.

See [Backend Environment Setup](backend/ENV_SETUP.md) for provider-specific setup and [System Documentation](docs/SYSTEM_DOCUMENTATION.md) for production checks and troubleshooting. A successful frontend deployment alone does not confirm that the API, database migrations, Cloudinary, AI provider, or background worker are healthy.

## Useful checks

From `frontend/`:

```powershell
npm run build
npm run check:help
```

From `backend/` with the virtual environment active:

```powershell
python -m pytest
python -m compileall -q app worker.py
```

Do not run staging load checks against production. Read [Staging Load Checks](loadtests/README.md) before using the k6 scripts.

## Data and security notes

- PostgreSQL stores user and folder records, extracted text, embeddings, chat history, and jobs. Cloudinary stores original files.
- The API and worker must use the same database and matching upload configuration.
- Never commit `.env` files, production credentials, customer documents, or real access tokens. Rotate credentials if they are exposed.
- Read [Security](SECURITY.md), [Data Map](docs/DATA_MAP.md), and the system documentation before changing access, retention, migration, or deletion behavior.

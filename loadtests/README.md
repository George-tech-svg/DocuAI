# Staging load checks

`chat-indexing.js` runs concurrent folder chats and a mixed workload of ordinary PDFs plus image/scanned PDFs to exercise OCR. The script refuses to start unless `TARGET_ENV=staging` and the request hostname exactly matches an explicit `STAGING_HOSTS` allowlist. It also rejects production-like hostnames and a `PRODUCTION_URL` match. Keep production out of the allowlist.

Use a dedicated staging account, isolated staging database/Cloudinary account, staging-only folder, and small non-sensitive PDF fixtures. Set `PDF_FIXTURE` to a text PDF and `OCR_PDF_FIXTURE` to a scanned/image-only PDF. Keep `STAGING_TOKEN` in the local shell secret store; do not place it in the repository or command history.

Example PowerShell setup:

```powershell
$env:TARGET_ENV = 'staging'
$env:BASE_URL = 'https://documind-staging.example.net'
$env:STAGING_HOSTS = 'documind-staging.example.net'
$env:PRODUCTION_URL = 'https://api.example.net'
$env:STAGING_KB_ID = '<staging-folder-uuid>'
$env:STAGING_TOKEN = '<short-lived-staging-token>'
$env:PDF_FIXTURE = '.\fixtures\text.pdf'
$env:OCR_PDF_FIXTURE = '.\fixtures\scanned.pdf'
k6 run .\loadtests\chat-indexing.js
```

The default ramp is 20 concurrent chat users and 6 indexing users for five minutes, with ramp-up/down. Adjust only for a staging capacity exercise. Confirm staging entitlements and provider spending limits first. Track p50/p95/p99 latency, HTTP failures, queue age, worker heartbeat, DB connections/CPU, OCR time, and estimated provider cost. Delete test uploads through the app after the run and verify Cloudinary cleanup jobs complete.

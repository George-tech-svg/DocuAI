# Billing, entitlements, and cost runbook

## Safe rollout

1. Apply Alembic migration `0025_money_and_limits` to the API and worker database.
2. Keep `SUBSCRIPTIONS_ENFORCED=false`. The application default remains false. Do not turn it on until the Daraja callback is exercised in staging for success, cancellation/failure, malformed metadata, amount mismatch, duplicate callback, and organization subscription cases, and the test suite has a passing callback integration test.
3. Configure prices and complete entitlement JSON in Admin → Plans. The editor requires every supported limit and feature so an omitted value cannot accidentally mean unlimited. Set `duration_days=365` for annual billing. Existing paid plans receive a broad compatibility entitlement set from the migration; review and reduce these values before enabling commercial quotas.
4. Configure deployment cost estimates: `DEEPSEEK_COST_PER_1K_TOKENS_KES` (default KSh 0.10), `OCR_COST_PER_PAGE_KES` (default KSh 0.50), and `WHATSAPP_COST_PER_MESSAGE_KES` (default KSh 0.25). These are estimates, not provider invoices. Update them from current provider rates and exchange assumptions.
5. Exercise uploads at the document/storage/concurrency boundary, question quota, OCR accounting, WhatsApp message quota, each feature gate, team and school seat caps, renewal, and grace expiry. Keep export and read routes available during grace.
6. For an institution paying by bank or cheque, Admin → Plans → Institution invoice issues an invoice PDF. After funds clear, use **Record payment and grant access**; this creates/extends the organization subscription, records an audit event, and makes a receipt PDF available.
7. Review Admin → Costs for estimated per-organization costs against confirmed Daraja and paid institution-invoice revenue. A negative margin needs a plan/rate or usage review.

## Payment callback acceptance checks

- STK Push uses a publicly reachable HTTPS callback and a callback token tied to one pending payment.
- A successful result must include a receipt and exact expected amount. Missing, malformed, or mismatched metadata is sent to reconciliation and does not grant access.
- Replayed callbacks must not extend a subscription a second time.
- Failed/cancelled callbacks must leave the subscription inactive.
- Verify personal and organization subscriptions, renewal extension, seat values, and PDF receipt ownership.
- Only after those checks and callback integration tests pass should an operator deliberately set `SUBSCRIPTIONS_ENFORCED=true` in the deployment environment. This flag is not enabled by this change.

## Expiry behavior

The worker checks subscriptions daily. It emails a reminder within three days of expiry, then moves an expired plan into a three-day `grace` period. During grace, users can read and export existing data but new uploads and chat/tool requests are blocked. After grace, status becomes `expired`; data is retained and remains exportable. Renewing access is handled by the existing M-Pesa flow or the institution invoice process.

## Cost ledger limitations

`usage_events` records estimated DeepSeek token, OCR-page, and WhatsApp-message usage with organization attribution when a request is scoped to a workspace. It is an operational estimate. Provider-reported WhatsApp charges remain in the existing message ledger. Personal usage is not shown in the organization margin view, and email, hosting, storage, tax, and payment processing costs are not included yet.

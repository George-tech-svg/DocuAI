# Policies hub operations and legal review

The public hub is `/policies`; its API is `/api/v1/policies`. The `/legal` routes remain for legal tools. Policy drafts are stored in `backend/policies/<slug>.<lang>.md` in English (`en`) and Kiswahili (`sw`). The migration seeds the first database version from these files. Edit the source files for future deployments, then publish the corresponding new version in Admin → Policies. Publishing retains prior versions and records a change note. Require acceptance for contractual changes and notify affected users where appropriate.

## Before publication

These texts are drafts and are not legal advice. A Kenyan advocate must review the English and Kiswahili versions together, confirm that translations preserve the same meaning, and approve the actual operating terms before publication. Keep `POLICIES_REVIEWED=false` until that review is complete. Only then set `POLICIES_REVIEWED=true` in the API environment; otherwise the public hub must continue showing its draft banner.

The drafts refer to the Data Protection Act 2019, Data Protection (General) Regulations 2021, and ODPC data-subject guidance. Confirm current law and the ODPC’s current guidance at review time. Specifically verify lawful bases, controller/processor roles, children’s data and school consent, rights and complaint routes, international transfers and safeguards, retention/deletion exceptions, breach response, direct marketing and WhatsApp consent, consumer and M-Pesa payment/refund rules, liability and dispute wording, professional confidentiality/privilege, and the actual subprocessors, regions, and contracts. Confirm that every service and claim in the text matches the deployed product.

## Exact placeholders to fill

- `[BILLING DETAILS TO CONFIRM]`
- `[COMPANY LEGAL NAME]`
- `[COMPLAINT RESPONSE TIME TO CONFIRM]`
- `[DATA PROTECTION CONTACT]`
- `[DELETION TIMING AND EXCEPTIONS TO CONFIRM]`
- `[EMAIL PROVIDER]`
- `[GOVERNING COURTS]`
- `[ODPC REGISTRATION NUMBER]`
- `[PHONE]`
- `[PHYSICAL ADDRESS]`
- `[PROVIDER REGION AND SAFEGUARDS TO CONFIRM]`
- `[PROVIDER REGION TO CONFIRM]`
- `[REGISTRATION NUMBER]`
- `[RETENTION PERIODS TO CONFIRM]`
- `[SECURITY RESPONSE TIME TO CONFIRM]`
- `[SUPPORT EMAIL]`

Do not replace an unknown value with a guess. If a placeholder is not applicable, have counsel decide how it should be stated and remove it from both languages.

## Statements requiring counsel or operational verification

- **Terms of Service:** confirm capacity and guardian wording, operator identity, feature-change and suspension terms, limits on liability, dispute process, governing law, and courts.
- **Privacy Policy:** confirm the lawful basis for each data use, actual data categories and purposes, retention, transfers, roles, rights process, ODPC contact route, and the operator’s contact details.
- **Cookies and Local Storage:** verify each cookie and browser-storage key, purpose, lifetime, and whether any optional storage requires consent. The current notice says no advertising trackers are added.
- **Acceptable Use:** confirm prohibited-use wording, monitoring, suspension, disclosure, and any legal obligations.
- **AI and Accuracy:** verify all model and service claims, human review expectations, and that no output is presented as professional advice.
- **Billing and Refunds:** confirm every displayed price and plan term, M-Pesa flow, cancellation method, failed-payment handling, refund eligibility/timing, tax treatment, and institution invoicing.
- **Data Processing and Providers:** confirm provider names, contractual entity, exact data, sub-processors, regions, transfer safeguards, retention, and actual contract terms.
- **Data Rights and Deletion:** confirm rights and identity checks, response times, export coverage, deletion timing, backup/audit exceptions, and complaint route.
- **Security:** confirm security controls, encryption settings, review cadence, incident handling, response time, and any certification statement before publication.
- **Children and Schools:** verify age thresholds, lawful basis, school/guardian authorization, roles of school and operator, retention, access, and student removal process.
- **Professional Users:** confirm confidentiality, privilege, client consent, record-keeping, suitability, and professional-rule wording for each intended profession.
- **Library and Content:** verify publisher permissions, source provenance, update cadence, correction process, and any reuse/licensing statement.
- **WhatsApp and Messaging:** verify opt-in/STOP behavior, templates, provider charges, message fees, data included in messages, delivery, and retention.
- **Complaints and Contact:** set a realistic complaint response time and verify support, data-protection, and ODPC contact details and process.
- **Organization Administrator:** confirm role allocation, member access, invitation and removal, export/deletion, retention, and incident responsibilities in each organization arrangement.

## Acceptance behavior

Registration records acceptance of the current Terms and Privacy versions. Other required policies are requested when a protected action first needs them; the client receives a `POLICY_ACCEPTANCE_REQUIRED:<slug>` response, opens the policy prompt, and records the selected current version with a keyed IP hash. Context addenda apply to school, professional matter, organization creation, and WhatsApp linking actions. Policy question text is not collected by this feature. Acceptance timestamps and versions are retained for audit.

## Helpful primary references

- [Kenya Data Protection Act, 2019 (ODPC copy)](https://odpc.go.ke/wp-content/uploads/2024/02/TheDataProtectionAct__No24of2019.pdf)
- [Data Protection (General) Regulations, 2021 (ODPC copy)](https://www.odpc.go.ke/wp-content/uploads/2024/03/THE-DATA-PROTECTION-GENERAL-REGULATIONS-2021-1.pdf)
- [ODPC data-subject rights](https://odpc.go.ke/rights-of-a-data-subject/index.html)
- [ODPC data protection laws](https://odpc.go.ke/data-protection-laws-kenya/index.html)

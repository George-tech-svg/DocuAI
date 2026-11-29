# Translate and summarise

The signed-in tool is available at `/language`. It accepts one ready document or pasted text, English or Kiswahili output, optional page bounds, and translation, summary, or both modes. The document action opens the same page for the selected file. Chat and WhatsApp accept `translate`, `summarise`/`summarize`, `tafsiri`, and `fupisha` requests for the selected document.

## API and processing

- `POST /api/v1/language/runs` creates a task. Tasks over four pages or 12,000 characters go to the durable worker queue.
- `GET /api/v1/language/runs` lists the caller's history. `GET /api/v1/language/runs/{id}` returns status, progress, page sections, and number/date warnings.
- `GET /api/v1/language/runs/{id}/export.pdf`, `.docx`, or `.txt` downloads a completed result. `DELETE` removes a run.
- `GET`, `POST`, `PUT`, and `DELETE /api/v1/language/glossary` manage approved terms; writes require a platform administrator.
- Access is checked through the shared `can(user, 'read', document, db)` permission function. Plans need `features.language_tools: true` and a monthly `limits.language_pages` value.
- Each new request writes one `language_pages` usage event. A cache hit for the same caller, text, language direction, mode, detail, and page range returns the existing run without charging again.

The worker splits source text by page, preserves page order, translates each page, and creates map-reduce summaries. The post-check compares detected number and date tokens and lists missing values for the user to verify. Low-confidence OCR pages are marked `[unclear]`. Results include the machine-translation disclaimer; matter documents show it prominently.

`LANGUAGE_MODEL` selects the translation model. The default is `deepseek-flash`. Glossary placeholder domains are seeded for tax, legal, school, and business terms. Administrators can replace them with approved translations.

## Evaluation

The synthetic bilingual set contains 32 passages across tax notices, contracts, school notices, and receipts. Run the preservation check from `backend`:

```powershell
.venv/Scripts/python.exe scripts/check_language_eval.py
```

The script checks all numeric and date-like values in each source passage against its paired translation.

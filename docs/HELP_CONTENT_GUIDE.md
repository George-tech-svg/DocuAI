# Help content and section guide

The approved Phase 13 audit contains 93 topics. The full section list is in [HELP_SECTION_AUDIT.md](HELP_SECTION_AUDIT.md). Stable IDs and English and Kiswahili entries are in [help_registry.json](../shared/help_registry.json), the source used by both frontend and backend. A packaged copy is stored in [backend/app/data/help_registry.json](../backend/app/data/help_registry.json) because the backend deploys from its own service root; `npm run check:help` verifies the copies stay identical. The Help Center groups each topic by area and links to the policy pages.

## Adding a section

1. Add a stable, lowercase dotted ID to the shared JSON registry. Do not rename IDs already in use.
2. Write English and natural Kiswahili titles and content. Keep titles to six words and sentences under 15 words.
3. Include a plain description, when to use it, three to six single-action steps, up to three tips, up to two warnings, valid related IDs, and three example questions.
4. Put a HelpLink beside the section heading and use the registry ID.
5. Run `npm run check:help` from `frontend`. CI rejects missing translations, fields, unknown links, unused topics, or invalid content lengths.
6. Check keyboard focus, Escape, focus return, reduced motion, mobile sheet, tablet drawer, and desktop overlay.

Do not include legal, tax, or medical advice. Explain abbreviations once. Use exact screen labels and remind people to check important details against original documents.

## Help interaction

`HelpProvider` owns the selected topic, drawer, assistant context, and language. `HelpLink` opens a desktop drawer or mobile bottom sheet. Close and Escape return focus to the trigger. Language selection is saved in user preferences when signed in and local storage for visitors. `POST /api/v1/help/ask` uses only the selected registry entry and its related entries. It never queries user files, folders, or library records. Exact quick-question matches use registry text without a model call. Other questions use `HELP_MODEL` with a 250-token limit and a five-minute in-process answer cache. Daily database-backed caps apply per user and IP. Feedback stores only the topic, language, and helpful flag; question text is cleared after 30 days.

The 30 bilingual prompt examples are in [help_assistant_questions.json](../backend/tests/evals/help_assistant_questions.json). Backend tests cover section isolation, off-topic refusal, prompt injection, endpoint caps, and these short registry answers. Backend dependency CI runs `backend/tests/test_help_assistant.py`.

CI ensures every topic appears in a HelpLink and each UI help ID exists in the registry. Add a help entry before shipping a new section.

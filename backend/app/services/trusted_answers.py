"""Generate, verify and safely fall back for source-grounded answers."""
import logging
import re
from fastapi import HTTPException
from app.services.answer_validation import FALLBACK_ANSWER, validate_grounded_answer
from app.services.llm import answer_question
from app.services.ai_provider import emit_chat_stream_event

DOMAIN_TERMS = re.compile(r'\b(legal|law|act|statute|tax|taxation|medical|medicine|health|diagnos(?:is|e)|treatment|clinical|sheria|kodi|matibabu|afya|utambuzi)\b', re.I)
logger = logging.getLogger(__name__)


async def trusted_overview_batch(question: str, context: str, passages: list[str], *,
                                 language: str, library_mode: bool = False,
                                 allowed_refs: set[int] | None = None) -> str:
    """Create citation-checked evidence notes for one bounded part of an overview."""
    for strict_grounding in (False, True):
        answer = await answer_question(
            question,
            context,
            library_mode=library_mode,
            answer_language=language,
            strict_grounding=strict_grounding,
            allow_general_knowledge=False,
            evidence_summary=True,
        )
        check = validate_grounded_answer(answer, passages, allowed_refs)
        if check.valid:
            return answer
        logger.warning(
            'Overview evidence batch failed citation checks; strict=%s: %s',
            strict_grounding,
            check.reasons,
        )
    logger.error('Overview evidence batch rejected after citation retry.')
    # Keep exhaustive overviews usable when the model ignores citation
    # instructions. Preserve a short, extractive note for each source passage;
    # the final synthesis still receives the original source IDs and is checked
    # against them before it is returned to the user.
    notes = []
    for line in context.splitlines():
        cleaned = line.strip()
        match = re.match(r'^\[(\d+)\]\s.*?:\s*(.+)$', cleaned)
        if match:
            reference, text = match.groups()
            if int(reference) not in (allowed_refs or set()):
                continue
            first_sentence = re.split(r'(?<=[.!?])\s+', text.strip(), maxsplit=1)[0]
            if first_sentence:
                notes.append(f'Source passage: {first_sentence} [{reference}]')
            continue
        references = list(dict.fromkeys(re.findall(r'\[(\d+)\]', cleaned)))
        references = [reference for reference in references
                      if int(reference) in (allowed_refs or set())]
        if cleaned and references:
            notes.append(f'{cleaned} ' + ' '.join(f'[{reference}]' for reference in references))
    if notes:
        logger.warning('Using extractive source notes after overview citation retries.')
        return '\n'.join(notes)
    raise HTTPException(502, 'Could not verify part of the selected documents. Please try again.')


async def trusted_answer(question: str, context: str, passages: list[str], *, language: str,
                        library_mode: bool = False, strict_grounding: bool = False,
                        translation_target: str | None = None, whatsapp_mode: bool = False,
                        document_overview: bool = False, allow_general_knowledge: bool = False,
                        citation_allowed_refs: set[int] | None = None):
    if not passages:
        if allow_general_knowledge and not library_mode and not translation_target:
            answer = await answer_question(question, context, answer_language=language,
                whatsapp_mode=whatsapp_mode, document_overview=document_overview,
                allow_general_knowledge=True, document_context_missing=True)
            return answer, False
        return FALLBACK_ANSWER, False
    answer = await answer_question(question, context, library_mode=library_mode,
        answer_language=language, strict_grounding=strict_grounding,
        translation_target=translation_target, whatsapp_mode=whatsapp_mode,
        document_overview=document_overview, allow_general_knowledge=allow_general_knowledge)
    check = validate_grounded_answer(answer, passages, citation_allowed_refs)
    should_retry = (
        not allow_general_knowledge
        or library_mode
        or answer.strip() == FALLBACK_ANSWER
        or (citation_allowed_refs is not None and not allow_general_knowledge)
    )
    if not check.valid and should_retry:
        await emit_chat_stream_event({'type': 'replace'})
        logger.warning('Document answer failed citation checks; retrying with stricter grounding: %s', check.reasons)
        answer = await answer_question(question, context, library_mode=library_mode,
            answer_language=language, strict_grounding=True,
            translation_target=translation_target, whatsapp_mode=whatsapp_mode,
            document_overview=document_overview, allow_general_knowledge=allow_general_knowledge)
        check = validate_grounded_answer(answer, passages, citation_allowed_refs)
    if not check.valid:
        if (allow_general_knowledge and not library_mode
                and answer.strip() and answer.strip() != FALLBACK_ANSWER):
            # For file chats, citation checks are a repair hint rather than a
            # reason to discard an otherwise useful answer and make a second
            # model call. Retrieved passages remain attached as sources.
            logger.info('Keeping the conversational file answer despite citation-check warnings: %s', check.reasons)
        else:
            logger.error('Document answer rejected after retry; using safe fallback: %s', check.reasons)
            answer = FALLBACK_ANSWER
            await emit_chat_stream_event({'type': 'replace'})
            await emit_chat_stream_event({'type': 'token', 'text': answer})
    if library_mode:
        answer += '\n\n*General information only, not legal or tax advice. Check the official source.*'
    elif DOMAIN_TERMS.search(question) or DOMAIN_TERMS.search(context):
        answer += '\n\n*General information only, not professional advice.*'
    return answer, check.valid

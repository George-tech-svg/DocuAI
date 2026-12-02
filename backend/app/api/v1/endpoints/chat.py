"""Chat with indexed documents and save conversation history."""

import asyncio
import json
import logging
import re
from time import perf_counter
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from starlette.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from app.db.session import get_db, get_engine
from app.api.dependencies import current_user, subscribed_user
from app.models.user import User
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.schemas.chat import ChatRequest, ChatResponse, Source, ConversationResponse, MessageResponse
from app.services.document_service import owned_kb, owned_document
from app.services.retrieval import retrieve
from app.services.embeddings import embed_texts
from app.services.llm import organize_meeting_notes, rewrite_follow_up_question
from app.core.config import get_settings
from app.services.language import detect_language, requested_language, requested_translation_language, translate_search_query_to_english
from app.services.answer_validation import CITATION_RE, confidence_from_retrieval, FALLBACK_ANSWER
from app.services.trusted_answers import trusted_answer, trusted_overview_batch
from app.services.ai_provider import chat_stream_sink, stream_answer_tokens
from app.services.permissions import can
from app.models.entities import AuditEvent, LibraryCollection, LibraryDocument, LibraryChunk, KnowledgeBase, MatterAccessLog, MatterMember, OrganizationMember, AnswerFeedback
from app.services.security_controls import enforce_rate_limit
from app.services.user_guide import GUIDE_CONTEXT, GUIDE_PASSAGES, is_guide_question
from app.services.entitlements import enforce_limit, entitlement_context, record_ai_estimate, require_feature, record_usage
from sqlalchemy import literal_column
router = APIRouter(tags=['Chat'])
logger = logging.getLogger(__name__)

_OVERVIEW_QUESTION = re.compile(
    r"\b(?:summari[sz]e|summary|overview|main topics|key topics|gist|"
    r"what(?:'s| is) .{0,50} about|what does .{0,70} (?:doc|dcument|file|pdf|folder).{0,50}"
    r"(?:about|talk\w*|cover\w*|contain\w*|say)|tell me what .{0,60} (?:doc|dcument|file|pdf|folder))\b",
    re.I,
)


def _is_overview_question(question: str, scope_type: str, library_document_id: UUID | None = None) -> bool:
    has_selected_library_document = scope_type == 'library' and library_document_id is not None
    return (
        scope_type in {'document', 'folder', 'folder_library', 'document_library'}
        or has_selected_library_document
    ) and bool(_OVERVIEW_QUESTION.search(question or ''))


def _library_chat_base_query():
    return (
        select(LibraryChunk, LibraryDocument, LibraryCollection.name.label('collection_name'),
               LibraryCollection.category.label('collection_category'))
        .select_from(LibraryChunk)
        .join(LibraryDocument, LibraryDocument.id == LibraryChunk.library_document_id)
        .join(LibraryCollection, LibraryCollection.id == LibraryDocument.collection_id)
        .where(LibraryDocument.status == 'ready', LibraryDocument.is_current.is_(True))
    )


def _all_overview_chunks(db, knowledge_base_id, document_id=None):
    """Load every indexed passage for the selected file or every ready file in its folder."""
    query = select(DocumentChunk, Document.original_filename, Document.id).join(
        Document, Document.id == DocumentChunk.document_id
    ).where(
        Document.knowledge_base_id == knowledge_base_id,
        Document.status == 'ready',
    )
    if document_id is not None:
        query = query.where(Document.id == document_id)
    return db.execute(
        query.order_by(Document.id, DocumentChunk.chunk_index)
    ).all()


def _all_library_overview_chunks(db, document_id: UUID):
    """Load every passage from the explicitly selected current library document."""
    return db.execute(
        _library_chat_base_query()
        .where(LibraryDocument.id == document_id)
        .order_by(LibraryChunk.chunk_index)
    ).all()


_OVERVIEW_BATCH_SIZE = 24
_OVERVIEW_REDUCE_GROUP_SIZE = 8
_OVERVIEW_MAX_CONCURRENT_CALLS = 2
# Ordinary questions need enough evidence to compare sections and documents,
# while keeping the model request bounded. Broad overview requests use the
# exhaustive, batched path above instead.
_CHAT_EVIDENCE_LIMIT = 12


def _source_manifest(parts: list[str], sources: list[Source]) -> str:
    references = list(dict.fromkeys(
        int(reference)
        for part in parts
        for reference in CITATION_RE.findall(part)
    ))
    lines = []
    for reference in references:
        if not 1 <= reference <= len(sources):
            continue
        source = sources[reference - 1]
        details = [source.filename]
        if source.section_title:
            details.append(source.section_title)
        if source.page_number is not None:
            details.append(f'page {source.page_number}')
        if source.version_label:
            details.append(source.version_label)
        lines.append(f'[{reference}] {", ".join(details)}')
    return '\n'.join(lines)


async def _summarize_overview_context(question: str, context_parts: list[str],
                                     evidence_passages: list[str], sources: list[Source],
                                     language: str, library_mode: bool) -> tuple[str, int, int, set[int]]:
    """Read all passages in bounded, citation-preserving batches and reduce the notes."""
    semaphore = asyncio.Semaphore(_OVERVIEW_MAX_CONCURRENT_CALLS)
    total_input_characters = 0
    total_calls = 0

    async def summarize_groups(groups: list[list[str]], group_refs: list[set[int]],
                               include_manifest: bool) -> list[str]:
        nonlocal total_input_characters, total_calls
        contexts = []
        for group, allowed_refs in zip(groups, group_refs):
            context = '\n\n'.join(group)
            if include_manifest:
                manifest = _source_manifest(group, sources)
                if manifest:
                    context += f'\n\nOriginal source references:\n{manifest}'
            contexts.append((context, allowed_refs))
        total_input_characters += sum(len(context) for context, _ in contexts)

        async def summarize(context: str, allowed_refs: set[int]) -> str:
            async with semaphore:
                return await trusted_overview_batch(
                    question,
                    context,
                    evidence_passages,
                    language=language,
                    library_mode=library_mode,
                    allowed_refs=allowed_refs,
                )

        summaries = []
        for start in range(0, len(contexts), _OVERVIEW_MAX_CONCURRENT_CALLS):
            wave = contexts[start:start + _OVERVIEW_MAX_CONCURRENT_CALLS]
            results = await asyncio.gather(
                *(summarize(context, allowed_refs) for context, allowed_refs in wave),
                return_exceptions=True,
            )
            for result in results:
                if isinstance(result, BaseException):
                    raise result
                summaries.append(result)
        total_calls += len(contexts)
        return summaries

    groups, group_refs = [], []
    for start in range(0, len(context_parts), _OVERVIEW_BATCH_SIZE):
        end = min(start + _OVERVIEW_BATCH_SIZE, len(context_parts))
        groups.append(context_parts[start:end])
        group_refs.append(set(range(start + 1, end + 1)))
    summaries = await summarize_groups(groups, group_refs, include_manifest=False)
    while len(summaries) > _OVERVIEW_REDUCE_GROUP_SIZE:
        groups = [
            summaries[start:start + _OVERVIEW_REDUCE_GROUP_SIZE]
            for start in range(0, len(summaries), _OVERVIEW_REDUCE_GROUP_SIZE)
        ]
        group_refs = [
            {
                int(reference)
                for part in group
                for reference in CITATION_RE.findall(part)
            }
            for group in groups
        ]
        summaries = await summarize_groups(groups, group_refs, include_manifest=True)
    final_context = '\n\n'.join(summaries)
    manifest = _source_manifest(summaries, sources)
    if manifest:
        final_context += f'\n\nOriginal source references:\n{manifest}'
    total_input_characters += len(final_context)
    final_allowed_refs = {
        int(reference)
        for summary in summaries
        for reference in CITATION_RE.findall(summary)
    }
    return final_context, total_input_characters, total_calls, final_allowed_refs


def _compact_overview_sources(answer: str, sources: list[Source]) -> tuple[str, list[Source]]:
    """Keep only cited sources and remap their passage numbers for the response."""
    references = list(dict.fromkeys(int(value) for value in CITATION_RE.findall(answer)))
    if not references:
        return answer, sources[:12]
    if any(reference < 1 or reference > len(sources) for reference in references):
        logger.warning('Overview answer contains an out-of-range source reference; retaining the full source list.')
        return answer, sources
    remapped = {reference: index for index, reference in enumerate(references, 1)}
    compacted_answer = CITATION_RE.sub(
        lambda match: f'[{remapped[int(match.group(1))]}]',
        answer,
    )
    return compacted_answer, [sources[reference - 1] for reference in references]


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    is_archived: bool | None = None
    is_pinned: bool | None = None
    visibility: str | None = Field(default=None, pattern='^(private|shared)$')

class AnswerFeedbackRequest(BaseModel):
    rating: str = Field(pattern='^(up|down|report)$')
    comment: str | None = Field(default=None, max_length=2000)

class NotesOrganizationRequest(BaseModel):
    notes: str = Field(min_length=1, max_length=20000)
    knowledge_base_id: UUID | None = None

class NotesOrganizationResponse(BaseModel):
    formatted_notes: str

def _resolve_scope(db, user_id, data: ChatRequest):
    library_collection_id = data.library_collection_id
    library_document = None
    if data.library_document_id:
        library_document = db.get(LibraryDocument, data.library_document_id)
        if not library_document or library_document.status != 'ready' or not library_document.is_current:
            raise HTTPException(404, 'Current library document not found')
        if library_collection_id and library_collection_id != library_document.collection_id:
            raise HTTPException(422, 'The selected library document is not in that collection.')
        library_collection_id = library_document.collection_id
    if data.scope_type == 'library':
        knowledge_base_id = None
        document_id = None
        if data.scope_id is not None:
            library_collection_id = data.scope_id
            if library_document and library_document.collection_id != library_collection_id:
                raise HTTPException(422, 'The selected library document is not in that collection.')
        if library_collection_id and not db.get(LibraryCollection, library_collection_id):
            raise HTTPException(404, 'Library collection not found')
    elif data.scope_type == 'folder_library':
        if library_document:
            raise HTTPException(422, 'Use the document-and-library comparison scope for one library document.')
        knowledge_base_id = data.scope_id
        document_id = None
        if not knowledge_base_id: raise HTTPException(400, 'Choose a folder before combining it with the library.')
        owned_kb(db, user_id, knowledge_base_id, 'chat')
        if library_collection_id and not db.get(LibraryCollection, library_collection_id):
            raise HTTPException(404, 'Library collection not found')
    elif data.scope_type == 'folder':
        if library_document:
            raise HTTPException(422, 'Choose a library search scope to ask about a library document.')
        knowledge_base_id = data.scope_id
        document_id = None
        if not knowledge_base_id: raise HTTPException(400, 'Choose a folder before starting a folder chat.')
        owned_kb(db, user_id, knowledge_base_id, 'chat')
    elif data.scope_type in {'document', 'document_library'}:
        if not data.scope_id: raise HTTPException(400, 'Choose a document before starting a document chat.')
        document = db.scalar(select(Document).where(Document.id == data.scope_id))
        if document is None:
            raise HTTPException(404, 'Document not found')
        knowledge_base_id = document.knowledge_base_id
        document_id = document.id
        owned_document(db, user_id, knowledge_base_id, document_id, 'chat')
        if data.scope_type == 'document_library' and not library_collection_id:
            raise HTTPException(400, 'Choose a public document collection to compare with.')
        if data.scope_type == 'document_library' and not db.get(LibraryCollection, library_collection_id):
            raise HTTPException(404, 'Library collection not found')
        if data.scope_type == 'document' and library_document:
            raise HTTPException(422, 'Choose a library search scope to ask about a library document.')
    conversation = None
    if knowledge_base_id:
        knowledge_base = db.get(KnowledgeBase, knowledge_base_id)
        if knowledge_base and knowledge_base.kind == 'matter' and knowledge_base.matter_ai_disabled:
            raise HTTPException(403, 'AI features are disabled for this matter by the organization administrator.')
    if data.conversation_id:
        conversation = db.scalar(select(Conversation).where(
            Conversation.id == data.conversation_id,
            Conversation.knowledge_base_id == knowledge_base_id,
            Conversation.document_id == document_id,
            Conversation.scope_type == data.scope_type,
            Conversation.library_collection_id == library_collection_id,
            Conversation.library_document_id == data.library_document_id,
        ))
        user = db.get(User, user_id)
        if conversation is None or not can(user, 'chat', conversation, db):
            raise HTTPException(404, 'Conversation not found')
    if data.scope_type == 'folder' and db.scalar(select(Document.id).where(
        Document.knowledge_base_id == knowledge_base_id,
        Document.status == 'ready',
    ).limit(1)) is None:
        raise HTTPException(400, 'This folder has no ready documents yet. Upload a PDF, TXT, DOCX, JPG, PNG, or HEIC file and wait until it is ready before chatting.')
    if data.scope_type == 'document_library' and db.scalar(select(Document.id).where(
        Document.id == document_id,
        Document.status == 'ready',
    ).limit(1)) is None:
        raise HTTPException(400, 'This document is still being prepared and cannot be compared yet.')
    # An empty public library is a valid chat scope. Retrieval below will return
    # no evidence and the response will use the grounded fallback instead of
    # rejecting the request before guide questions or empty-state answers run.
    return knowledge_base_id, document_id, conversation, library_collection_id


@router.post('/chat/organize-notes', response_model=NotesOrganizationResponse)
async def organize_notes(data: NotesOrganizationRequest, user: User=Depends(current_user),
                         db: Session=Depends(get_db)):
    notes = data.notes.strip()
    if not notes:
        raise HTTPException(422, 'Enter some notes before asking AI to organize them.')
    subscribed_user(user, db)
    target_folder = owned_kb(db, user.id, data.knowledge_base_id, 'chat') if data.knowledge_base_id else None
    if target_folder and target_folder.kind == 'matter' and target_folder.matter_ai_disabled:
        raise HTTPException(403, 'AI features are disabled for this matter by the organization administrator.')
    enforce_limit(db, user, 'questions', knowledge_base=target_folder)
    _plan, _subscription, plan_entitlements = entitlement_context(db, user, target_folder)
    enforce_rate_limit(db, 'chat-user', str(user.id),
                       int(plan_entitlements.get('limits', {}).get('requests_per_minute', 10)), 60)
    formatted_notes = await organize_meeting_notes(notes)
    record_ai_estimate(db, user, notes, formatted_notes, knowledge_base=target_folder,
                       model=get_settings().DEEPSEEK_MODEL)
    db.commit()
    return NotesOrganizationResponse(formatted_notes=formatted_notes)

def _load_follow_up_context(user_id, data: ChatRequest):
    """Validate the requested scope and load recent turns before query rewriting."""
    with sessionmaker(bind=get_engine())() as db:
        _, _, conversation, _ = _resolve_scope(db, user_id, data)
        if conversation is None:
            return []
        recent = db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.message_index.desc(), Message.created_at.desc())
            .limit(8)
        ).all()
        return [{'role': item.role, 'content': item.content} for item in reversed(recent)]


def _prepare_guide_chat(user_id, data: ChatRequest):
    """Validate the selected chat location before answering from the guide."""
    with sessionmaker(bind=get_engine())() as db:
        knowledge_base_id, document_id, conversation, library_collection_id = _resolve_scope(db, user_id, data)
        return knowledge_base_id, document_id, conversation.id if conversation else None, library_collection_id


async def _answer_guide_chat(user: User, data: ChatRequest, language: str, translation_target: str | None):
    knowledge_base_id, document_id, conversation_id, library_collection_id = await run_in_threadpool(
        _prepare_guide_chat, user.id, data
    )
    with stream_answer_tokens():
        answer, supported = await trusted_answer(
            data.question, GUIDE_CONTEXT, GUIDE_PASSAGES, language=language,
            strict_grounding=True, translation_target=translation_target,
        )
    source = Source(filename="DocuMind user guide", excerpt="Step-by-step help for files, folders, teams, public documents, chats, tools, and privacy.")
    confidence_score = 1.0 if supported else 0.0
    answer_metadata = {
        'answer_language': language,
        'confidence_score': confidence_score,
        'confidence_label': 'Strong match' if supported else 'Weak match',
        'search_query': 'DocuMind user guide',
        'model_version': get_settings().DEEPSEEK_MODEL,
    }
    saved_conversation_id, assistant_message_id = await run_in_threadpool(
        _save_chat, user.id, knowledge_base_id, document_id, library_collection_id, data.library_document_id,
        data.scope_type, data.visibility, conversation_id, data.question,
        'DocuMind user guide', answer, [source], answer_metadata,
    )
    return ChatResponse(
        answer=answer, conversation_id=saved_conversation_id,
        assistant_message_id=assistant_message_id, sources=[source],
        answer_language=language, confidence_score=confidence_score,
        confidence_label=answer_metadata['confidence_label'], search_query='DocuMind user guide',
    )

def _prepare_chat(user_id, data: ChatRequest, search_query, query_vector, broad_overview=False):
    """Run chat authorization and retrieval in one worker-owned DB session."""
    with sessionmaker(bind=get_engine())() as db:
        knowledge_base_id, document_id, conversation, library_collection_id = _resolve_scope(db, user_id, data)
        ranked = []
        path_parts = []
        vector_count = keyword_count = 0
        retrieval_scores = []
        agreeing_passages = 0
        evidence_passages = []
        legal_categories = {'tax', 'employment', 'procurement', 'companies',
                            'data-protection', 'courts', 'judgments'}
        selected_collection = db.get(LibraryCollection, library_collection_id) if library_collection_id else None
        legal_library_mode = bool(selected_collection and selected_collection.category in legal_categories)
        if broad_overview and knowledge_base_id:
            overview_hits = _all_overview_chunks(db, knowledge_base_id, document_id)
            ranked.extend((rank, 'document', hit) for rank, hit in enumerate(overview_hits, 1))
            path_parts.append('document-overview-exhaustive')
        elif knowledge_base_id:
            private_hits, private_details = retrieve(db, knowledge_base_id, search_query, query_vector=query_vector, document_id=document_id, limit=_CHAT_EVIDENCE_LIMIT)
            ranked.extend((rank, 'document', hit) for rank, hit in enumerate(private_hits, 1))
            path_parts.append(private_details['path'])
            vector_count += private_details['vector_selected']; keyword_count += private_details['keyword_selected']
            retrieval_scores.append(private_details.get('top_fusion_score', 0.0))
            agreeing_passages += private_details.get('agreeing_passages', 0)
        if data.scope_type in ('library', 'folder_library', 'document_library'):
            if broad_overview and data.library_document_id:
                library_hits = _all_library_overview_chunks(db, data.library_document_id)
                ordered_library = []
                path_parts.append('library-document-overview-exhaustive')
            else:
                text_query = func.websearch_to_tsquery(literal_column("'simple'"), search_query)
                base = _library_chat_base_query()
                if library_collection_id: base = base.where(LibraryDocument.collection_id == library_collection_id)
                if data.library_document_id: base = base.where(LibraryDocument.id == data.library_document_id)
                vector_hits = db.execute(base.order_by(LibraryChunk.embedding.cosine_distance(query_vector)).limit(20)).all()
                tsv = func.to_tsvector(literal_column("'simple'"), LibraryChunk.content)
                keyword_hits = db.execute(base.where(tsv.op('@@')(text_query)).order_by(func.ts_rank_cd(tsv, text_query).desc()).limit(20)).all()
                fused = {}
                for rank, hit in enumerate(vector_hits, 1):
                    entry = fused.setdefault(hit[0].id, {'hit': hit, 'score': 0.0, 'vector': False, 'keyword': False})
                    entry['score'] += 1 / (60 + rank); entry['vector'] = True
                for rank, hit in enumerate(keyword_hits, 1):
                    entry = fused.setdefault(hit[0].id, {'hit': hit, 'score': 0.0, 'vector': False, 'keyword': False})
                    entry['score'] += 1 / (60 + rank); entry['keyword'] = True
                ordered_library = sorted(fused.values(), key=lambda entry: entry['score'], reverse=True)[:_CHAT_EVIDENCE_LIMIT]
                library_hits = [entry['hit'] for entry in ordered_library]
                path_parts.append('hybrid' if keyword_hits else 'vector-only')
            ranked.extend((rank, 'library', hit) for rank, hit in enumerate(library_hits, 1))
            legal_library_mode = legal_library_mode or any(
                len(hit) > 3 and hit[3] in legal_categories for hit in library_hits
            )
            if ordered_library:
                vector_count += sum(entry['vector'] for entry in ordered_library); keyword_count += sum(entry['keyword'] for entry in ordered_library)
                retrieval_scores.append(ordered_library[0]['score'])
                agreeing_passages += sum(entry['vector'] and entry['keyword'] for entry in ordered_library)
        combined = {}
        for rank, kind, hit in ranked:
            chunk = hit[0]
            entry = combined.setdefault((kind, chunk.id), {'kind': kind, 'hit': hit, 'score': 0.0})
            entry['score'] += 1 / (60 + rank)
        result_limit = max(12, len(ranked)) if broad_overview else _CHAT_EVIDENCE_LIMIT
        ordered = sorted(combined.values(), key=lambda entry: entry['score'], reverse=True)[:result_limit]
        sources, context_parts = [], []
        for i, entry in enumerate(ordered, 1):
            kind, hit = entry['kind'], entry['hit']; chunk = hit[0]
            if kind == 'library':
                doc, collection_name = hit[1], hit[2]
                name = f'{doc.title} — {doc.version_label}'
                sources.append(Source(filename=name, page_number=chunk.page_number, excerpt=chunk.content[:300], source_type='library', version_label=doc.version_label, section_title=chunk.section_title, source_url=doc.source_url))
                label = f'{name}, {chunk.section_title or "section not identified"}, page {chunk.page_number or "not identified"} ({collection_name})'
            else:
                _, name, doc_id = hit
                sources.append(Source(document_id=doc_id, filename=name, page_number=chunk.page_number, excerpt=chunk.content[:300]))
                label = f'{name}, page {chunk.page_number or "not identified"}'
            context_parts.append(f'[{i}] {label}: {chunk.content}')
            evidence_passages.append(chunk.content)
        has_processing_documents = bool(knowledge_base_id and db.scalar(select(Document.id).where(Document.knowledge_base_id == knowledge_base_id, Document.status.in_(['pending', 'processing'])).limit(1)))
        top_score = max(retrieval_scores, default=0.0)
        if broad_overview:
            confidence_score = None
            confidence_label = 'Document overview' if ordered else 'Weak match'
        else:
            confidence_score, confidence_label = confidence_from_retrieval(top_score, agreeing_passages)
        detail = {'path': '+'.join(path_parts) or 'library-only', 'vector_selected': vector_count, 'keyword_selected': keyword_count,
                  'legal_library_mode': legal_library_mode,
                  'top_fusion_score': top_score, 'agreeing_passages': agreeing_passages,
                  'confidence_score': confidence_score, 'confidence_label': confidence_label}
        return (conversation.id if conversation else None, knowledge_base_id, document_id,
                library_collection_id, sources, '\n\n'.join(context_parts), context_parts,
                evidence_passages, bool(ordered), has_processing_documents, detail)

def _save_chat(user_id, knowledge_base_id, document_id, library_collection_id, library_document_id, scope_type, visibility, conversation_id, question, search_query, answer, sources, answer_metadata):
    """Persist the completed exchange in a session owned by this worker."""
    with sessionmaker(bind=get_engine())() as db:
        if conversation_id:
            conversation = db.scalar(select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.knowledge_base_id == knowledge_base_id,
                Conversation.document_id == document_id,
                Conversation.scope_type == scope_type,
                Conversation.library_collection_id == library_collection_id,
                Conversation.library_document_id == library_document_id,
            ).with_for_update())
            user = db.get(User, user_id)
            if conversation is None or not can(user, 'chat', conversation, db):
                raise HTTPException(404, 'Conversation not found')
        else:
            kb = db.get(KnowledgeBase, knowledge_base_id) if knowledge_base_id else None
            resolved_visibility = visibility if kb and kb.organization_id and visibility == 'shared' else 'private'
            conversation = Conversation(
                user_id=user_id,
                knowledge_base_id=knowledge_base_id,
                document_id=document_id,
                library_collection_id=library_collection_id,
                library_document_id=library_document_id,
                visibility=resolved_visibility,
                scope_type=scope_type,
                title=question[:100],
                is_archived=False,
            )
            db.add(conversation)
            db.flush()
        kb = db.get(KnowledgeBase, knowledge_base_id) if knowledge_base_id else None
        if kb and kb.kind == 'matter':
            db.add(MatterAccessLog(knowledge_base_id=kb.id, actor_user_id=user_id,
                action='chat', resource_type='conversation', resource_id=str(conversation.id)))
        next_message_index = db.scalar(
            select(func.coalesce(func.max(Message.message_index), -1)).where(
                Message.conversation_id == conversation.id
            )
        ) + 1
        db.add(Message(
            conversation_id=conversation.id,
            message_index=next_message_index,
            role='user',
            actor_user_id=user_id,
            content=question,
            metadata_json=json.dumps({'search_query': search_query}),
        ))
        assistant_message = Message(
            conversation_id=conversation.id,
            message_index=next_message_index + 1,
            role='assistant',
            actor_user_id=user_id,
            content=answer,
            sources_json=json.dumps([s.model_dump(mode='json') for s in sources]),
            metadata_json=json.dumps(answer_metadata),
            model_name=answer_metadata.get('model_version'),
        )
        db.add(assistant_message)
        db.flush()
        db.commit()
        return conversation.id, assistant_message.id

@router.post('/chat', response_model=ChatResponse)
async def chat(data: ChatRequest, user: User=Depends(current_user), db: Session=Depends(get_db)):
    translation_command = bool(re.search(r'\b(translate|tafsiri|geuza)\b', data.question, re.I))
    summary_command = bool(re.search(r'\b(summari[sz]e|fupisha|muhtasari)\b', data.question, re.I))
    language_command = translation_command or (summary_command and data.scope_type == 'document')
    if language_command:
        if data.scope_type != 'document' or not data.scope_id:
            raise HTTPException(422, 'Select one ready document before asking to translate or summarise it.')
        from app.schemas.language_tools import LanguageRunCreate
        from app.api.v1.endpoints.language_tools import create_language_run
        prepared = await run_in_threadpool(_prepare_guide_chat, user.id, data)
        is_summary = bool(re.search(r'\b(summari[sz]e|fupisha|muhtasari)\b', data.question, re.I))
        target = requested_translation_language(data.question) or ('en' if is_summary else 'sw')
        mode = 'both' if is_summary and bool(re.search(r'\b(translate|tafsiri|geuza)\b', data.question, re.I)) else ('summarise' if is_summary else 'translate')
        run = await create_language_run(LanguageRunCreate(mode=mode, source_lang='auto', target_lang=target,
            detail_level='medium', document_id=data.scope_id), user=user, db=db)
        url = f'/language?run={run.id}'
        if run.status in {'queued', 'running'}:
            answer = f'Working on it. I will tell you when it is ready. [Open progress]({url})'
        else:
            snippet = (run.result_json or {}).get('summary') or (run.result_text or '')[:500]
            answer = f'{snippet}\n\n{(run.result_json or {}).get("disclaimer", "Machine translation. Not an official or certified translation. For legal, court or government use, ask a certified translator.")}\n\n[Open the full result]({url})'
        knowledge_base_id, document_id, conversation_id, library_collection_id = prepared
        metadata = {'language_run_id': str(run.id), 'answer_language': 'en', 'model_version': run.model}
        saved_conversation_id, assistant_message_id = await run_in_threadpool(
            _save_chat, user.id, knowledge_base_id, document_id, library_collection_id, data.library_document_id,
            data.scope_type, data.visibility, conversation_id, data.question, 'language tool',
            answer, [], metadata,
        )
        return ChatResponse(answer=answer, conversation_id=saved_conversation_id,
            assistant_message_id=assistant_message_id, sources=[], answer_language='en',
            confidence_score=1, confidence_label='Strong match', search_query='language tool')
    # Shared public-reference questions are available to every signed-in user;
    # private documents and combined folder chats still require an active plan.
    if data.scope_type != 'library':
        subscribed_user(user, db)
    target_folder = None
    if data.scope_type in ('folder','folder_library'):
        target_folder = db.get(KnowledgeBase, data.scope_id) if data.scope_id else None
    elif data.scope_type in ('document', 'document_library') and data.scope_id:
        selected_document = db.get(Document, data.scope_id)
        target_folder = db.get(KnowledgeBase, selected_document.knowledge_base_id) if selected_document else None
    if data.scope_type in ('library','folder_library','document_library'):
        require_feature(db,user,'library',target_folder)
    enforce_limit(db,user,'questions',knowledge_base=target_folder)
    _resolved_plan,_resolved_subscription,plan_entitlements=entitlement_context(db,user,target_folder)
    enforce_rate_limit(db, 'chat-user', str(user.id), int(plan_entitlements.get('limits',{}).get('requests_per_minute',10)), 60)
    started = perf_counter()
    try:
        if is_guide_question(data.question):
            language = requested_language(data.question, user.answer_language or 'auto')
            return await _answer_guide_chat(
                user, data, language, requested_translation_language(data.question)
            )
        stage_started = perf_counter()
        recent_messages = await run_in_threadpool(_load_follow_up_context, user.id, data)
        broad_overview = _is_overview_question(
            data.question, data.scope_type, data.library_document_id)
        search_query = data.question if broad_overview else await rewrite_follow_up_question(data.question, recent_messages)
        language = requested_language(data.question, user.answer_language or 'auto')
        translation_target = requested_translation_language(data.question)
        if detect_language(search_query) in {'sw', 'mixed'}:
            search_query = await translate_search_query_to_english(search_query)
        logger.warning('Follow-up query preparation completed in %.1f seconds (%s prior message(s)).', perf_counter() - stage_started, len(recent_messages))
        stage_started = perf_counter()
        needs_library_search_embedding = (
            broad_overview
            and data.scope_type in ('folder_library', 'document_library')
            and data.library_document_id is None
        )
        if broad_overview and not needs_library_search_embedding:
            query_vector = None
        else:
            query_vector = (await run_in_threadpool(embed_texts, [search_query]))[0]
        if query_vector is not None:
            logger.warning('Chat query embedding completed in %.1f seconds.', perf_counter() - stage_started)
        stage_started = perf_counter()
        (conversation_id, knowledge_base_id, document_id, library_collection_id, sources,
         context, context_parts, evidence_passages, has_hits, has_processing_documents,
         retrieval_details) = await run_in_threadpool(
            _prepare_chat, user.id, data, search_query, query_vector, broad_overview
        )
        logger.warning(
            'Chat retrieval completed in %.1f seconds (%s source(s)); path=%s, selected contributions vector=%s keyword=%s.',
            perf_counter() - stage_started, len(sources), retrieval_details['path'],
            retrieval_details['vector_selected'], retrieval_details['keyword_selected'],
        )
        stage_started = perf_counter()
        answer_context = context
        overview_input_characters = 0
        overview_batch_count = 0
        overview_allowed_refs = None
        if has_hits:
            if broad_overview:
                (answer_context, overview_input_characters, overview_batch_count,
                 overview_allowed_refs) = await _summarize_overview_context(
                    data.question,
                    context_parts,
                    evidence_passages,
                    sources,
                    language,
                    retrieval_details['legal_library_mode'],
                )
                logger.warning(
                    'Exhaustive overview read %s passage(s) in %s evidence batch(s).',
                    len(evidence_passages),
                    overview_batch_count,
                )
            with stream_answer_tokens():
                answer, _valid = await trusted_answer(data.question, answer_context, evidence_passages, language=language,
                    library_mode=retrieval_details['legal_library_mode'],
                    strict_grounding=(retrieval_details['confidence_label'] == 'Weak match' and not broad_overview),
                    document_overview=broad_overview,
                    translation_target=translation_target,
                    allow_general_knowledge=(
                        data.scope_type in ('document', 'folder')
                        or (data.scope_type in ('library', 'folder_library', 'document_library')
                            and not retrieval_details['legal_library_mode'])
                    ),
                    citation_allowed_refs=overview_allowed_refs)
            if broad_overview:
                answer, sources = _compact_overview_sources(answer, sources)
        elif has_processing_documents:
            answer = 'Your document is still being processed and is not searchable yet. Please wait until its status changes to ready, then ask again.'
        elif ((knowledge_base_id and data.scope_type in ('document', 'folder'))
              or (data.scope_type in ('library', 'folder_library', 'document_library')
                  and not retrieval_details['legal_library_mode'])):
            with stream_answer_tokens():
                answer, _valid = await trusted_answer(data.question, context, evidence_passages,
                    language=language, document_overview=broad_overview,
                    allow_general_knowledge=True)
        else:
            answer = FALLBACK_ANSWER
            if retrieval_details['legal_library_mode']:
                answer += '\n\n*General information only, not legal or tax advice. Check the official source.*'
        matter_folder = db.get(KnowledgeBase, knowledge_base_id) if knowledge_base_id else None
        if matter_folder and matter_folder.kind == 'matter':
            answer += '\n\nResearch aid only. A qualified advocate must verify.'
        logger.warning('Chat answer generation completed in %.1f seconds.', perf_counter() - stage_started)
        stage_started = perf_counter()
        answer_metadata = {'answer_language': language, 'confidence_score': retrieval_details['confidence_score'],
            'confidence_label': retrieval_details['confidence_label'], 'search_query': search_query,
            'model_version': get_settings().DEEPSEEK_MODEL}
        if broad_overview and has_hits:
            answer_metadata['overview_passages_read'] = len(evidence_passages)
            answer_metadata['overview_evidence_batches'] = overview_batch_count
        saved_conversation_id, assistant_message_id = await run_in_threadpool(
            _save_chat, user.id, knowledge_base_id, document_id, library_collection_id, data.library_document_id, data.scope_type, data.visibility, conversation_id,
            data.question, search_query, answer, sources, answer_metadata,
        )
        if broad_overview and has_hits:
            estimated_characters = (
                overview_input_characters
                + len(data.question) * (overview_batch_count + 1)
                + len(answer)
            )
        else:
            estimated_characters = len(data.question) + len(answer_context) + len(answer)
        token_estimate = max(1, estimated_characters // 4)
        rate = float(__import__('os').getenv('DEEPSEEK_COST_PER_1K_TOKENS_KES','0.10'))
        record_usage(db,user,'questions',1,knowledge_base=target_folder)
        record_usage(db,user,'deepseek_tokens',token_estimate,estimated_cost_kes=(token_estimate / 1000) * rate,
            knowledge_base=target_folder,details={'estimate':True,'model':get_settings().DEEPSEEK_MODEL})
        db.commit()
        logger.warning('Chat persistence completed in %.1f seconds; total %.1f seconds.', perf_counter() - stage_started, perf_counter() - started)
        return ChatResponse(answer=answer, conversation_id=saved_conversation_id, assistant_message_id=assistant_message_id,
            sources=sources, answer_language=language, confidence_score=retrieval_details['confidence_score'],
            confidence_label=retrieval_details['confidence_label'], search_query=search_query)
    except Exception:
        logger.exception('Chat request failed for user %s and scope %s after %.1f seconds.', user.id, data.scope_id, perf_counter() - started)
        raise


@router.post('/chat/stream')
async def chat_stream(data: ChatRequest, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    """Stream answer tokens as SSE, followed by the saved chat response metadata."""
    async def events():
        queue: asyncio.Queue = asyncio.Queue()

        def send(event: dict):
            queue.put_nowait(event)

        def encode(event: dict) -> str:
            return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"

        with chat_stream_sink(send):
            task = asyncio.create_task(chat(data, user, db))
            yield encode({'type': 'status', 'message': 'Searching your documents…'})
            try:
                while not task.done() or not queue.empty():
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=0.2)
                        yield encode(event)
                    except asyncio.TimeoutError:
                        continue
                response = await task
                yield encode({'type': 'done', 'response': response.model_dump(mode='json')})
            except HTTPException as exc:
                yield encode({'type': 'error', 'message': str(exc.detail)})
            except Exception:
                logger.exception('Streaming chat request failed for user %s.', user.id)
                yield encode({'type': 'error', 'message': 'Something went wrong while preparing the answer. Please try again.'})
            finally:
                if not task.done():
                    task.cancel()

    return StreamingResponse(events(), media_type='text/event-stream', headers={
        'Cache-Control': 'no-cache, no-transform',
        'X-Accel-Buffering': 'no',
    })

@router.get('/conversations', response_model=list[ConversationResponse])
def conversations(user: User=Depends(current_user), db: Session=Depends(get_db)):
    # The workspace only needs a bounded recent history for initial render. A
    # composite index avoids sorting an ever-growing account history on login.
    shared_org_folders = select(Conversation.id).join(KnowledgeBase, KnowledgeBase.id == Conversation.knowledge_base_id).join(OrganizationMember, OrganizationMember.organization_id == KnowledgeBase.organization_id).where(OrganizationMember.user_id == user.id, Conversation.visibility == 'shared', KnowledgeBase.kind != 'matter')
    assigned_matter_chats = select(Conversation.id).join(KnowledgeBase, KnowledgeBase.id == Conversation.knowledge_base_id).join(MatterMember, MatterMember.knowledge_base_id == KnowledgeBase.id).where(MatterMember.user_id == user.id)
    rows = db.scalars(select(Conversation).where((Conversation.user_id == user.id) | Conversation.id.in_(shared_org_folders) | Conversation.id.in_(assigned_matter_chats)).order_by(Conversation.is_pinned.desc(), Conversation.created_at.desc()).limit(200)).all()
    return [conversation for conversation in rows if can(user, 'read', conversation, db)]

@router.patch('/conversations/{conversation_id}', response_model=ConversationResponse)
def update_conversation(conversation_id: UUID, data: ConversationUpdate, user: User=Depends(current_user), db: Session=Depends(get_db)):
    conversation = db.get(Conversation, conversation_id)
    if conversation and not can(user, 'manage_folders', conversation, db):
        conversation = None
    if conversation is None:
        raise HTTPException(404, 'Conversation not found')
    changes = data.model_dump(exclude_unset=True)
    if changes.get('visibility') == 'shared':
        kb = db.get(KnowledgeBase, conversation.knowledge_base_id) if conversation.knowledge_base_id else None
        if not kb or not kb.organization_id:
            raise HTTPException(422, 'Only organization conversations can be shared.')
    for key, value in changes.items():
        if value is not None:
            setattr(conversation, key, value)
    db.commit()
    db.refresh(conversation)
    return conversation

@router.delete('/conversations/{conversation_id}', status_code=204)
def delete_conversation(conversation_id: UUID, user: User=Depends(current_user), db: Session=Depends(get_db)):
    conversation = db.get(Conversation, conversation_id)
    if conversation and not can(user, 'manage_folders', conversation, db):
        conversation = None
    if conversation is None:
        raise HTTPException(404, 'Conversation not found')
    kb = db.get(KnowledgeBase, conversation.knowledge_base_id) if conversation.knowledge_base_id else None
    if kb and kb.organization_id:
        db.add(AuditEvent(organization_id=kb.organization_id, actor_user_id=user.id, action='conversation_deleted', resource_type='conversation', resource_id=str(conversation.id), details={'title': conversation.title}))
    db.delete(conversation)
    db.commit()

@router.get('/conversations/{conversation_id}/messages', response_model=list[MessageResponse])
def messages(conversation_id: UUID, user: User=Depends(current_user), db: Session=Depends(get_db)):
    conversation = db.get(Conversation, conversation_id)
    if conversation and not can(user, 'read', conversation, db): conversation = None
    if not conversation:
        raise HTTPException(404, 'Conversation not found')
    saved_messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.message_index, Message.created_at)
    ).all()
    kb = db.get(KnowledgeBase, conversation.knowledge_base_id) if conversation.knowledge_base_id else None
    if kb and kb.kind == 'matter':
        db.add(MatterAccessLog(knowledge_base_id=kb.id, actor_user_id=user.id,
            action='read_conversation', resource_type='conversation', resource_id=str(conversation.id)))
        db.commit()
    response = []
    for message in saved_messages:
        try:
            sources = json.loads(message.sources_json) if message.sources_json else []
        except (TypeError, json.JSONDecodeError):
            sources = []
        try:
            metadata = json.loads(message.metadata_json) if message.metadata_json else {}
        except (TypeError, json.JSONDecodeError):
            metadata = {}
        actor = db.get(User, message.actor_user_id) if message.actor_user_id else None
        feedback_status = db.scalar(select(AnswerFeedback.rating).where(
            AnswerFeedback.user_id == user.id, AnswerFeedback.assistant_message_id == message.id).limit(1)) if message.role == 'assistant' else None
        response.append(MessageResponse(
            id=message.id,
            role=message.role,
            content=message.content,
            created_at=message.created_at,
            sources=sources,
            metadata=metadata if isinstance(metadata, dict) else {},
            actor_user_id=message.actor_user_id,
            actor_name=actor.full_name if actor else None,
            actor_email=actor.email if actor else None,
            feedback_status=feedback_status,
        ))
    return response

@router.post('/messages/{assistant_message_id}/feedback')
def submit_answer_feedback(assistant_message_id: UUID, data: AnswerFeedbackRequest,
                           user: User=Depends(current_user), db: Session=Depends(get_db)):
    assistant = db.get(Message, assistant_message_id)
    conversation = db.get(Conversation, assistant.conversation_id) if assistant else None
    if not assistant or assistant.role != 'assistant' or not conversation or not can(user, 'read', conversation, db):
        raise HTTPException(404, 'Answer not found.')
    question = db.scalar(select(Message).where(Message.conversation_id == conversation.id,
        Message.role == 'user', Message.message_index < assistant.message_index)
        .order_by(Message.message_index.desc()).limit(1))
    if not question:
        raise HTTPException(409, 'The question for this answer could not be found.')
    record = db.scalar(select(AnswerFeedback).where(AnswerFeedback.user_id == user.id,
        AnswerFeedback.assistant_message_id == assistant.id).with_for_update())
    if record is None:
        record = AnswerFeedback(user_id=user.id, assistant_message_id=assistant.id,
            conversation_id=conversation.id, question=question.content, answer=assistant.content,
            sources_json=assistant.sources_json or '[]', model_version=assistant.model_name or 'unknown',
            rating=data.rating, comment=data.comment, status='new')
        db.add(record)
    else:
        record.rating, record.comment = data.rating, data.comment
        record.status, record.review_note, record.reviewed_at = 'new', None, None
        record.reviewed_by_user_id = None
    db.commit()
    return {'id': record.id, 'rating': record.rating, 'status': record.status}

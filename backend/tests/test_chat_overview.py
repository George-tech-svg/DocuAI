import asyncio
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints import chat
from app.api.v1.endpoints.chat import (
    _all_library_overview_chunks,
    _all_overview_chunks,
    _compact_overview_sources,
    _is_overview_question,
    _summarize_overview_context,
)
from app.models.document import Document
from app.schemas.chat import Source
from app.services import trusted_answers
from app.services.answer_validation import validate_grounded_answer


def test_detects_plain_language_document_overview_requests():
    assert _is_overview_question('What does ths dcument talking about?', 'document')
    assert _is_overview_question('What does this document talk about?', 'document')
    assert _is_overview_question('Give me an overview of this file', 'document')
    assert _is_overview_question('What are the main topics?', 'folder')
    assert _is_overview_question('What does this folder cover?', 'folder_library')


def test_does_not_switch_specific_questions_to_overview_mode():
    assert not _is_overview_question('What does chapter 8 say about APIs?', 'document')
    assert not _is_overview_question('What does this document talk about?', 'library')


def test_detects_overview_for_a_selected_library_document_only():
    question = 'what is this document all about ?'
    document_id = UUID('00000000-0000-0000-0000-000000000001')

    assert _is_overview_question(question, 'library', document_id)
    assert not _is_overview_question(question, 'library')


def test_folder_overview_loads_every_chunk_from_all_ready_documents():
    knowledge_base_id = UUID('00000000-0000-0000-0000-000000000099')
    hits = [
        (SimpleNamespace(chunk_index=chunk_index), f'file-{document_index}', UUID(int=document_index))
        for document_index in range(1, 10)
        for chunk_index in range(40)
    ]

    class FakeDatabase:
        def execute(self, statement):
            self.chunk_query = statement
            return SimpleNamespace(all=lambda: hits)

    db = FakeDatabase()
    assert _all_overview_chunks(db, knowledge_base_id) == hits

    compiled = db.chunk_query.compile(dialect=postgresql.dialect())
    assert str(knowledge_base_id) in str(compiled.params.values())
    assert 'status' in compiled.string
    assert 'ready' in compiled.params.values()
    assert 'ORDER BY' in compiled.string.upper()
    assert ' LIMIT ' not in f' {compiled.string.upper()} '
    assert ' IN (' not in f' {compiled.string.upper()} '


def test_selected_document_overview_filters_every_chunk_to_that_document():
    knowledge_base_id = UUID('00000000-0000-0000-0000-000000000099')
    document_id = UUID('00000000-0000-0000-0000-000000000001')

    class FakeDatabase:
        def execute(self, statement):
            self.chunk_query = statement
            return SimpleNamespace(all=lambda: ['all document chunks'])

    db = FakeDatabase()
    assert _all_overview_chunks(db, knowledge_base_id, document_id) == ['all document chunks']

    compiled = db.chunk_query.compile(dialect=postgresql.dialect())
    assert str(knowledge_base_id) in str(compiled.params.values())
    assert str(document_id) in str(compiled.params.values())
    assert 'ready' in compiled.params.values()
    assert f'{Document.__tablename__}.id =' in compiled.string


def test_library_overview_loads_all_chunks_from_the_selected_current_document():
    document_id = UUID('00000000-0000-0000-0000-000000000001')

    class FakeDatabase:
        def execute(self, statement):
            self.chunk_query = statement
            return SimpleNamespace(all=lambda: ['all library chunks'])

    db = FakeDatabase()
    assert _all_library_overview_chunks(db, document_id) == ['all library chunks']

    compiled = db.chunk_query.compile(dialect=postgresql.dialect())
    assert str(document_id) in str(compiled.params.values())
    assert 'library_documents.is_current IS true' in compiled.string
    assert 'chunk_index IN' not in compiled.string
    assert ' LIMIT ' not in f' {compiled.string.upper()} '


def test_exhaustive_overview_batches_every_passage_and_reduces_with_source_ids(monkeypatch):
    passage_count = 24 * 9 + 1
    context_parts = [f'[{index}] report, page {index}: evidence {index}' for index in range(1, passage_count + 1)]
    passages = [f'evidence {index}' for index in range(1, passage_count + 1)]
    sources = [
        Source(filename='report.pdf', page_number=index, excerpt=f'evidence {index}')
        for index in range(1, passage_count + 1)
    ]
    calls = []

    async def summarize(_question, context, _passages, *, allowed_refs, **_kwargs):
        calls.append((context, allowed_refs))
        return f'Evidence from sources [{min(allowed_refs)}] and [{max(allowed_refs)}].'

    monkeypatch.setattr(chat, 'trusted_overview_batch', summarize)
    result, characters, batch_count, final_refs = asyncio.run(
        _summarize_overview_context(
            'What is this document about?',
            context_parts,
            passages,
            sources,
            'en',
            False,
        )
    )

    initial_batches = [(context, refs) for context, refs in calls if 'Original source references:' not in context]
    assert set().union(*(refs for _, refs in initial_batches)) == set(range(1, passage_count + 1))
    assert len(initial_batches) == 10
    assert batch_count == len(calls) == 12
    assert characters > sum(len(part) for part in context_parts)
    assert '[1]' in result
    assert final_refs


def test_overview_source_compaction_remaps_only_cited_sources():
    sources = [
        Source(filename=f'document-{index}.pdf', excerpt=f'evidence {index}')
        for index in range(1, 5)
    ]

    answer, compacted_sources = _compact_overview_sources('First claim [3]. Second claim [1].', sources)

    assert answer == 'First claim [1]. Second claim [2].'
    assert [source.filename for source in compacted_sources] == ['document-3.pdf', 'document-1.pdf']


def test_citation_validation_rejects_references_outside_the_supplied_batch():
    check = validate_grounded_answer('The document says this [2].', ['The document says this.'], {1})

    assert not check.valid
    assert 'citation does not refer to supplied evidence' in check.reasons


def test_overview_evidence_batch_retries_with_stricter_source_validation(monkeypatch):
    strict_attempts = []
    answers = iter(['This claim is unsupported [2].', 'This claim is supported [1].'])

    async def fake_answer(*_args, **kwargs):
        strict_attempts.append(kwargs['strict_grounding'])
        return next(answers)

    monkeypatch.setattr(trusted_answers, 'answer_question', fake_answer)
    answer = asyncio.run(
        trusted_answers.trusted_overview_batch(
            'What is the document about?',
            'Document text [1]: supported claim.',
            ['supported claim'],
            language='en',
            allowed_refs={1},
        )
    )

    assert strict_attempts == [False, True]
    assert answer == 'This claim is supported [1].'


def test_overview_evidence_batch_fails_explicitly_when_citations_stay_invalid(monkeypatch):
    async def fake_answer(*_args, **_kwargs):
        return 'Unsupported claim without citations.'

    monkeypatch.setattr(trusted_answers, 'answer_question', fake_answer)
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            trusted_answers.trusted_overview_batch(
                'What is the document about?',
                'Document text [2]: a claim.',
                ['a claim'],
                language='en',
                allowed_refs={1},
            )
        )

    assert error.value.status_code == 502
    assert 'Could not verify part' in error.value.detail


def test_overview_evidence_batch_uses_cited_source_notes_when_model_omits_citations(monkeypatch):
    async def fake_answer(*_args, **_kwargs):
        return 'Unsupported claim without citations.'

    monkeypatch.setattr(trusted_answers, 'answer_question', fake_answer)
    answer = asyncio.run(
        trusted_answers.trusted_overview_batch(
            'What is the document about?',
            'Document text [1]: a supported claim.',
            ['a supported claim'],
            language='en',
            allowed_refs={1},
        )
    )

    assert answer == 'Document text [1]: a supported claim. [1]'

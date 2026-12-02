from types import SimpleNamespace
from uuid import UUID

from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints.chat import (
    _evenly_spaced_chunk_indexes,
    _is_overview_question,
    _sample_library_overview_chunks,
)


def test_detects_plain_language_document_overview_requests():
    assert _is_overview_question('What does ths dcument talking about?', 'document')
    assert _is_overview_question('What does this document talk about?', 'document')
    assert _is_overview_question('Give me an overview of this file', 'document')
    assert _is_overview_question('What are the main topics?', 'folder')


def test_does_not_switch_specific_questions_to_overview_mode():
    assert not _is_overview_question('What does chapter 8 say about APIs?', 'document')
    assert not _is_overview_question('What does this document talk about?', 'library')


def test_detects_overview_for_a_selected_library_document_only():
    question = 'what is this document all about ?'
    document_id = UUID('00000000-0000-0000-0000-000000000001')

    assert _is_overview_question(question, 'library', document_id)
    assert not _is_overview_question(question, 'library')


def test_overview_sampling_spans_the_document():
    indexes = _evenly_spaced_chunk_indexes(60, 12)

    assert len(indexes) == 12
    assert indexes[0] == 0
    assert indexes[-1] == 59
    assert indexes == sorted(set(indexes))


def test_library_overview_loads_spread_chunks_from_the_selected_document():
    document_id = UUID('00000000-0000-0000-0000-000000000001')

    class FakeDatabase:
        def scalar(self, statement):
            self.document_query = statement
            return SimpleNamespace(id=document_id, chunk_count=60)

        def execute(self, statement):
            self.chunk_query = statement
            return SimpleNamespace(all=lambda: ['sampled hit'])

    db = FakeDatabase()
    assert _sample_library_overview_chunks(db, document_id, max_chunks=3) == ['sampled hit']

    compiled = db.chunk_query.compile(dialect=postgresql.dialect())
    assert 'library_documents.id' in compiled.string
    assert document_id in compiled.params.values()
    assert [0, 30, 59] in compiled.params.values()
    document_query = db.document_query.compile(dialect=postgresql.dialect())
    assert 'library_documents.is_current IS true' in document_query.string
    assert document_id in document_query.params.values()

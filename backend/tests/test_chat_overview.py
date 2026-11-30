from app.api.v1.endpoints.chat import _is_overview_question


def test_detects_plain_language_document_overview_requests():
    assert _is_overview_question('What does ths dcument talking about?', 'document')
    assert _is_overview_question('What does this document talk about?', 'document')
    assert _is_overview_question('Give me an overview of this file', 'document')
    assert _is_overview_question('What are the main topics?', 'folder')


def test_does_not_switch_specific_questions_to_overview_mode():
    assert not _is_overview_question('What does chapter 8 say about APIs?', 'document')
    assert not _is_overview_question('What does this document talk about?', 'library')

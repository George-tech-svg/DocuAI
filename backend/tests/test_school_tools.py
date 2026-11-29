from __future__ import annotations

import pytest
from pydantic import ValidationError

pytest.importorskip('fastapi')
pytest.importorskip('sqlalchemy')
pytest.importorskip('pgvector')

from app.api.v1.endpoints.school_tools import _verify_quotes
from app.schemas.school_tools import ExamRequest, QuizQuestion, SchoolEvidence


def test_school_claim_must_quote_an_ingested_source():
    evidence = SchoolEvidence(value='One half is one of two equal parts.', source_id='C1',
        quote='One half means one of two equal parts.')
    assert _verify_quotes(evidence, {'C1': {'title': 'Synthetic notes', 'quote': 'One half means one of two equal parts.'}})


def test_school_claim_rejects_nonexistent_source_and_invented_quote():
    evidence = SchoolEvidence(value='Invented outcome', source_id='C1', quote='This sentence is not in the material.')
    with pytest.raises(ValueError, match='does not match'):
        _verify_quotes(evidence, {'C1': {'quote': 'The source contains a different statement.'}})
    with pytest.raises(ValueError, match='does not match'):
        _verify_quotes(evidence, {'C2': {'quote': 'The source contains a different statement.'}})


def test_fixtures_are_explicitly_synthetic_and_contain_no_official_claims():
    from pathlib import Path
    root = Path(__file__).parent / 'fixtures' / 'school'
    curriculum = (root / 'curriculum_synthetic.txt').read_text(encoding='utf-8')
    notes = (root / 'class_notes_synthetic.txt').read_text(encoding='utf-8')
    assert 'not an official KICD' in curriculum
    assert 'not a real school record' in notes
    assert 'equal parts' in notes


def test_exam_difficulty_mix_must_cover_every_question():
    with pytest.raises(ValidationError):
        ExamRequest(topic='fractions', question_count=3,
            difficulty_mix={'easy': 1, 'moderate': 1, 'challenging': 0})


def test_quiz_correct_choice_must_exist_in_options():
    with pytest.raises(ValidationError):
        QuizQuestion(question='Which is one half?', options=['A', 'B'], correct_index=2,
            explanation='A half is one of two equal parts.', topic='fractions',
            evidence=SchoolEvidence(value='A half is one of two equal parts.', source_id='C1',
                quote='A half is one of two equal parts.'))

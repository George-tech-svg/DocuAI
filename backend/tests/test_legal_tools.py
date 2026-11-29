from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

pytest.importorskip('fastapi')
pytest.importorskip('sqlalchemy')
pytest.importorskip('pgvector')

from app.api.v1.endpoints.legal_tools import _date_is_explicit, _verify_legal_quotes
from app.schemas.legal_tools import LegalEvidence
from app.services.library_ingestion import _paragraph_for_chunk

FIXTURES=Path(__file__).parent/'fixtures'/'legal'


def test_synthetic_judgment_fixture_is_not_real_legal_material():
    text=(FIXTURES/'judgment_synthetic.txt').read_text(encoding='utf-8-sig')
    assert 'SYNTHETIC TEST FIXTURE' in text
    assert 'not a real Kenyan judgment' in text


def test_research_citations_require_exact_retrieved_quotes():
    quote='The parties agreed to deliver the sample goods by 10 May 2024.'
    claim=LegalEvidence(value=quote,source_id='J1',quote=quote)
    assert _verify_legal_quotes(claim,{'J1':{'quote':quote}})
    invented=LegalEvidence(value='A different claim',source_id='J1',quote='The law requires delivery in 30 days.')
    with pytest.raises(ValueError,match='not present'):
        _verify_legal_quotes(invented,{'J1':{'quote':quote}})


def test_chunk_paragraph_number_is_extracted_when_printed():
    assert _paragraph_for_chunk('[23] The court records the agreed schedule.')=='23'
    assert _paragraph_for_chunk('This excerpt has no paragraph marker.') is None


def test_legal_deadlines_must_be_explicit_in_the_excerpt():
    assert _date_is_explicit(date(2024,5,10),'The hearing is listed for 10 May 2024.')
    assert _date_is_explicit(date(2024,5,10),'The hearing is listed for 10/05/2024.')
    assert not _date_is_explicit(date(2024,5,10),'File a response within 30 days of service.')

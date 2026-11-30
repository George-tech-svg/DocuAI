import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import language_tools as endpoint
from app.schemas.language_tools import GlossaryInput, LanguageRunCreate
from app.services.language_tools import group_pages, number_date_warnings
from app.models.entities import Job, LanguageGlossary, TranslationRun


def test_page_order_is_sorted_and_chunks_on_same_page_are_joined():
    result = group_pages([(3, 'third'), (1, 'first-a'), (1, 'first-b'), (2, 'second')])
    assert [page['page_number'] for page in result] == [1, 2, 3]
    assert result[0]['original'] == 'first-a\nfirst-b'


def test_post_check_flags_missing_numbers_and_dates():
    source = 'Notice KRA-908 due 12/01/2026. Pay KSh 4,500.00 under section 12A.'
    translation = 'Notisi KRA-908 ya tarehe 12/01/2026. Lipa KSh 4,500.00 chini ya kifungu 12A.'
    assert number_date_warnings(source, translation) == []
    assert '4,500.00' in number_date_warnings(source, 'KRA-908 12/01/2026 section 12A')
    assert '12A' in number_date_warnings(source, 'KRA-908 12/01/2026 KSh 4,500.00')


class FakeDB:
    def __init__(self, cached=None):
        self.cached = cached
        self.added = []
        self.commits = 0

    def scalar(self, _query):
        return self.cached

    def add(self, row):
        self.added.append(row)

    def flush(self):
        for row in self.added:
            if isinstance(row, TranslationRun) and row.id is None:
                row.id = uuid4()

    def commit(self):
        self.commits += 1

    def refresh(self, _row):
        pass

    def rollback(self):
        pass


def test_cache_hit_returns_prior_run_without_charging_or_queuing(monkeypatch):
    user = SimpleNamespace(id=uuid4(), is_superuser=False)
    cached = TranslationRun(id=uuid4(), user_id=user.id, document_id=None, mode='translate', simplify=False,
        source_lang='auto', target_lang='sw', detail_level='short', page_from=None, page_to=None,
        status='done', progress=100, result_text='cached', result_json={'sections': []},
        number_warnings=[], model='test', created_at=__import__('datetime').datetime.now())
    db = FakeDB(cached)
    monkeypatch.setattr(endpoint, 'require_feature', lambda *args, **kwargs: None)
    monkeypatch.setattr(endpoint, 'enforce_limit', lambda *args, **kwargs: pytest.fail('cache hit must not consume quota'))
    result = asyncio.run(endpoint.create_language_run(
        LanguageRunCreate(mode='translate', target_lang='sw', detail_level='short', text='Hello'),
        user=user, db=db,
    ))
    assert result.id == cached.id
    assert result.result_text == 'cached'
    assert not db.added


def test_document_permission_is_checked_before_any_usage(monkeypatch):
    user = SimpleNamespace(id=uuid4(), is_superuser=False)
    document = SimpleNamespace(id=uuid4(), status='ready')
    db = FakeDB()
    db.get = lambda model, identity: document
    monkeypatch.setattr(endpoint, 'can', lambda *args: False)
    with pytest.raises(HTTPException) as error:
        asyncio.run(endpoint.create_language_run(
            LanguageRunCreate(mode='translate', target_lang='sw', document_id=document.id),
            user=user, db=db,
        ))
    assert error.value.status_code == 404
    assert not db.added


def test_monthly_page_limit_is_enforced(monkeypatch):
    user = SimpleNamespace(id=uuid4(), is_superuser=False)
    db = FakeDB()
    monkeypatch.setattr(endpoint, 'require_feature', lambda *args, **kwargs: None)
    monkeypatch.setattr(endpoint, 'enforce_limit', lambda *args, **kwargs: (_ for _ in ()).throw(HTTPException(402, 'quota')))
    with pytest.raises(HTTPException) as error:
        asyncio.run(endpoint.create_language_run(
            LanguageRunCreate(mode='translate', target_lang='sw', text='Hello'),
            user=user, db=db,
        ))
    assert error.value.status_code == 402
    assert not db.added


def test_long_document_uses_durable_worker_job_without_inline_model_call(monkeypatch):
    user = SimpleNamespace(id=uuid4(), is_superuser=False)
    db = FakeDB()
    monkeypatch.setattr(endpoint, 'require_feature', lambda *args, **kwargs: None)
    monkeypatch.setattr(endpoint, 'enforce_limit', lambda *args, **kwargs: None)
    monkeypatch.setattr(endpoint, 'record_usage', lambda *args, **kwargs: None)
    text = '\f'.join(f'Page {i} contains a date 01/0{i}/2026.' for i in range(1, 6))
    result = asyncio.run(endpoint.create_language_run(
        LanguageRunCreate(mode='translate', target_lang='sw', text=text),
        user=user, db=db,
    ))
    assert result.status == 'queued'
    assert result.progress == 0
    assert any(isinstance(row, Job) and row.type == 'translate_document' for row in db.added)


def test_seeded_glossary_placeholders_can_be_filled_but_new_terms_must_be_complete():
    placeholder = LanguageGlossary(id=uuid4(), en='', sw='', domain='tax')
    db = FakeDB()
    db.get = lambda model, identity: placeholder
    endpoint.update_glossary_term(
        placeholder.id,
        GlossaryInput(en='tax assessment', sw='tathmini ya kodi', domain='tax'),
        _admin=SimpleNamespace(), db=db,
    )
    assert placeholder.en == 'tax assessment'
    assert placeholder.sw == 'tathmini ya kodi'

    with pytest.raises(HTTPException) as error:
        endpoint.create_glossary_term(
            GlossaryInput(en='', sw='', domain='legal'),
            _admin=SimpleNamespace(), db=FakeDB(),
        )
    assert error.value.status_code == 422

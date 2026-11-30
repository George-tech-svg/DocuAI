"""Personal document translation and summary runs."""
from __future__ import annotations

import hashlib
import io
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import admin_user, current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models.entities import Document, DocumentChunk, Job, KnowledgeBase, LanguageGlossary, TranslationRun, User
from app.schemas.language_tools import GlossaryInput, LanguageRunCreate, LanguageRunResponse
from app.services.entitlements import enforce_limit, record_usage, require_feature
from app.services.language_tools import DISCLAIMER, group_pages, make_content_hash, process_translation_run
from app.services.permissions import can

router = APIRouter(prefix='/language', tags=['Language tools'])


def _serialize(run: TranslationRun):
    return LanguageRunResponse(
        id=run.id, document_id=run.document_id, mode=run.mode, source_lang=run.source_lang,
        target_lang=run.target_lang, detail_level=run.detail_level, page_from=run.page_from,
        page_to=run.page_to, status=run.status, progress=run.progress,
        result_text=run.result_text, result_json=run.result_json,
        number_warnings=run.number_warnings or [], model=run.model, created_at=run.created_at,
    )


def _run_for_user(db: Session, run_id: UUID, user: User):
    run = db.scalar(select(TranslationRun).where(TranslationRun.id == run_id, TranslationRun.user_id == user.id))
    if run is None:
        raise HTTPException(404, 'Language task not found.')
    if run.document_id:
        document = db.get(Document, run.document_id)
        if not document or not can(user, 'read', document, db):
            raise HTTPException(404, 'Language task not found.')
    return run


@router.post('/runs', response_model=LanguageRunResponse, status_code=202)
async def create_language_run(data: LanguageRunCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if bool(data.document_id) == bool(data.text):
        raise HTTPException(422, 'Choose one ready document or paste text.')
    if data.page_from and data.page_to and data.page_to < data.page_from:
        raise HTTPException(422, 'The last page must be after the first page.')
    document = db.get(Document, data.document_id) if data.document_id else None
    kb = None
    source_text = data.text or ''
    page_data = []
    if data.document_id:
        if not document or not can(user, 'read', document, db):
            raise HTTPException(404, 'Document not found.')
        if document.status != 'ready':
            raise HTTPException(409, 'Wait until this document is ready before using language tools.')
        kb = db.get(KnowledgeBase, document.knowledge_base_id)
        rows = db.execute(select(DocumentChunk.page_number, DocumentChunk.content)
            .where(DocumentChunk.document_id == document.id).order_by(DocumentChunk.chunk_index)).all()
        page_data = group_pages([(row[0], row[1]) for row in rows], data.page_from, data.page_to)
        source_text = '\n'.join(page['original'] for page in page_data)
        if not source_text:
            raise HTTPException(422, 'No readable text was found in the selected pages.')
        pages = len(page_data)
    else:
        page_data = group_pages([(i + 1, page) for i, page in enumerate(source_text.split('\f'))], data.page_from, data.page_to)
        source_text = '\n'.join(page['original'] for page in page_data)
        pages = len(page_data)
        if not source_text.strip():
            raise HTTPException(422, 'Paste readable text before starting a language task.')
    require_feature(db, user, 'language_tools', kb)
    content_hash = make_content_hash(source_text)
    cache_facts = '|'.join([str(user.id), content_hash, data.source_lang, data.target_lang,
        str(document.id) if document else 'pasted-text', data.mode, str(data.simplify), data.detail_level,
        str(data.page_from), str(data.page_to)])
    cache_key = hashlib.sha256(cache_facts.encode()).hexdigest()
    cached = db.scalar(select(TranslationRun).where(TranslationRun.cache_key == cache_key))
    if cached:
        if data.notify_whatsapp and not cached.notify_whatsapp:
            cached.notify_whatsapp = True
            db.commit()
        return _serialize(cached)
    enforce_limit(db, user, 'language_pages', knowledge_base=kb, amount=max(1, pages))
    run = TranslationRun(user_id=user.id, organization_id=kb.organization_id if kb else None,
        document_id=document.id if document else None, mode=data.mode, simplify=data.simplify,
        notify_whatsapp=data.notify_whatsapp,
        source_lang=data.source_lang, target_lang=data.target_lang, detail_level=data.detail_level,
        page_from=data.page_from, page_to=data.page_to, status='queued', progress=0,
        content_hash=content_hash, cache_key=cache_key, source_text=None if document else source_text,
        created_at=datetime.now(timezone.utc))
    db.add(run)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        cached = db.scalar(select(TranslationRun).where(TranslationRun.cache_key == cache_key))
        if cached:
            return _serialize(cached)
        raise
    record_usage(db, user, 'language_pages', max(1, pages), knowledge_base=kb,
        details={'translation_run_id': str(run.id), 'page_count': pages})
    long_task = pages > 4 or len(source_text) > 12000
    if long_task:
        db.add(Job(type='translate_document', payload={'translation_run_id': str(run.id)}, max_attempts=3))
        db.commit()
        db.refresh(run)
        return _serialize(run)
    db.commit()
    await process_translation_run(db, run)
    db.refresh(run)
    return _serialize(run)


@router.get('/runs', response_model=list[LanguageRunResponse])
def language_run_history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(TranslationRun).where(TranslationRun.user_id == user.id)
        .order_by(TranslationRun.created_at.desc()).limit(100)).all()
    visible = []
    for row in rows:
        document = db.get(Document, row.document_id) if row.document_id else None
        if not row.document_id or (document is not None and can(user, 'read', document, db)):
            visible.append(row)
    return [_serialize(row) for row in visible]


@router.get('/runs/{run_id}', response_model=LanguageRunResponse)
def get_language_run(run_id: UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _serialize(_run_for_user(db, run_id, user))


@router.delete('/runs/{run_id}', status_code=204)
def delete_language_run(run_id: UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = _run_for_user(db, run_id, user)
    db.delete(run)
    db.commit()


@router.get('/runs/{run_id}/export.{kind}')
def export_language_run(run_id: UUID, kind: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = _run_for_user(db, run_id, user)
    if run.status != 'done' or not run.result_text:
        raise HTTPException(409, 'This language task is not ready to download.')
    filename = f'documind-language-{run.id}'
    if kind == 'txt':
        return Response(run.result_text, media_type='text/plain; charset=utf-8', headers={'Content-Disposition': f'attachment; filename="{filename}.txt"'})
    if kind == 'docx':
        from docx import Document as WordDocument
        doc = WordDocument()
        for paragraph in run.result_text.splitlines():
            doc.add_paragraph(paragraph)
        output = io.BytesIO()
        doc.save(output)
        return Response(output.getvalue(), media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document', headers={'Content-Disposition': f'attachment; filename="{filename}.docx"'})
    if kind == 'pdf':
        from app.services.privacy_jobs import _pdf_bytes
        return Response(_pdf_bytes('Translate and summarise', run.result_text.splitlines()), media_type='application/pdf', headers={'Content-Disposition': f'attachment; filename="{filename}.pdf"'})
    raise HTTPException(404, 'Export format not found.')


@router.get('/glossary')
def list_glossary(_admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    return db.scalars(select(LanguageGlossary).order_by(LanguageGlossary.domain, LanguageGlossary.en)).all()


@router.post('/glossary', status_code=201)
def create_glossary_term(data: GlossaryInput, _admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    if not data.en.strip() or not data.sw.strip():
        raise HTTPException(422, 'Both English and Kiswahili terms are required.')
    row = LanguageGlossary(**data.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put('/glossary/{term_id}')
def update_glossary_term(term_id: UUID, data: GlossaryInput, _admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    row = db.get(LanguageGlossary, term_id)
    if not row:
        raise HTTPException(404, 'Glossary term not found.')
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return row


@router.delete('/glossary/{term_id}', status_code=204)
def delete_glossary_term(term_id: UUID, _admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    row = db.get(LanguageGlossary, term_id)
    if row:
        db.delete(row)
        db.commit()


@router.post('/runs/{run_id}/send-whatsapp')
def send_language_run_to_whatsapp(run_id: UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.models.entities import WhatsAppLink
    from app.services.whatsapp_policy import linked_and_opted_in
    from app.services.whatsapp_jobs import _send
    run = _run_for_user(db, run_id, user)
    if run.status != 'done':
        raise HTTPException(409, 'Wait until the language task is complete.')
    link = db.get(WhatsAppLink, user.id)
    if not link or not link.active or not linked_and_opted_in(link):
        raise HTTPException(409, 'Link and opt in to WhatsApp in Account settings first.')
    kb = db.get(KnowledgeBase, db.get(Document, run.document_id).knowledge_base_id) if run.document_id else None
    from app.services.entitlements import enforce_limit
    enforce_limit(db, user, 'whatsapp_messages', knowledge_base=kb)
    summary = (run.result_json or {}).get('summary') or run.result_text or ''
    short = summary[:480].rsplit(' ', 1)[0]
    url = f"{get_settings().FRONTEND_ORIGIN.rstrip('/')}/language?run={run.id}"
    message = f"Your language result is ready:\n{short}\n\nFull result: {url}"
    _send(db, link.phone_e164, message, f'language-run-{run.id}-{user.id}', user.id)
    db.commit()
    return {'sent': True}

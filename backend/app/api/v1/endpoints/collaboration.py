"""Consent-based document sharing and synchronized reading rooms."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from typing import Literal
from urllib.parse import quote
from uuid import UUID
import hashlib

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import current_user
from app.db.session import get_db
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.entities import (
    DocumentReadingMessage,
    DocumentReadingSession,
    DocumentShare,
    KnowledgeBase,
    LibraryDocument,
    User,
)
from app.services.library_ingestion import LIBRARY_MAX_BYTES, download_official_file
from app.services.permissions import can
from app.services.storage import download_file

router = APIRouter(tags=['Document collaboration'])


class ShareRequest(BaseModel):
    email: EmailStr
    can_control_reading: bool = False


class ShareDecision(BaseModel):
    accept: bool
    knowledge_base_id: UUID | None = None


class ShareControl(BaseModel):
    can_control_reading: bool


class PageUpdate(BaseModel):
    page_number: int = Field(ge=1, le=100_000)


class SharedAnswerSource(BaseModel):
    document_id: UUID | None = None
    filename: str = Field(max_length=400)
    page_number: int | None = Field(default=None, ge=1)
    excerpt: str = Field(default='', max_length=1200)
    source_type: Literal['document', 'library'] = 'document'
    section_title: str | None = Field(default=None, max_length=300)


class SharedReadingAnswer(BaseModel):
    question: str = Field(min_length=2, max_length=3000)
    answer: str = Field(min_length=1, max_length=20_000)
    sources: list[SharedAnswerSource] = Field(default_factory=list, max_length=20)


def _document_for_reader(db: Session, user: User, document_id: UUID) -> Document:
    document = db.get(Document, document_id)
    if not document or not can(user, 'read', document, db):
        raise HTTPException(404, 'Document not found.')
    return document


def _can_control_reading(db: Session, user: User, document: Document) -> bool:
    if can(user, 'manage_folders', document, db):
        return True
    return db.scalar(
        select(DocumentShare.id).where(
            DocumentShare.document_id == document.id,
            DocumentShare.recipient_user_id == user.id,
            DocumentShare.status == 'accepted',
            DocumentShare.can_control_reading.is_(True),
        )
    ) is not None


def _document_owner_id(db: Session, document: Document) -> UUID:
    folder = db.get(KnowledgeBase, document.knowledge_base_id)
    owner_id = document.uploaded_by_user_id or (folder.user_id if folder else None)
    if not owner_id:
        raise HTTPException(409, 'This document does not have an account that can approve sharing.')
    return owner_id


def _share_view(share: DocumentShare):
    document = share.document
    return {
        'id': share.id,
        'document_id': document.id,
        'knowledge_base_id': document.knowledge_base_id,
        'filename': document.original_filename,
        'file_size_bytes': document.file_size_bytes,
        'content_type': document.content_type,
        'page_count': document.page_count,
        'status': document.status,
        'progress_stage': document.progress_stage,
        'ocr_used': document.ocr_used,
        'ocr_confidence': document.ocr_confidence,
        'low_ocr_confidence': document.ocr_used and (document.ocr_confidence is None or document.ocr_confidence < 60),
        'chunk_count': document.chunk_count,
        'processing_error': document.processing_error,
        'is_archived': document.is_archived,
        'is_pinned': document.is_pinned,
        'shared': True,
        'owner_name': share.owner.full_name if share.owner else None,
        'owner_email': share.owner.email if share.owner else None,
        'recipient_name': share.recipient.full_name if share.recipient else None,
        'recipient_email': share.recipient.email if share.recipient else None,
        'share_status': share.status,
        'can_control_reading': share.can_control_reading,
        'recipient_knowledge_base_id': share.recipient_knowledge_base_id,
        'created_at': share.created_at,
    }


def _file_response(filename: str, content_type: str, data: bytes) -> Response:
    suffix = filename.lower().rsplit('.', 1)[-1] if '.' in filename else ''
    if suffix == 'pdf':
        media_type = 'application/pdf'
    elif suffix in {'png', 'jpg', 'jpeg', 'webp', 'gif'}:
        media_type = content_type if content_type.startswith('image/') else 'application/octet-stream'
    elif suffix in {'txt', 'md', 'csv', 'json'}:
        media_type = 'text/plain; charset=utf-8'
    else:
        media_type = 'application/octet-stream'
    safe_name = quote(filename.replace('\r', '').replace('\n', ''), safe='')
    return Response(
        content=data,
        media_type=media_type,
        headers={
            'Content-Disposition': f"inline; filename*=UTF-8''{safe_name}",
            'Cache-Control': 'private, no-store',
            'X-Content-Type-Options': 'nosniff',
            'Content-Security-Policy': "default-src 'none'; frame-ancestors 'self'; sandbox",
        },
    )


def _browser_image(filename: str, data: bytes) -> tuple[str, bytes]:
    if filename.lower().rsplit('.', 1)[-1] not in {'heic', 'heif'}:
        return filename, data

    import pillow_heif
    from PIL import Image, ImageOps

    pillow_heif.register_heif_opener()
    with Image.open(BytesIO(data)) as source:
        image = ImageOps.exif_transpose(source).convert('RGB')
        output = BytesIO()
        image.save(output, format='JPEG', quality=92)
    return f'{filename.rsplit(".", 1)[0]}.jpg', output.getvalue()


@router.get('/documents/shared')
def shared_documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    shares = db.scalars(
        select(DocumentShare)
        .where(
            DocumentShare.recipient_user_id == user.id,
            DocumentShare.status == 'accepted',
        )
        .order_by(DocumentShare.updated_at.desc())
        .limit(200)
    ).all()
    return [_share_view(share) for share in shares]


@router.get('/document-shares/incoming')
def incoming_shares(user: User = Depends(current_user), db: Session = Depends(get_db)):
    shares = db.scalars(
        select(DocumentShare)
        .where(
            DocumentShare.recipient_user_id == user.id,
            DocumentShare.status == 'pending',
        )
        .order_by(DocumentShare.created_at.desc())
        .limit(100)
    ).all()
    return [_share_view(share) for share in shares]


@router.get('/document-shares/requests')
def incoming_share_requests(user: User = Depends(current_user), db: Session = Depends(get_db)):
    shares = db.scalars(
        select(DocumentShare)
        .where(
            DocumentShare.owner_user_id == user.id,
            DocumentShare.status == 'requested',
        )
        .order_by(DocumentShare.created_at.desc())
        .limit(100)
    ).all()
    return [_share_view(share) for share in shares]


@router.get('/document-shares/outgoing')
def outgoing_shares(user: User = Depends(current_user), db: Session = Depends(get_db)):
    shares = db.scalars(
        select(DocumentShare)
        .where(DocumentShare.owner_user_id == user.id)
        .order_by(DocumentShare.updated_at.desc())
        .limit(200)
    ).all()
    return [_share_view(share) for share in shares]


@router.post('/documents/{document_id}/shares', status_code=201)
def share_document(
    document_id: UUID,
    data: ShareRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    document = db.get(Document, document_id)
    if not document or not can(user, 'manage_folders', document, db):
        raise HTTPException(404, 'Document not found or you cannot share it.')
    recipient = db.scalar(select(User).where(func.lower(User.email) == str(data.email).lower()))
    if not recipient or not recipient.is_active:
        raise HTTPException(404, 'No active DocuMind account was found for that email.')
    if recipient.id == user.id:
        raise HTTPException(422, 'You already have access to this document.')
    if can(recipient, 'read', document, db):
        raise HTTPException(409, 'That account already has access to this document.')

    share = db.scalar(select(DocumentShare).where(
        DocumentShare.document_id == document.id,
        DocumentShare.recipient_user_id == recipient.id,
    ))
    if share and share.status in {'pending', 'accepted', 'requested'}:
        raise HTTPException(409, 'A share or access request already exists for that account.')
    if share:
        share.owner_user_id = user.id
        share.status = 'pending'
        share.can_control_reading = data.can_control_reading
        share.updated_at = datetime.now(timezone.utc)
    else:
        share = DocumentShare(
            document_id=document.id,
            owner_user_id=user.id,
            recipient_user_id=recipient.id,
            status='pending',
            can_control_reading=data.can_control_reading,
        )
        db.add(share)
    db.commit()
    db.refresh(share)
    return _share_view(share)


@router.patch('/document-shares/{share_id}/control')
def update_share_reading_control(
    share_id: UUID,
    data: ShareControl,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    share = db.get(DocumentShare, share_id)
    if not share or share.owner_user_id != user.id or share.status not in {'pending', 'accepted'}:
        raise HTTPException(404, 'Active document share not found.')
    share.can_control_reading = data.can_control_reading
    share.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(share)
    return _share_view(share)


@router.post('/documents/{document_id}/share-requests', status_code=201)
def request_document_share(
    document_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    document = db.get(Document, document_id)
    if not document:
        raise HTTPException(404, 'Document not found.')
    if can(user, 'read', document, db):
        raise HTTPException(409, 'You already have access to this document.')
    owner_id = _document_owner_id(db, document)
    if owner_id == user.id:
        raise HTTPException(409, 'You own this document.')
    existing = db.scalar(select(DocumentShare).where(
        DocumentShare.document_id == document.id,
        DocumentShare.recipient_user_id == user.id,
    ))
    if existing and existing.status in {'pending', 'accepted', 'requested'}:
        raise HTTPException(409, 'A share or access request already exists.')
    if existing:
        existing.owner_user_id = owner_id
        existing.status = 'requested'
        existing.updated_at = datetime.now(timezone.utc)
    else:
        existing = DocumentShare(
            document_id=document.id,
            owner_user_id=owner_id,
            recipient_user_id=user.id,
            status='requested',
        )
        db.add(existing)
    db.commit()
    db.refresh(existing)
    return {'id': existing.id, 'status': existing.status, 'message': 'Access request sent to the document owner.'}


@router.post('/document-shares/{share_id}/respond')
def respond_to_share(
    share_id: UUID,
    data: ShareDecision,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    share = db.get(DocumentShare, share_id)
    if not share or share.recipient_user_id != user.id or share.status != 'pending':
        raise HTTPException(404, 'Pending document share not found.')
    if data.accept and data.knowledge_base_id:
        folder = db.get(KnowledgeBase, data.knowledge_base_id)
        if not folder or folder.user_id != user.id or folder.organization_id is not None:
            raise HTTPException(404, 'Choose one of your personal folders.')
        share.recipient_knowledge_base_id = folder.id
    share.status = 'accepted' if data.accept else 'declined'
    share.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(share)
    return _share_view(share)


@router.post('/document-shares/{share_id}/decide-request')
def decide_share_request(
    share_id: UUID,
    data: ShareDecision,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    share = db.get(DocumentShare, share_id)
    if not share or share.owner_user_id != user.id or share.status != 'requested':
        raise HTTPException(404, 'Pending access request not found.')
    share.status = 'pending' if data.accept else 'declined'
    share.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(share)
    return _share_view(share)


@router.post('/document-shares/{share_id}/revoke')
def revoke_share(
    share_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    share = db.get(DocumentShare, share_id)
    if not share or share.owner_user_id != user.id or share.status not in {'pending', 'accepted'}:
        raise HTTPException(404, 'Active document share not found.')
    share.status = 'revoked'
    share.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {'id': share.id, 'status': share.status}


@router.get('/documents/{document_id}/file')
def read_document_file(
    document_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    document = _document_for_reader(db, user, document_id)
    if not document.storage_url:
        raise HTTPException(409, 'The original file is not available in storage.')
    max_bytes = min(50_000_000, max(document.file_size_bytes, 1))
    try:
        content = download_file(document.storage_url, max_bytes=max_bytes)
    except Exception as exc:
        raise HTTPException(502, 'The original document could not be loaded. Please try again.') from exc
    filename, content = _browser_image(document.original_filename, content)
    return _file_response(filename, document.content_type, content)


@router.get('/documents/{document_id}/reader-text')
def read_document_text(
    document_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    document = _document_for_reader(db, user, document_id)
    if document.status != 'ready':
        raise HTTPException(409, 'This file is still being prepared for reading.')
    rows = db.execute(
        select(DocumentChunk.page_number, DocumentChunk.content)
        .where(DocumentChunk.document_id == document.id)
        .order_by(DocumentChunk.chunk_index)
    ).all()
    pages: dict[int, list[str]] = {}
    for page_number, content in rows:
        pages.setdefault(page_number or 1, []).append(content)
    return {
        'pages': [
            {'page_number': page_number, 'content': '\n'.join(chunks)}
            for page_number, chunks in sorted(pages.items())
        ],
    }


@router.get('/library/documents/{document_id}/file')
def read_library_file(
    document_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    from app.services.entitlements import require_feature
    from app.models.entities import LibraryCollection

    document = db.get(LibraryDocument, document_id)
    if not document or document.status != 'ready' or not document.is_current:
        raise HTTPException(404, 'Current library document not found.')
    collection = db.get(LibraryCollection, document.collection_id)
    if not collection:
        raise HTTPException(404, 'Library collection not found.')
    require_feature(db, user, 'library')
    filename = document.original_filename or f'{document.short_name}.pdf'
    try:
        if document.storage_url:
            content = download_file(document.storage_url, max_bytes=LIBRARY_MAX_BYTES)
        else:
            current_filename, content = download_official_file(document.source_url)
            if document.content_hash and hashlib.sha256(content).hexdigest() != document.content_hash:
                raise HTTPException(409, 'The publisher has changed this file since it was indexed. Ask an administrator to refresh the library version.')
            filename = current_filename
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, 'The official document could not be loaded. Please try again.') from exc
    return _file_response(filename, 'application/pdf' if filename.lower().endswith('.pdf') else 'application/octet-stream', content)


def _reading_session_view(session: DocumentReadingSession, can_control: bool):
    return {
        'id': session.id,
        'document_id': session.document_id,
        'page_number': session.page_number,
        'updated_at': session.updated_at,
        'expires_at': session.expires_at,
        'can_control': can_control,
    }


def _shared_answer_view(message: DocumentReadingMessage):
    return {
        'id': message.id,
        'question': message.question,
        'answer': message.answer,
        'sources': message.sources,
        'shared_by': message.sender.full_name if message.sender else 'A reader',
        'shared_at': message.created_at,
    }


@router.post('/documents/{document_id}/reading-session')
def start_reading_session(
    document_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    document = _document_for_reader(db, user, document_id)
    now = datetime.now(timezone.utc)
    session = db.scalar(
        select(DocumentReadingSession)
        .where(DocumentReadingSession.document_id == document.id)
        .order_by(DocumentReadingSession.updated_at.desc())
        .limit(1)
        .with_for_update()
    )
    if session is None:
        session = DocumentReadingSession(
            document_id=document.id,
            created_by_user_id=user.id,
            page_number=1,
            expires_at=now + timedelta(hours=24),
        )
        db.add(session)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            session = db.scalar(
                select(DocumentReadingSession).where(
                    DocumentReadingSession.document_id == document.id,
                )
            )
            if session is None:
                raise
            session.updated_at = now
            session.expires_at = now + timedelta(hours=24)
            db.commit()
    else:
        if session.expires_at <= now:
            session.page_number = 1
            db.execute(delete(DocumentReadingMessage).where(
                DocumentReadingMessage.session_id == session.id,
            ))
        session.updated_at = now
        session.expires_at = now + timedelta(hours=24)
        db.commit()
    db.refresh(session)
    return _reading_session_view(session, _can_control_reading(db, user, document))


@router.get('/reading-sessions/{session_id}')
def get_reading_session(
    session_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    session = db.get(DocumentReadingSession, session_id)
    if not session or session.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(404, 'This reading session has ended.')
    document = _document_for_reader(db, user, session.document_id)
    return _reading_session_view(session, _can_control_reading(db, user, document))


@router.get('/reading-sessions/{session_id}/shared-answers')
def get_shared_reading_answers(
    session_id: UUID,
    after_id: UUID | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    session = db.get(DocumentReadingSession, session_id)
    if not session or session.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(404, 'This reading session has ended.')
    _document_for_reader(db, user, session.document_id)
    query = select(DocumentReadingMessage).where(
        DocumentReadingMessage.session_id == session.id,
    )
    if after_id:
        cursor = db.get(DocumentReadingMessage, after_id)
        if not cursor or cursor.session_id != session.id:
            raise HTTPException(422, 'The shared-answer cursor is invalid for this session.')
        query = query.where(or_(
            DocumentReadingMessage.created_at > cursor.created_at,
            and_(
                DocumentReadingMessage.created_at == cursor.created_at,
                DocumentReadingMessage.id > cursor.id,
            ),
        )).order_by(
            DocumentReadingMessage.created_at.asc(),
            DocumentReadingMessage.id.asc(),
        ).limit(100)
        messages = db.scalars(query).all()
    else:
        messages = db.scalars(
            query.order_by(
                DocumentReadingMessage.created_at.desc(),
                DocumentReadingMessage.id.desc(),
            ).limit(20)
        ).all()
        messages.reverse()
    return [_shared_answer_view(message) for message in messages]


@router.post('/reading-sessions/{session_id}/shared-answer')
def share_reading_answer(
    session_id: UUID,
    data: SharedReadingAnswer,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    session = db.get(DocumentReadingSession, session_id)
    if not session or session.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(404, 'This reading session has ended.')
    document = _document_for_reader(db, user, session.document_id)
    if any(
        source.source_type == 'document' and source.document_id != document.id
        for source in data.sources
    ):
        raise HTTPException(422, 'Only sources from this shared document can be included.')

    now = datetime.now(timezone.utc)
    message = DocumentReadingMessage(
        session_id=session.id,
        sender_user_id=user.id,
        question=data.question,
        answer=data.answer,
        sources=[source.model_dump(mode='json', exclude_none=True) for source in data.sources],
    )
    db.add(message)
    session.updated_at = now
    session.expires_at = now + timedelta(hours=24)
    db.commit()
    db.refresh(message)
    return _shared_answer_view(message)


@router.patch('/reading-sessions/{session_id}')
def update_reading_session(
    session_id: UUID,
    data: PageUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    session = db.get(DocumentReadingSession, session_id)
    if not session or session.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(404, 'This reading session has ended.')
    document = _document_for_reader(db, user, session.document_id)
    if not _can_control_reading(db, user, document):
        raise HTTPException(403, 'The document owner has not granted you control of shared reading.')
    if document.page_count and data.page_number > document.page_count:
        raise HTTPException(422, f'This document has {document.page_count} pages.')
    session.page_number = data.page_number
    session.updated_at = datetime.now(timezone.utc)
    session.expires_at = session.updated_at + timedelta(hours=24)
    db.commit()
    db.refresh(session)
    return _reading_session_view(session, True)

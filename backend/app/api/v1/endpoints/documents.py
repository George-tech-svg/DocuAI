"""HTTP endpoints for document uploads, status, listing, and deletion."""

from uuid import UUID, uuid4
from datetime import datetime, timedelta, timezone
import logging
import cloudinary
import cloudinary.api
import cloudinary.utils
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.api.dependencies import current_user, subscribed_user
from app.models.user import User
from app.models.document import Document
from app.models.conversation import Conversation
from app.schemas.document import DocumentResponse, DocumentListResponse, DocumentUploadResponse, DocumentStatusResponse
from app.services.document_service import owned_kb, owned_document
from app.services.file_validation import validate_upload_quick, validate_upload_metadata
from app.services.storage import store_file
from app.services.job_queue import enqueue_cloudinary_cleanup, enqueue_index_document
from app.core.config import max_upload_mb
from app.core.config import get_settings
from app.models.entities import AuditEvent, DocumentShare, KnowledgeBase, MatterAccessLog, Job
from app.services.entitlements import enforce_limit, record_usage
from app.services.security_controls import enforce_rate_limit, request_ip_key
router = APIRouter(prefix='/knowledge-bases/{kb_id}/documents', tags=['Documents'])
logger = logging.getLogger('documind.documents')

class DocumentUpdate(BaseModel):
    original_filename: str | None = Field(default=None, min_length=1, max_length=255)
    is_archived: bool | None = None
    is_pinned: bool | None = None

class UploadSessionFile(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)

class UploadSessionRequest(BaseModel):
    files: list[UploadSessionFile] = Field(min_length=1, max_length=10)


@router.post('/upload-sessions')
def create_upload_sessions(kb_id: UUID, data: UploadSessionRequest, request: Request,
                           user: User=Depends(subscribed_user), db: Session=Depends(get_db)):
    """Reserve up to ten files and sign direct browser-to-Cloudinary uploads."""
    settings = get_settings()
    if not (settings.CLOUDINARY_CLOUD_NAME and settings.CLOUDINARY_API_KEY and settings.CLOUDINARY_API_SECRET):
        raise HTTPException(503, 'Document storage is not configured.')
    owned_kb(db, user.id, kb_id, 'upload')
    kb = db.get(KnowledgeBase, kb_id)
    for _ in data.files:
        enforce_rate_limit(db, 'upload-user-hour', str(user.id), settings.UPLOAD_USER_RATE_PER_HOUR, 3600)
        enforce_rate_limit(db, 'upload-ip-hour', request_ip_key(request), settings.UPLOAD_IP_RATE_PER_HOUR, 3600)
    normalized = [
        (item, *validate_upload_metadata(item.filename, item.size_bytes, max_upload_mb()))
        for item in data.files
    ]
    enforce_limit(db, user, 'documents', knowledge_base=kb, amount=len(normalized))
    enforce_limit(db, user, 'storage_mb', knowledge_base=kb,
                  amount=sum(item.size_bytes for item, *_ in normalized))

    cloudinary.config(cloud_name=settings.CLOUDINARY_CLOUD_NAME,
                      api_key=settings.CLOUDINARY_API_KEY,
                      api_secret=settings.CLOUDINARY_API_SECRET, secure=True)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=2)
    uploads = []
    for item, filename, mime, suffix in normalized:
        public_id = f'documind/{uuid4().hex}{suffix}'
        timestamp = int(datetime.now(timezone.utc).timestamp())
        signed_params = {
            'timestamp': timestamp,
            'public_id': public_id,
        }
        signature = cloudinary.utils.api_sign_request(signed_params, settings.CLOUDINARY_API_SECRET)
        document = Document(
            knowledge_base_id=kb_id,
            uploaded_by_user_id=user.id,
            original_filename=filename,
            content_type=mime,
            file_size_bytes=item.size_bytes,
            cloudinary_public_id=public_id,
            cloudinary_resource_type='raw',
            storage_url=None,
            status='pending',
            progress_stage='uploading',
            chunk_count=0,
        )
        db.add(document)
        db.flush()
        db.add(Job(
            type='expire_upload_session',
            payload={'document_id': str(document.id)},
            run_after=expires_at,
            max_attempts=1,
        ))
        uploads.append({
            'document_id': str(document.id),
            'filename': filename,
            'public_id': public_id,
            'timestamp': timestamp,
            'signature': signature,
            'api_key': settings.CLOUDINARY_API_KEY,
            'cloud_name': settings.CLOUDINARY_CLOUD_NAME,
        })
    db.commit()
    return {'uploads': uploads, 'max_upload_mb': max_upload_mb(), 'max_files': 10}


@router.post('/upload-sessions/{doc_id}/complete', response_model=DocumentUploadResponse, status_code=202)
async def complete_upload_session(kb_id: UUID, doc_id: UUID, user: User=Depends(subscribed_user),
                                  db: Session=Depends(get_db)):
    """Verify the Cloudinary asset and enqueue document indexing."""
    document = owned_document(db, user.id, kb_id, doc_id, 'upload')
    if document.storage_url and document.progress_stage != 'uploading':
        return DocumentUploadResponse(document=DocumentResponse.model_validate(document),
                                      message='Upload accepted. Your file is being processed.')
    if not document.cloudinary_public_id or document.progress_stage != 'uploading':
        raise HTTPException(409, 'This upload session is no longer active.')
    settings = get_settings()
    cloudinary.config(cloud_name=settings.CLOUDINARY_CLOUD_NAME,
                      api_key=settings.CLOUDINARY_API_KEY,
                      api_secret=settings.CLOUDINARY_API_SECRET, secure=True)
    try:
        asset = await run_in_threadpool(
            cloudinary.api.resource, document.cloudinary_public_id,
            resource_type='raw', type='upload',
        )
    except Exception as exc:
        logger.info('Cloudinary has not completed upload for document %s.', doc_id)
        raise HTTPException(409, 'The file is still uploading. Please retry in a moment.') from exc
    if (asset.get('public_id') != document.cloudinary_public_id
            or int(asset.get('bytes') or 0) != document.file_size_bytes
            or not str(asset.get('secure_url') or '').startswith('https://res.cloudinary.com/')):
        raise HTTPException(400, 'The uploaded file could not be verified. Please try again.')

    kb = db.get(KnowledgeBase, kb_id)
    document.storage_url = asset['secure_url']
    document.progress_stage = 'queued'
    from app.services.job_queue import enqueue_index_document
    enqueue_index_document(db, document.id)
    if kb and kb.organization_id:
        db.add(AuditEvent(organization_id=kb.organization_id, actor_user_id=user.id,
            action='document_uploaded', resource_type='document', resource_id=str(document.id),
            details={'filename': document.original_filename}))
    if kb and kb.kind == 'matter':
        db.add(MatterAccessLog(knowledge_base_id=kb.id, actor_user_id=user.id,
            action='upload', resource_type='document', resource_id=str(document.id)))
    record_usage(db, user, 'documents', 1, knowledge_base=kb,
                 details={'bytes': document.file_size_bytes})
    db.commit()
    db.refresh(document)
    return DocumentUploadResponse(document=DocumentResponse.model_validate(document),
                                  message='Upload accepted. Your file is being processed.')


@router.post('/upload-sessions/{doc_id}/cancel', status_code=204)
def cancel_upload_session(kb_id: UUID, doc_id: UUID, user: User=Depends(current_user),
                          db: Session=Depends(get_db)):
    document = owned_document(db, user.id, kb_id, doc_id, 'upload')
    if document.status != 'pending' or document.progress_stage != 'uploading':
        raise HTTPException(409, 'This upload has already entered processing and cannot be cancelled here.')
    if document.cloudinary_public_id:
        enqueue_cloudinary_cleanup(db, document.cloudinary_public_id, 'raw')
    db.delete(document)
    db.commit()
@router.post('', response_model=DocumentUploadResponse, status_code=202)
async def upload(kb_id: UUID, request: Request, file: UploadFile=File(...), user: User=Depends(subscribed_user), db: Session=Depends(get_db)):
    max_bytes = max_upload_mb() * 1_000_000
    settings = get_settings()
    content_length = request.headers.get('content-length')
    if content_length:
        try:
            if int(content_length) > max_bytes + 128_000:
                raise HTTPException(413, f'File is too large. Maximum size is {max_upload_mb()}MB.')
        except ValueError as exc:
            raise HTTPException(400, 'Invalid content length.') from exc
    enforce_rate_limit(db, 'upload-user-hour', str(user.id), settings.UPLOAD_USER_RATE_PER_HOUR, 3600)
    enforce_rate_limit(db, 'upload-ip-hour', request_ip_key(request), settings.UPLOAD_IP_RATE_PER_HOUR, 3600)
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f'File is too large. Maximum size is {max_upload_mb()}MB.')
    owned_kb(db, user.id, kb_id, 'upload')
    kb = db.get(KnowledgeBase, kb_id)
    enforce_limit(db, user, 'documents', knowledge_base=kb)
    enforce_limit(db, user, 'storage_mb', knowledge_base=kb, amount=len(data))
    name, mime = validate_upload_quick(file.filename or '', data, max_upload_mb())
    try:
        stored = await run_in_threadpool(store_file, name, data)
    except Exception as exc:
        raise HTTPException(502, 'The original file could not be saved. Please check your connection and try again.') from exc
    doc = Document(
        knowledge_base_id=kb_id,
        uploaded_by_user_id=user.id,
        original_filename=name,
        content_type=mime,
        file_size_bytes=len(data),
        cloudinary_public_id=stored['public_id'],
        cloudinary_resource_type=stored['resource_type'],
        storage_url=stored['url'],
        status='pending',
        progress_stage='uploading',
        chunk_count=0,
    )
    try:
        db.add(doc)
        db.flush()
        enqueue_index_document(db, doc.id)
        if kb and kb.organization_id:
            db.add(AuditEvent(organization_id=kb.organization_id, actor_user_id=user.id, action='document_uploaded', resource_type='document', resource_id=str(doc.id), details={'filename': name}))
        if kb and kb.kind == 'matter': db.add(MatterAccessLog(knowledge_base_id=kb.id,actor_user_id=user.id,action='upload',resource_type='document',resource_id=str(doc.id)))
        db.commit()
    except Exception as exc:
        db.rollback()
        try:
            enqueue_cloudinary_cleanup(db, stored['public_id'], stored['resource_type'])
            db.commit()
        except Exception:
            db.rollback()
            logger.error('Could not persist the Cloudinary cleanup retry job.')
            try:
                from app.core.observability import capture_exception
                capture_exception(exc)
            except Exception:
                pass
        raise HTTPException(500, 'The file was uploaded but could not be queued. Please try again.') from None
    db.refresh(doc)
    record_usage(db, user, 'documents', 1, knowledge_base=kb, details={'bytes':len(data)})
    db.commit()
    return DocumentUploadResponse(document=DocumentResponse.model_validate(doc), message='Upload accepted. Your file is being processed.')

@router.get('/upload-config')
def upload_config(kb_id: UUID, user: User=Depends(current_user), db: Session=Depends(get_db)):
    owned_kb(db, user.id, kb_id)
    return {'max_upload_mb': max_upload_mb(), 'max_files': 10,
            'allowed_extensions': ['.pdf', '.docx', '.pptx', '.xlsx', '.txt', '.csv', '.md', '.json', '.html', '.jpg', '.jpeg', '.png', '.heic']}

@router.get('', response_model=DocumentListResponse)
def listing(kb_id: UUID, user: User=Depends(current_user), db: Session=Depends(get_db)):
    kb = owned_kb(db, user.id, kb_id)
    items = list(db.scalars(select(Document).where(Document.knowledge_base_id == kb_id).order_by(Document.is_pinned.desc(), Document.created_at.desc())).all())
    shared = db.scalars(select(DocumentShare).where(
        DocumentShare.recipient_user_id == user.id,
        DocumentShare.recipient_knowledge_base_id == kb_id,
        DocumentShare.status == 'accepted',
    ).order_by(DocumentShare.updated_at.desc()).limit(200)).all()
    existing_ids = {document.id for document in items}
    for share in shared:
        if share.document_id not in existing_ids:
            items.append(DocumentResponse.model_validate(share.document).model_copy(update={'shared': True}))
            existing_ids.add(share.document_id)
    if kb.kind == 'matter':
        db.add(MatterAccessLog(knowledge_base_id=kb.id,actor_user_id=user.id,action='list_documents'))
        db.commit()
    return DocumentListResponse(items=items, total=len(items))

@router.get('/{doc_id}/status', response_model=DocumentStatusResponse)
def status(kb_id: UUID, doc_id: UUID, user: User=Depends(current_user), db: Session=Depends(get_db)):
    d = owned_document(db, user.id, kb_id, doc_id, 'read')
    kb = db.get(KnowledgeBase,kb_id)
    if kb and kb.kind == 'matter':
        db.add(MatterAccessLog(knowledge_base_id=kb.id,actor_user_id=user.id,action='read_document_status',resource_type='document',resource_id=str(doc_id)));db.commit()
    db.refresh(d)
    return DocumentStatusResponse(document_id=d.id, status=d.status, progress_stage=d.progress_stage, page_count=d.page_count, chunk_count=d.chunk_count, processing_error=d.processing_error, processed_at=d.processed_at, ocr_used=d.ocr_used, ocr_confidence=d.ocr_confidence, low_ocr_confidence=d.ocr_used and (d.ocr_confidence is None or d.ocr_confidence < 60))

@router.delete('/{doc_id}', status_code=204)
def delete(kb_id: UUID, doc_id: UUID, user: User=Depends(current_user), db: Session=Depends(get_db)):
    d = owned_document(db, user.id, kb_id, doc_id, 'manage_folders')
    if d.cloudinary_public_id:
        enqueue_cloudinary_cleanup(db, d.cloudinary_public_id, d.cloudinary_resource_type or 'raw')
    db.query(Conversation).filter(Conversation.document_id == doc_id).delete(synchronize_session=False)
    kb = d.knowledge_base
    if kb and kb.kind == 'matter': db.add(MatterAccessLog(knowledge_base_id=kb.id,actor_user_id=user.id,action='delete_document',resource_type='document',resource_id=str(doc_id)))
    if kb and kb.organization_id:
        db.add(AuditEvent(organization_id=kb.organization_id, actor_user_id=user.id, action='document_deleted', resource_type='document', resource_id=str(doc_id), details={'filename': d.original_filename}))
    db.delete(d)
    db.commit()

@router.patch('/{doc_id}', response_model=DocumentResponse)
def update_document(kb_id: UUID, doc_id: UUID, data: DocumentUpdate, user: User=Depends(current_user), db: Session=Depends(get_db)):
    document = owned_document(db, user.id, kb_id, doc_id, 'manage_folders')
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(document, key, value)
    db.commit()
    db.refresh(document)
    return document

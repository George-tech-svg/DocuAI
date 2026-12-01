"""Validate, extract, index, and manage uploaded documents."""

from datetime import datetime, timezone
import os
import logging
from time import perf_counter
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.knowledge_base import KnowledgeBase
from app.services.knowledge_base_service import get_knowledge_base, KnowledgeBaseNotFoundError
from app.services.file_validation import validate_upload
from app.services.ocr import extract_document
from app.services.chunking import chunk_pages
from app.services.embeddings import iter_embedding_batches
from app.core.config import max_extracted_chars, max_upload_mb
from app.models.entities import User
from app.services.permissions import require

logger = logging.getLogger(__name__)

class OCRQuotaExceeded(RuntimeError):
    pass

class UnreadableDocumentError(ValueError):
    """An intact upload that cannot produce text should not retry unchanged."""

    def __init__(self, message: str):
        super().__init__(message)
        self.public_message = message

def owned_kb(db, user_id, kb_id, action='read'):
    """Compatibility wrapper delegating personal/org access to central policy."""
    kb = db.get(KnowledgeBase, kb_id)
    user = db.get(User, user_id)
    if not kb or not user:
        raise HTTPException(404, 'Knowledge base not found')
    return require(user, action, kb, db)

def owned_document(db, user_id, kb_id, doc_id, action='read'):
    """Authorize a document action, including accepted shares, through central policy."""
    d = db.scalar(select(Document).where(Document.id == doc_id, Document.knowledge_base_id == kb_id))
    if not d: raise HTTPException(404, 'Document not found')
    user = db.get(User, user_id)
    if not user: raise HTTPException(404, 'Document not found')
    return require(user, action, d, db)

def process_upload(db: Session, user_id, kb_id, filename: str, data: bytes, document_id=None, raise_on_error: bool = False):
    """Extract/index an already stored original; a durable worker calls this."""
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise HTTPException(404, 'Knowledge base not found')
    # File parsing and deep safety scans belong to the durable worker so the
    # user's upload request can return after storage instead of waiting on them.
    name, mime = validate_upload(filename, data, max_upload_mb())
    if document_id is None:
        doc = Document(knowledge_base_id=kb_id, original_filename=name, content_type=mime, file_size_bytes=len(data), status='pending', chunk_count=0)
        db.add(doc)
        db.commit()
        db.refresh(doc)
    else:
        doc = db.get(Document, document_id)
        # The user may have deleted the pending record before the worker began.
        if doc is None or doc.knowledge_base_id != kb_id:
            return None
        if doc.uploaded_by_user_id and doc.uploaded_by_user_id != user_id:
            raise HTTPException(404, 'Document not found')
    overall_started = perf_counter()
    processing_document_id = doc.id
    try:
        doc.status = 'processing'
        doc.progress_stage = 'extracting'
        doc.processing_error = None
        doc.ocr_used = False
        doc.ocr_confidence = None
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == processing_document_id))
        db.commit()
        logger.info('Document %s processing started (%s bytes).', processing_document_id, len(data))
        stage_started = perf_counter()
        logger.info('Document %s: extracting text.', processing_document_id)
        def mark_ocr_stage():
            current = db.get(Document, processing_document_id)
            if current:
                current.progress_stage = 'ocr'
                current.updated_at = datetime.now(timezone.utc)
                db.commit()

        extracted = extract_document(name, data, on_ocr=mark_ocr_stage)
        pages = extracted['pages']
        doc = db.get(Document, processing_document_id)
        doc.ocr_used = extracted['ocr_used']
        doc.ocr_confidence = extracted['ocr_confidence']
        db.commit()
        if extracted['ocr_used']:
            from app.services.entitlements import record_usage, enforce_limit
            uploader=db.get(User,doc.uploaded_by_user_id) if doc.uploaded_by_user_id else None
            if uploader:
                ocr_pages=max(1,len(pages))
                record_usage(db,uploader,'ocr_pages',ocr_pages,
                    estimated_cost_kes=ocr_pages*float(os.getenv('OCR_COST_PER_PAGE_KES','0.50')),
                    knowledge_base=kb,details={'estimated':True})
                db.commit()
                # OCR has already run, but stopping here avoids extra embedding
                # work once the monthly page allowance is exceeded.
                try:enforce_limit(db,uploader,'ocr_pages',knowledge_base=kb,amount=0)
                except HTTPException as exc:raise OCRQuotaExceeded(str(exc.detail)) from exc
        logger.info('Document %s: extracted %s page(s) in %.1f seconds.', processing_document_id, len(pages), perf_counter() - stage_started)
        extracted_chars = sum(len(text) for _, text in pages)
        if extracted_chars > max_extracted_chars():
            raise ValueError(
                'The extracted document text is too large to index on this service '
                f'(maximum {max_extracted_chars():,} characters).'
            )
        stage_started = perf_counter()
        chunks = chunk_pages(pages)
        if not chunks:
            if extracted['ocr_failures']:
                raise UnreadableDocumentError(extracted.get('ocr_error') or 'We could not read text from this file. Try a clearer PDF or image, or use a text-based document.')
            raise UnreadableDocumentError('No readable text was found in this file. Please try a clearer scan or photo, or upload a text-based document.')
        logger.info('Document %s: created %s text chunk(s).', processing_document_id, len(chunks))
        stage_started = perf_counter()
        logger.info('Document %s: generating embeddings in batches.', processing_document_id)
        doc.progress_stage = 'embedding'
        db.commit()
        for batch_start in range(0, len(chunks), 32):
            batch_chunks = chunks[batch_start:batch_start + 32]
            batch_contents = [content for _, content in batch_chunks]
            vectors = [
                vector
                for vector_batch in iter_embedding_batches(batch_contents, batch_size=16)
                for vector in vector_batch
            ]
            for offset, ((page, content), embedding) in enumerate(zip(batch_chunks, vectors)):
                db.add(DocumentChunk(
                    document_id=processing_document_id,
                    chunk_index=batch_start + offset,
                    page_number=page,
                    content=content,
                    embedding=embedding,
                ))
            # Persist bounded batches and refresh the processing timestamp. If
            # If the daemon is terminated, the status endpoint can identify
            # the last point at which real progress was made.
            doc.updated_at = datetime.now(timezone.utc)
            db.commit()
        logger.info('Document %s: generated embeddings in %.1f seconds.', processing_document_id, perf_counter() - stage_started)
        doc.page_count = len(pages)
        doc.chunk_count = len(chunks)
        doc.status = 'ready'
        doc.progress_stage = 'ready'
        doc.processed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(doc)
        logger.info('Document %s ready after %.1f seconds.', processing_document_id, perf_counter() - overall_started)
    except Exception as exc:
        # A user may delete a document while extraction or embedding is in
        # progress. Roll back first and retain the ID separately: touching an
        # expired ORM object after a failed flush can raise PendingRollbackError.
        db.rollback()
        logger.exception('Document processing failed for document %s', processing_document_id)
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == processing_document_id))
        if db.get(Document, processing_document_id) is None:
            db.commit()
            return None
        if isinstance(exc,OCRQuotaExceeded):
            db.execute(Document.__table__.update().where(Document.id==processing_document_id).values(
                status='failed',progress_stage='extracting',processing_error='Document processing failed. Please try again.',updated_at=datetime.now(timezone.utc)))
            db.commit()
            return db.get(Document,processing_document_id)
        if raise_on_error:
            db.commit()
            raise
        result = db.execute(
            Document.__table__.update()
            .where(Document.id == processing_document_id)
            .values(
                status='failed',
                progress_stage='extracting',
                processing_error='Document processing failed. Please try again.',
                updated_at=datetime.now(timezone.utc),
            )
        )
        if result.rowcount == 0:
            # The row was deleted while this worker was processing it. The
            # chunk cleanup is harmless and the database may have cascaded it.
            db.rollback()
            return None
        db.commit()
        doc = db.get(Document, processing_document_id)
    return doc

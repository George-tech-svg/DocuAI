"""Retryable Cloudinary cleanup and report-only asset reconciliation."""
import logging

import cloudinary.api
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.entities import LibraryDocument
from app.core.observability import capture_operational_alert
from app.services.storage import delete_file

logger = logging.getLogger('documind.cloudinary')


def cleanup_cloudinary_asset(public_id: str, resource_type: str = 'raw', asset_type: str = 'upload') -> None:
    delete_file(public_id, resource_type, asset_type)


def reconcile_cloudinary_assets(db: Session) -> dict:
    """List assets under the application prefix and report those without rows."""
    known_ids = set(db.scalars(select(Document.cloudinary_public_id).where(Document.cloudinary_public_id.is_not(None))).all())
    known_ids.update(db.scalars(select(LibraryDocument.cloudinary_public_id).where(LibraryDocument.cloudinary_public_id.is_not(None))).all())
    cursor = None
    orphan_ids = []
    while True:
        result = cloudinary.api.resources(
            type='upload', prefix='documind/', max_results=500, next_cursor=cursor,
            resource_type='raw',
        )
        for asset in result.get('resources', []):
            public_id = asset.get('public_id')
            if public_id and public_id not in known_ids:
                orphan_ids.append(public_id)
        cursor = result.get('next_cursor')
        if not cursor:
            break
    if orphan_ids:
        logger.error('Cloudinary orphan reconciliation found %s unreferenced assets: %s', len(orphan_ids), orphan_ids[:100])
        capture_operational_alert('Cloudinary orphan reconciliation found unreferenced assets.', orphan_count=len(orphan_ids))
    else:
        logger.info('Cloudinary orphan reconciliation found no unreferenced assets.')
    return {'assets_checked': len(known_ids) + len(orphan_ids), 'orphan_count': len(orphan_ids), 'orphan_ids': orphan_ids}

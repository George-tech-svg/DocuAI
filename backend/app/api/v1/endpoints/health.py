"""Simple health endpoint for monitoring."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services.operational_monitoring import deep_health
router = APIRouter(tags=['Health'])

@router.get('/health')
def health():
    return {'status': 'ok'}


@router.get('/deep-health')
def deep_health_endpoint(db: Session = Depends(get_db)):
    try:
        result = deep_health(db)
    except Exception:
        raise HTTPException(503, 'A required application service is unavailable.')
    if result['status'] != 'ok':
        raise HTTPException(503, result)
    return result

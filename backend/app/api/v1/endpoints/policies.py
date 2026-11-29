"""Public bilingual policy pages and authenticated version acceptance."""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import admin_user, current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models.entities import AuditEvent, Job, PolicyDocument, PrivacyConsent, User
from app.services.policy_acceptance import current_policy, is_accepted
from app.services.security_controls import _private_hash

router = APIRouter(prefix='/policies', tags=['Policies'])


class PolicyAcceptRequest(BaseModel):
    slugs: list[str] = Field(min_length=1, max_length=15)


class PolicyPublish(BaseModel):
    version: str = Field(min_length=1, max_length=40)
    effective_from: datetime
    title_en: str = Field(min_length=2, max_length=180)
    title_sw: str = Field(min_length=2, max_length=180)
    body_en: str = Field(min_length=20, max_length=100000)
    body_sw: str = Field(min_length=20, max_length=100000)
    summary_en: str = Field(min_length=5, max_length=500)
    summary_sw: str = Field(min_length=5, max_length=500)
    requires_acceptance: bool
    applies_to: str = Field(pattern='^(all|school|professional|organization_admin|whatsapp)$')
    change_note: str = Field(min_length=3, max_length=2000)
    notify_users: bool = False


def _metadata(row: PolicyDocument):
    return {'slug':row.slug,'title_en':row.title_en,'title_sw':row.title_sw,
        'summary_en':row.summary_en,'summary_sw':row.summary_sw,'version':row.version,
        'effective_from':row.effective_from,'requires_acceptance':row.requires_acceptance,
        'applies_to':row.applies_to,'category':row.category,'sort_order':row.sort_order,
        'change_note':row.change_note}


@router.get('')
def policy_index(db: Session = Depends(get_db)):
    rows = db.scalars(select(PolicyDocument).where(PolicyDocument.is_current.is_(True))
        .order_by(PolicyDocument.category, PolicyDocument.sort_order)).all()
    return {'reviewed':get_settings().POLICIES_REVIEWED.strip().lower() == 'true',
        'items':[_metadata(row) for row in rows]}


@router.get('/acceptance/status')
def acceptance_status(applies_to: str = 'all', user: User = Depends(current_user), db: Session = Depends(get_db)):
    if applies_to not in {'all','school','professional','organization_admin','whatsapp'}:
        raise HTTPException(422, 'Unknown policy context.')
    rows = db.scalars(select(PolicyDocument).where(PolicyDocument.is_current.is_(True),
        PolicyDocument.requires_acceptance.is_(True),
        PolicyDocument.applies_to.in_(['all', applies_to]))).all()
    missing = [_metadata(row) for row in rows if not is_accepted(db, user.id, row)]
    return {'required':bool(missing),'items':missing}


@router.post('/accept')
def accept_policies(data: PolicyAcceptRequest, request: Request,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    slugs = list(dict.fromkeys(data.slugs))
    rows = db.scalars(select(PolicyDocument).where(PolicyDocument.slug.in_(slugs),
        PolicyDocument.is_current.is_(True), PolicyDocument.requires_acceptance.is_(True))).all()
    found = {row.slug:row for row in rows}
    if set(slugs) != set(found):
        raise HTTPException(422, 'One or more policies are not current or do not require acceptance.')
    ip = request.client.host if request.client else 'unknown'
    ip_hash = _private_hash('policy-acceptance-ip', ip)
    now = datetime.now(timezone.utc)
    accepted = []
    for slug, row in found.items():
        if not is_accepted(db, user.id, row):
            db.add(PrivacyConsent(user_id=user.id, policy=slug, version=row.version,
                ip_hash=ip_hash, accepted_at=now))
        accepted.append({'slug':slug,'version':row.version})
    db.add(AuditEvent(organization_id=None, actor_user_id=user.id, action='policies_accepted',
        resource_type='policy_documents', resource_id=','.join(slugs),
        details={'policies':accepted,'ip_hash':ip_hash}))
    db.commit()
    return {'accepted':accepted,'accepted_at':now}


@router.get('/admin/documents')
def admin_policy_documents(_admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(PolicyDocument).order_by(PolicyDocument.slug, PolicyDocument.created_at.desc())).all()
    return [{**_metadata(row),'id':row.id,'is_current':row.is_current,
        'body_en':row.body_en,'body_sw':row.body_sw} for row in rows]


@router.get('/admin/acceptance-counts')
def admin_acceptance_counts(_admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    rows = db.execute(select(PrivacyConsent.policy, PrivacyConsent.version,
        func.count(PrivacyConsent.id)).where(PrivacyConsent.policy.notin_(['terms','privacy']))
        .group_by(PrivacyConsent.policy, PrivacyConsent.version)).all()
    return [{'slug':slug,'version':version,'acceptances':count} for slug,version,count in rows]


@router.post('/admin/{slug}/versions', status_code=201)
def publish_policy_version(slug: str, data: PolicyPublish,
                           _admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    previous = current_policy(db, slug)
    if previous is None:
        raise HTTPException(404, 'Policy not found.')
    if db.scalar(select(PolicyDocument.id).where(PolicyDocument.slug == slug,
        PolicyDocument.version == data.version)):
        raise HTTPException(409, 'That policy version already exists.')
    if previous.is_current:
        previous.is_current = False
    effective = data.effective_from
    if effective.tzinfo is None:
        effective = effective.replace(tzinfo=timezone.utc)
    row = PolicyDocument(slug=slug, title_en=data.title_en, title_sw=data.title_sw,
        body_en=data.body_en, body_sw=data.body_sw, summary_en=data.summary_en,
        summary_sw=data.summary_sw, version=data.version, effective_from=effective,
        is_current=True, requires_acceptance=data.requires_acceptance,
        applies_to=data.applies_to, category=previous.category, sort_order=previous.sort_order,
        change_note=data.change_note)
    db.add(row); db.flush()
    if data.notify_users:
        db.add(Job(type='notify_policy_update', payload={'policy_document_id':str(row.id)}, max_attempts=4))
    db.add(AuditEvent(organization_id=None, actor_user_id=_admin.id, action='policy_version_published',
        resource_type='policy_document', resource_id=str(row.id),
        details={'slug':slug,'version':data.version,'notify_users':data.notify_users,'change_note':data.change_note}))
    db.commit(); db.refresh(row)
    return {**_metadata(row),'id':row.id,'is_current':row.is_current,'notification_queued':data.notify_users}


@router.get('/{slug}/versions')
def policy_versions(slug: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(PolicyDocument).where(PolicyDocument.slug == slug)
        .order_by(PolicyDocument.effective_from.desc(), PolicyDocument.created_at.desc())).all()
    if not rows:
        raise HTTPException(404, 'Policy not found.')
    return [_metadata(row) | {'is_current':row.is_current} for row in rows]


@router.get('/{slug}')
def policy_detail(slug: str, lang: str = 'en', version: str | None = None, db: Session = Depends(get_db)):
    if lang not in {'en','sw'}:
        raise HTTPException(422, 'Language must be en or sw.')
    row = (db.scalar(select(PolicyDocument).where(PolicyDocument.slug == slug,
        PolicyDocument.version == version)) if version else current_policy(db, slug))
    if row is None:
        raise HTTPException(404, 'Policy not found.')
    return {**_metadata(row),'reviewed':get_settings().POLICIES_REVIEWED.strip().lower() == 'true',
        'title':row.title_en if lang == 'en' else row.title_sw,
        'summary':row.summary_en if lang == 'en' else row.summary_sw,
        'body':row.body_en if lang == 'en' else row.body_sw,'language':lang}

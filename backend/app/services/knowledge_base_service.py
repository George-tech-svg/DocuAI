"""Manage knowledge bases while enforcing user ownership."""

from uuid import UUID
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from app.models.knowledge_base import KnowledgeBase
from app.models.conversation import Conversation
from app.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseUpdate
from app.services.job_queue import enqueue_cloudinary_cleanup
from app.models.entities import User, Organization, OrganizationMember, AuditEvent, MatterMember
from app.services.permissions import can, require_organization_role

class KnowledgeBaseNotFoundError(Exception):
    pass

def get_knowledge_base(db: Session, user_id: UUID, knowledge_base_id: UUID):
    kb = db.get(KnowledgeBase, knowledge_base_id)
    user = db.get(User, user_id)
    if kb is None or user is None or not can(user, 'read', kb, db):
        raise KnowledgeBaseNotFoundError()
    return kb

def create_knowledge_base(db: Session, user_id: UUID, data: KnowledgeBaseCreate):
    user = db.get(User, user_id)
    organization_id = getattr(data, 'organization_id', None)
    if organization_id:
        organization = db.get(Organization, organization_id)
        if not organization or not can(user, 'manage_folders', organization, db):
            raise KnowledgeBaseNotFoundError()
    kb = KnowledgeBase(user_id=user_id, organization_id=organization_id, name=data.name,
        description=data.description, is_sensitive=getattr(data, 'is_sensitive', False),
        kind=getattr(data, 'kind', 'standard'))
    db.add(kb)
    db.flush()
    if organization_id:
        db.add(AuditEvent(organization_id=organization_id, actor_user_id=user_id, action='folder_created', resource_type='knowledge_base', resource_id=str(kb.id), details={'name': kb.name}))
    db.commit()
    db.refresh(kb)
    return kb

def list_knowledge_bases(db: Session, user_id: UUID):
    org_ids = select(OrganizationMember.organization_id).where(OrganizationMember.user_id == user_id)
    assigned_matters = select(MatterMember.id).where(
        MatterMember.knowledge_base_id == KnowledgeBase.id,
        MatterMember.user_id == user_id,
    ).exists()
    personal_folders = and_(
        KnowledgeBase.user_id == user_id,
        KnowledgeBase.organization_id.is_(None),
    )
    organization_folders = and_(
        KnowledgeBase.organization_id.in_(org_ids),
        or_(KnowledgeBase.kind != 'matter', assigned_matters),
    )
    return db.scalars(
        select(KnowledgeBase)
        .where(or_(personal_folders, organization_folders))
        .order_by(KnowledgeBase.is_pinned.desc(), KnowledgeBase.created_at.desc())
    ).all()

def update_knowledge_base(db: Session, user_id: UUID, knowledge_base_id: UUID, data: KnowledgeBaseUpdate):
    kb = get_knowledge_base(db, user_id, knowledge_base_id)
    user = db.get(User, user_id)
    if not can(user, 'manage_folders', kb, db): raise KnowledgeBaseNotFoundError()
    # A matter must remain a matter: changing its kind through the generic
    # folder endpoint would make its contents visible to ordinary org members.
    if kb.kind == 'matter' and data.kind is not None:
        raise KnowledgeBaseNotFoundError()
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(kb, k, v)
    db.commit()
    db.refresh(kb)
    return kb

def delete_knowledge_base(db: Session, user_id: UUID, knowledge_base_id: UUID):
    kb = get_knowledge_base(db, user_id, knowledge_base_id)
    user = db.get(User, user_id)
    if not can(user, 'manage_folders', kb, db): raise KnowledgeBaseNotFoundError()
    # Organization managers can manage assignment/settings, but deleting a
    # confidential client file requires an explicitly assigned matter manager.
    if kb.kind == 'matter':
        assignment = db.scalar(select(MatterMember.role).where(
            MatterMember.knowledge_base_id == kb.id,
            MatterMember.user_id == user_id,
        ))
        if assignment not in {'owner', 'admin'}:
            raise KnowledgeBaseNotFoundError()
    # Queue external cleanup transactionally before cascading metadata. Job
    # retries preserve the Cloudinary deletion even during provider outages.
    for document in kb.documents:
        if document.cloudinary_public_id:
            enqueue_cloudinary_cleanup(db, document.cloudinary_public_id, document.cloudinary_resource_type or 'raw')
    for conversation in list(kb.conversations):
        db.delete(conversation)
    if kb.organization_id:
        db.add(AuditEvent(organization_id=kb.organization_id, actor_user_id=user_id, action='folder_deleted', resource_type='knowledge_base', resource_id=str(kb.id), details={'name': kb.name}))
    db.delete(kb)
    db.commit()

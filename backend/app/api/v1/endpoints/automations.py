"""User automations, inbound email, usage, API keys and outbound webhooks."""
from __future__ import annotations
import base64, hashlib, hmac, json, os, secrets, re
from datetime import datetime, timezone, timedelta
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field, EmailStr, HttpUrl
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api.dependencies import current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models.entities import (Document, DocumentSuggestion, IntegrationApiKey, InboundEmailAddress,
    InboundEmailMessage, Job, KnowledgeBase, LibraryCollection, LibraryWatchRule, Message, MessageUsage,
    NotificationPreference, Organization, OrganizationMember, User, WebhookDelivery, WebhookEndpoint)
from app.services.permissions import can
from app.services.inbound_email import NormalizedInboundProvider, sender_is_allowed, verify_inbound_signature
from app.services.webhooks import EVENTS, api_key_digest, validate_webhook_url
from app.services.security_controls import enforce_rate_limit, read_limited_body, request_ip_key
from app.core.config import max_upload_mb

router=APIRouter(prefix='/automation',tags=['Automations'],dependencies=[Depends(HTTPBearer(auto_error=False))])

class DigestUpdate(BaseModel):
    frequency:str=Field(pattern=r'^(off|daily|weekly)$')
    channel:str=Field(pattern=r'^(email|whatsapp|in_app)$')
    timezone:str=Field(default='Africa/Nairobi',max_length=80)

class WatchInput(BaseModel):
    collection_id:UUID
    knowledge_base_id:UUID|None=None
    tags:list[str]=Field(default_factory=list,max_length=20)

class ApiKeyInput(BaseModel):
    name:str=Field(min_length=2,max_length=100)
    organization_id:UUID|None=None

class HookInput(BaseModel):
    url:str=Field(min_length=10,max_length=1500)
    events:list[str]=Field(min_length=1,max_length=3)
    organization_id:UUID|None=None

class InboundAddressInput(BaseModel):
    knowledge_base_id:UUID
    organization_id:UUID|None=None

class SuggestionAccept(BaseModel):
    knowledge_base_id:UUID|None=None

class UsageLimits(BaseModel):
    documents:int|None=Field(default=None,ge=1,le=10_000_000)
    questions:int|None=Field(default=None,ge=1,le=100_000_000)
    ocr_pages:int|None=Field(default=None,ge=1,le=100_000_000)
    messages:int|None=Field(default=None,ge=1,le=100_000_000)

def _org_role(db,user,org_id):
    org=db.get(Organization,org_id)
    if not org or not can(user,'manage_folders',org,db):raise HTTPException(404,'Workspace not found or access denied.')
    return org

@router.get('/digest-preferences')
def get_digest_preferences(user:User=Depends(current_user),db:Session=Depends(get_db)):
    pref=db.get(NotificationPreference,user.id)
    return {'frequency':pref.digest_frequency if pref else 'off','channel':pref.digest_channel if pref else 'email','timezone':pref.timezone if pref else 'Africa/Nairobi'}

@router.put('/digest-preferences')
def set_digest_preferences(data:DigestUpdate,user:User=Depends(current_user),db:Session=Depends(get_db)):
    from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
    try:ZoneInfo(data.timezone)
    except ZoneInfoNotFoundError as exc:raise HTTPException(422,'Choose a valid timezone, such as Africa/Nairobi.') from exc
    if data.channel=='whatsapp':
        from app.models.entities import WhatsAppLink
        link=db.get(WhatsAppLink,user.id)
        if not link or not link.active or not link.opted_in_at or link.opted_out_at:raise HTTPException(422,'Link and opt in to WhatsApp before selecting it.')
    pref=db.get(NotificationPreference,user.id)
    if not pref:pref=NotificationPreference(user_id=user.id);db.add(pref)
    pref.digest_frequency=data.frequency;pref.digest_channel=data.channel;pref.timezone=data.timezone;db.commit()
    return {'frequency':pref.digest_frequency,'channel':pref.digest_channel,'timezone':pref.timezone}

@router.get('/library-watches')
def list_library_watches(user:User=Depends(current_user),db:Session=Depends(get_db)):
    rows=db.scalars(select(LibraryWatchRule).where(LibraryWatchRule.user_id==user.id).order_by(LibraryWatchRule.created_at.desc())).all()
    return [{'id':r.id,'collection_id':r.collection_id,'folder_id':r.knowledge_base_id,'tags':r.tags,'active':r.active} for r in rows]

@router.post('/library-watches',status_code=201)
def add_library_watch(data:WatchInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    collection=db.get(LibraryCollection,data.collection_id)
    if not collection:raise HTTPException(404,'Library collection not found.')
    folder=db.get(KnowledgeBase,data.knowledge_base_id) if data.knowledge_base_id else None
    if data.knowledge_base_id and (not folder or not can(user,'read',folder,db)):raise HTTPException(404,'Folder not found or access denied.')
    rule=LibraryWatchRule(user_id=user.id,organization_id=folder.organization_id if folder else None,knowledge_base_id=folder.id if folder else None,collection_id=collection.id,tags=[t.strip()[:80] for t in data.tags if t.strip()][:20])
    db.add(rule)
    try:db.commit()
    except Exception as exc:db.rollback();raise HTTPException(409,'This collection is already watched for that folder.') from exc
    db.refresh(rule);return {'id':rule.id,'collection_id':rule.collection_id,'folder_id':rule.knowledge_base_id,'tags':rule.tags,'active':rule.active}

@router.delete('/library-watches/{watch_id}',status_code=204)
def remove_library_watch(watch_id:UUID,user:User=Depends(current_user),db:Session=Depends(get_db)):
    row=db.get(LibraryWatchRule,watch_id)
    if not row or row.user_id!=user.id:raise HTTPException(404,'Watch rule not found.')
    db.delete(row);db.commit()

@router.post('/api-keys',status_code=201)
def create_api_key(data:ApiKeyInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    if data.organization_id:_org_role(db,user,data.organization_id)
    raw='dm_live_'+secrets.token_urlsafe(32)
    row=IntegrationApiKey(user_id=user.id,organization_id=data.organization_id,name=data.name.strip(),prefix=raw[:15],token_hash=api_key_digest(raw))
    db.add(row);db.commit();db.refresh(row)
    return {'id':row.id,'name':row.name,'prefix':row.prefix,'api_key':raw,'created_at':row.created_at,'warning':'Copy this key now. It will not be shown again.'}

@router.get('/api-keys')
def list_api_keys(user:User=Depends(current_user),db:Session=Depends(get_db)):
    rows=db.scalars(select(IntegrationApiKey).where(IntegrationApiKey.user_id==user.id,IntegrationApiKey.revoked_at.is_(None)).order_by(IntegrationApiKey.created_at.desc())).all()
    return [{'id':r.id,'name':r.name,'prefix':r.prefix,'organization_id':r.organization_id,'created_at':r.created_at,'last_used_at':r.last_used_at} for r in rows]

@router.delete('/api-keys/{key_id}',status_code=204)
def revoke_api_key(key_id:UUID,user:User=Depends(current_user),db:Session=Depends(get_db)):
    row=db.get(IntegrationApiKey,key_id)
    if not row or row.user_id!=user.id:raise HTTPException(404,'API key not found.')
    row.revoked_at=datetime.now(timezone.utc);db.commit()

@router.post('/webhooks',status_code=201)
def create_webhook(data:HookInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    if any(event not in EVENTS for event in data.events):raise HTTPException(422,'Choose supported events: document.ready, event.created, reminder.sent.')
    if data.organization_id:_org_role(db,user,data.organization_id)
    try:url=validate_webhook_url(data.url)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    secret='whsec_'+secrets.token_urlsafe(32)
    row=WebhookEndpoint(user_id=user.id,organization_id=data.organization_id,url=url,secret=secret,events=list(dict.fromkeys(data.events)))
    db.add(row);db.commit();db.refresh(row)
    return {'id':row.id,'url':row.url,'events':row.events,'secret':secret,'warning':'Save this signing secret now. It will not be shown again.'}

@router.get('/webhooks')
def list_webhooks(user:User=Depends(current_user),db:Session=Depends(get_db)):
    from app.models.entities import OrganizationMember
    orgs=select(OrganizationMember.organization_id).where(OrganizationMember.user_id==user.id,OrganizationMember.role.in_(['owner','admin']))
    rows=db.scalars(select(WebhookEndpoint).where(((WebhookEndpoint.user_id==user.id)|(WebhookEndpoint.organization_id.in_(orgs)))).order_by(WebhookEndpoint.created_at.desc())).all()
    return [{'id':r.id,'url':r.url,'events':r.events,'organization_id':r.organization_id,'active':r.active,'created_at':r.created_at} for r in rows]

@router.get('/webhooks/{hook_id}/deliveries')
def webhook_deliveries(hook_id:UUID,user:User=Depends(current_user),db:Session=Depends(get_db)):
    hook=db.get(WebhookEndpoint,hook_id)
    if not hook or (hook.user_id!=user.id and (not hook.organization_id or not can(user,'manage_folders',db.get(Organization,hook.organization_id),db))):raise HTTPException(404,'Webhook not found.')
    rows=db.scalars(select(WebhookDelivery).where(WebhookDelivery.endpoint_id==hook.id).order_by(WebhookDelivery.created_at.desc()).limit(100)).all()
    return [{'id':r.id,'event':r.event_type,'status':r.status,'attempts':r.attempts,'http_status':r.http_status,'last_error':r.last_error,'created_at':r.created_at,'delivered_at':r.delivered_at} for r in rows]

@router.delete('/webhooks/{hook_id}',status_code=204)
def delete_webhook(hook_id:UUID,user:User=Depends(current_user),db:Session=Depends(get_db)):
    hook=db.get(WebhookEndpoint,hook_id)
    if not hook or (hook.user_id!=user.id and (not hook.organization_id or not can(user,'manage_folders',db.get(Organization,hook.organization_id),db))):raise HTTPException(404,'Webhook not found.')
    hook.active=False;db.commit()

@router.post('/inbound-addresses',status_code=201)
def create_inbound_address(data:InboundAddressInput,user:User=Depends(current_user),db:Session=Depends(get_db)):
    domain=os.getenv('INBOUND_EMAIL_DOMAIN','').strip().lower().lstrip('@')
    if not domain or not os.getenv('SMTP_HOST','').strip():raise HTTPException(503,'Email-in needs INBOUND_EMAIL_DOMAIN and SMTP_HOST configured on the backend.')
    folder=db.get(KnowledgeBase,data.knowledge_base_id)
    if not folder or not can(user,'upload',folder,db):raise HTTPException(404,'Folder not found or upload access denied.')
    if folder.organization_id!=data.organization_id:raise HTTPException(422,'Choose a folder from the selected personal or organization workspace.')
    if folder.kind=='matter':raise HTTPException(422,'Matter folders cannot use email-in. Upload client documents directly after reviewing confidentiality.')
    allowed=[user.email.lower()] if user.is_verified else []
    if data.organization_id:
        _org_role(db,user,data.organization_id)
        from app.models.entities import OrganizationMember
        senders=db.scalars(select(User.email).join(OrganizationMember,OrganizationMember.user_id==User.id).where(OrganizationMember.organization_id==data.organization_id,User.is_verified.is_(True))).all()
        allowed=sorted({email.lower() for email in senders}) or allowed
    alias=secrets.token_urlsafe(18).lower().replace('_','').replace('-','')
    if not allowed:raise HTTPException(422,'Email-in requires at least one account whose email ownership has been verified.')
    row=InboundEmailAddress(user_id=None if data.organization_id else user.id,organization_id=data.organization_id,knowledge_base_id=folder.id,address=f'{alias}@{domain}',allowed_senders=allowed,active=True)
    db.add(row);db.commit();db.refresh(row)
    return {'id':row.id,'address':row.address,'folder_id':row.knowledge_base_id,'allowed_senders':row.allowed_senders,'note':'Only your verified account email is accepted. Update this allow-list only after verifying sender ownership.'}

@router.get('/inbound-addresses')
def list_inbound_addresses(user:User=Depends(current_user),db:Session=Depends(get_db)):
    rows=db.scalars(select(InboundEmailAddress).where(InboundEmailAddress.active.is_(True),InboundEmailAddress.user_id==user.id)).all()
    memberships=db.scalars(select(OrganizationMember).where(OrganizationMember.user_id==user.id,OrganizationMember.role.in_(['owner','admin']))).all()
    for membership in memberships:
        rows.extend(db.scalars(select(InboundEmailAddress).where(InboundEmailAddress.organization_id==membership.organization_id,InboundEmailAddress.active.is_(True))).all())
    return [{'id':r.id,'address':r.address,'folder_id':r.knowledge_base_id,'allowed_senders':r.allowed_senders} for r in rows]

@router.post('/email/inbound',status_code=202)
async def inbound_email(request:Request,db:Session=Depends(get_db)):
    settings=get_settings()
    enforce_rate_limit(db,'inbound-email-ip',request_ip_key(request),settings.INBOUND_EMAIL_RATE_PER_MINUTE,60)
    raw=await read_limited_body(request,settings.INBOUND_EMAIL_MAX_BODY_BYTES,'Inbound email payload is too large.')
    secret=os.getenv('INBOUND_EMAIL_WEBHOOK_SECRET','')
    if not verify_inbound_signature(secret,raw,request.headers.get('X-DocuMind-Signature','')):raise HTTPException(401,'Invalid inbound email provider signature.')
    try:normalized=NormalizedInboundProvider().normalize(json.loads(raw))
    except Exception as exc:raise HTTPException(400,'Invalid inbound email payload.') from exc
    if not normalized['to'] or not normalized['from'] or len(normalized['from'])>254 or not normalized['message_id'] or len(normalized['message_id'])>200 or not isinstance(normalized['attachments'],list) or len(normalized['attachments'])>5 or any(not isinstance(item,dict) for item in normalized['attachments']):raise HTTPException(422,'The inbound email is missing required fields or has too many attachments.')
    address=db.scalar(select(InboundEmailAddress).where(InboundEmailAddress.address==normalized['to'],InboundEmailAddress.active.is_(True)))
    if not address or not sender_is_allowed(normalized['from'],normalized['sender_verified'],address.allowed_senders or []):return {'accepted':True,'queued':False}
    total=0
    for item in normalized['attachments']:
        try:data=base64.b64decode(item.get('content_base64',''),validate=True)
        except Exception as exc:raise HTTPException(422,'An attachment is not valid base64 data.') from exc
        total+=len(data)
        if total>max_upload_mb()*1_000_000:raise HTTPException(413,f'Email attachments exceed the {max_upload_mb()} MB total limit.')
    existing=db.scalar(select(InboundEmailMessage.id).where(InboundEmailMessage.provider_message_id==normalized['message_id']))
    if existing:return {'accepted':True,'queued':False,'duplicate':True}
    row=InboundEmailMessage(address_id=address.id,provider_message_id=normalized['message_id'],sender=normalized['from'],sender_verified=True,subject=normalized['subject'],attachments=normalized['attachments'],status='queued')
    db.add(row)
    try:db.flush()
    except IntegrityError:
        db.rollback();return {'accepted':True,'queued':False,'duplicate':True}
    db.add(Job(type='process_inbound_email',payload={'message_id':str(row.id)},max_attempts=4));db.commit()
    return {'accepted':True,'queued':True}

@router.get('/documents/{document_id}/suggestion')
def get_document_suggestion(document_id:UUID,user:User=Depends(current_user),db:Session=Depends(get_db)):
    document=db.get(Document,document_id);folder=db.get(KnowledgeBase,document.knowledge_base_id) if document else None
    if not document or not folder or not can(user,'read',document,db):raise HTTPException(404,'Document not found.')
    row=db.scalar(select(DocumentSuggestion).where(DocumentSuggestion.document_id==document.id))
    if not row:return {'suggestion':None}
    target=db.get(KnowledgeBase,row.target_knowledge_base_id) if row.target_knowledge_base_id else None
    return {'suggestion':{'id':row.id,'type':row.suggested_type,'folder_id':target.id if target else None,'folder_name':target.name if target else None,'confidence':row.confidence,'reason':row.reason,'status':row.status}}

@router.get('/suggestions')
def list_document_suggestions(user:User=Depends(current_user),db:Session=Depends(get_db)):
    from app.models.entities import OrganizationMember
    orgs=select(OrganizationMember.organization_id).where(OrganizationMember.user_id==user.id)
    rows=db.execute(select(DocumentSuggestion,Document,KnowledgeBase).join(Document,Document.id==DocumentSuggestion.document_id).join(KnowledgeBase,KnowledgeBase.id==Document.knowledge_base_id).where(DocumentSuggestion.status=='suggested',((KnowledgeBase.user_id==user.id)|(KnowledgeBase.organization_id.in_(orgs)))).order_by(DocumentSuggestion.created_at.desc()).limit(100)).all()
    return [{'id':suggestion.id,'document_id':document.id,'filename':document.original_filename,'type':suggestion.suggested_type,'folder_id':suggestion.target_knowledge_base_id,'folder_name':db.get(KnowledgeBase,suggestion.target_knowledge_base_id).name if suggestion.target_knowledge_base_id and db.get(KnowledgeBase,suggestion.target_knowledge_base_id) else None,'confidence':suggestion.confidence,'reason':suggestion.reason} for suggestion,document,folder in rows if can(user,'manage_folders',folder,db) or document.uploaded_by_user_id==user.id]

@router.post('/documents/{document_id}/suggestion/accept')
def accept_document_suggestion(document_id:UUID,data:SuggestionAccept,user:User=Depends(current_user),db:Session=Depends(get_db)):
    document=db.get(Document,document_id);source=db.get(KnowledgeBase,document.knowledge_base_id) if document else None
    row=db.scalar(select(DocumentSuggestion).where(DocumentSuggestion.document_id==document_id))
    if not document or not source or not row or not (can(user,'manage_folders',source,db) or document.uploaded_by_user_id==user.id):raise HTTPException(404,'Suggestion not found or access denied.')
    target=db.get(KnowledgeBase,data.knowledge_base_id) if data.knowledge_base_id else db.get(KnowledgeBase,row.target_knowledge_base_id)
    if target and (target.organization_id!=source.organization_id or not can(user,'upload',target,db)):raise HTTPException(422,'Choose a folder you can upload to in the same workspace.')
    if target:document.knowledge_base_id=target.id;row.target_knowledge_base_id=target.id
    row.status='accepted';row.reviewed_at=datetime.now(timezone.utc);db.commit()
    return {'status':row.status,'folder_id':target.id if target else source.id}

@router.post('/documents/{document_id}/suggestion/decline')
def decline_document_suggestion(document_id:UUID,user:User=Depends(current_user),db:Session=Depends(get_db)):
    document=db.get(Document,document_id);folder=db.get(KnowledgeBase,document.knowledge_base_id) if document else None
    row=db.scalar(select(DocumentSuggestion).where(DocumentSuggestion.document_id==document_id))
    if not document or not folder or not row or not (can(user,'manage_folders',folder,db) or document.uploaded_by_user_id==user.id):raise HTTPException(404,'Suggestion not found or access denied.')
    row.status='dismissed';row.reviewed_at=datetime.now(timezone.utc);db.commit();return {'status':row.status}

@router.post('/folders/{folder_id}/auto-file')
def set_auto_file(folder_id:UUID,enabled:bool,user:User=Depends(current_user),db:Session=Depends(get_db)):
    folder=db.get(KnowledgeBase,folder_id)
    if not folder or folder.kind=='matter' or not can(user,'manage_folders',folder,db):raise HTTPException(404,'Folder not found or access denied.')
    folder.auto_file_enabled=enabled;db.commit();return {'folder_id':folder.id,'auto_file_enabled':folder.auto_file_enabled}

@router.get('/organizations/{organization_id}/usage')
def organization_usage(organization_id:UUID,user:User=Depends(current_user),db:Session=Depends(get_db)):
    org=db.get(Organization,organization_id)
    if not org or not can(user,'read',org,db):raise HTTPException(404,'Workspace not found.')
    from zoneinfo import ZoneInfo
    now=datetime.now(ZoneInfo('Africa/Nairobi'))
    start=now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    end=(start.replace(day=28)+timedelta(days=4)).replace(day=1)
    start_utc=start.astimezone(timezone.utc);end_utc=end.astimezone(timezone.utc)
    members=select(OrganizationMember.user_id).where(OrganizationMember.organization_id==org.id)
    folders=select(KnowledgeBase.id).where(KnowledgeBase.organization_id==org.id)
    from app.models.entities import Conversation
    documents=db.scalar(select(func.count(Document.id)).where(Document.knowledge_base_id.in_(folders),Document.created_at>=start_utc,Document.created_at<end_utc)) or 0
    questions=db.scalar(select(func.count(Message.id)).join(Conversation,Message.conversation_id==Conversation.id).where(Conversation.knowledge_base_id.in_(folders),Message.role=='user',Message.created_at>=start_utc,Message.created_at<end_utc)) or 0
    ocr_pages=db.scalar(select(func.coalesce(func.sum(Document.page_count),0)).where(Document.knowledge_base_id.in_(folders),Document.ocr_used.is_(True),Document.processed_at>=start_utc,Document.processed_at<end_utc)) or 0
    messages=db.scalar(select(func.coalesce(func.sum(MessageUsage.units),0)).where(MessageUsage.user_id.in_(members),MessageUsage.created_at>=start_utc,MessageUsage.created_at<end_utc)) or 0
    values={'documents':int(documents),'questions':int(questions),'ocr_pages':int(ocr_pages),'messages':int(messages)}
    limits={'documents':org.documents_monthly_limit,'questions':org.questions_monthly_limit,'ocr_pages':org.ocr_pages_monthly_limit,'messages':org.messages_monthly_limit}
    return {'month':start.date().isoformat(),'usage':values,'limits':limits,'warnings':{key:(value>=limits[key]*.8 if limits[key] else False) for key,value in values.items()}}

@router.put('/organizations/{organization_id}/usage-limits')
def set_organization_usage_limits(organization_id:UUID,data:UsageLimits,user:User=Depends(current_user),db:Session=Depends(get_db)):
    org=db.get(Organization,organization_id)
    if not org or not can(user,'manage_billing',org,db):raise HTTPException(404,'Workspace not found or billing access denied.')
    org.documents_monthly_limit=data.documents;org.questions_monthly_limit=data.questions;org.ocr_pages_monthly_limit=data.ocr_pages;org.messages_monthly_limit=data.messages
    db.commit();return {'organization_id':org.id,'limits':{'documents':org.documents_monthly_limit,'questions':org.questions_monthly_limit,'ocr_pages':org.ocr_pages_monthly_limit,'messages':org.messages_monthly_limit}}


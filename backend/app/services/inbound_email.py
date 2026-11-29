"""Provider-neutral inbound-email normalization, sender checks and attachment intake."""
from __future__ import annotations
from typing import Protocol
import base64, hashlib, hmac, os, socket, struct
from email.message import EmailMessage
import smtplib, ssl
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.entities import InboundEmailAddress, InboundEmailMessage, Document, Job, KnowledgeBase, User, OrganizationMember
from app.services.file_validation import validate_upload
from app.services.storage import store_file
from app.services.storage import delete_file
from app.services.job_queue import enqueue_index_document
from app.services.permissions import can

class InboundEmailProvider(Protocol):
    """Adapters convert provider payloads into this normalized message shape."""
    def normalize(self,payload:dict)->dict: ...

class NormalizedInboundProvider:
    def normalize(self,payload:dict)->dict:
        return {'to':str(payload.get('to','')).strip().lower(),'from':str(payload.get('from','')).strip().lower(),
            'message_id':str(payload.get('message_id','')).strip(),'subject':str(payload.get('subject',''))[:500],
            'attachments':payload.get('attachments',[]),'sender_verified':payload.get('sender_verified') is True}

def sender_is_allowed(sender:str,sender_verified:bool,allowlist:list[str])->bool:
    return bool(sender_verified and sender.strip().lower() in {value.strip().lower() for value in allowlist})

def verify_inbound_signature(secret:str,raw:bytes,signature:str)->bool:
    expected=hmac.new(secret.encode(),raw,hashlib.sha256).hexdigest()
    provided=signature.removeprefix('sha256=').strip()
    return bool(secret and provided and hmac.compare_digest(expected,provided))

def _scan(data:bytes)->str:
    host=os.getenv('CLAMAV_HOST','').strip()
    if not host:return 'not_configured'
    port=int(os.getenv('CLAMAV_PORT','3310'))
    with socket.create_connection((host,port),timeout=8) as client:
        client.sendall(b'zINSTREAM\0')
        for offset in range(0,len(data),65536):
            part=data[offset:offset+65536];client.sendall(struct.pack('!I',len(part))+part)
        client.sendall(struct.pack('!I',0));result=client.recv(4096).decode('utf-8','replace')
    if 'FOUND' in result:raise ValueError('An attachment was blocked by the virus scanner.')
    if 'OK' not in result:raise RuntimeError('The virus scanner did not return a clean result.')
    return 'clean'

def _ack(sender:str,subject:str,body:str,message_id:str):
    host=os.getenv('SMTP_HOST','').strip()
    if not host: raise RuntimeError('Inbound email acknowledgements require SMTP_HOST to be configured.')
    message=EmailMessage();message['Subject']=subject;message['From']=os.getenv('SMTP_FROM',os.getenv('SMTP_USER',''));message['To']=sender
    message['Message-ID']=f'<inbound-{message_id}@documind.local>';message.set_content(body)
    with smtplib.SMTP(host,int(os.getenv('SMTP_PORT','587')),timeout=15) as client:
        if os.getenv('SMTP_STARTTLS','true').lower() in {'1','true','yes'}:client.starttls(context=ssl.create_default_context())
        user=os.getenv('SMTP_USER','')
        if user:client.login(user,os.getenv('SMTP_PASSWORD',''))
        client.send_message(message)

def process_inbound_email(db:Session,message_id:UUID):
    from app.core.config import max_upload_mb
    row=db.get(InboundEmailMessage,message_id)
    if not row or row.status=='done':return
    address=db.get(InboundEmailAddress,row.address_id)
    folder=db.get(KnowledgeBase,address.knowledge_base_id) if address else None
    if not address or not address.active or not sender_is_allowed(row.sender,row.sender_verified,address.allowed_senders or []) or not folder:
        row.status='rejected';row.error='Sender is not authorized for this private inbox.';db.commit();return
    user=db.get(User,address.user_id) if address.user_id else db.scalar(select(User).where(User.email==row.sender,User.is_verified.is_(True)))
    if address.organization_id and user:
        active_member=db.scalar(select(OrganizationMember.id).where(OrganizationMember.organization_id==address.organization_id,OrganizationMember.user_id==user.id))
        if not active_member:user=None
    if not user or not can(user,'upload',folder,db):
        row.status='rejected';row.error='The default folder is no longer accessible.';db.commit();return
    created=[];stored_files=[]
    try:
        attachments=row.attachments or []
        if not attachments:raise ValueError('The email had no supported attachments.')
        if len(attachments)>5:raise ValueError('An email can include at most five attachments.')
        from app.services.entitlements import enforce_limit, check_concurrent_jobs
        total_bytes=sum(len(base64.b64decode(item.get('content_base64',''),validate=True)) for item in attachments)
        enforce_limit(db,user,'documents',knowledge_base=folder,amount=len(attachments))
        enforce_limit(db,user,'storage_mb',knowledge_base=folder,amount=total_bytes)
        for attachment in attachments:
            data=base64.b64decode(attachment.get('content_base64',''),validate=True)
            check_concurrent_jobs(db,user,knowledge_base=folder)
            if len(data)>max_upload_mb()*1_000_000:raise ValueError(f'An attachment exceeds the {max_upload_mb()} MB upload limit.')
            verdict=_scan(data)
            filename=str(attachment.get('filename') or 'email-attachment.pdf')[:255]
            name,mime=validate_upload(filename,data,max_upload_mb())
            stored=store_file(name,data)
            stored_files.append((stored['public_id'],stored['resource_type']))
            document=Document(knowledge_base_id=folder.id,uploaded_by_user_id=user.id,original_filename=name,content_type=mime,file_size_bytes=len(data),cloudinary_public_id=stored['public_id'],cloudinary_resource_type=stored['resource_type'],storage_url=stored['url'],status='pending',progress_stage='uploading',chunk_count=0)
            db.add(document);db.flush();enqueue_index_document(db,document.id);created.append(document.id)
        row.status='done';row.error=None;row.attachments=[]
        db.add(Job(type='send_inbound_email_ack',payload={'message_id':str(row.id),'attachment_count':len(created),'virus_scan':'clean' if os.getenv('CLAMAV_HOST') else 'not configured'},max_attempts=5))
        db.commit()
    except Exception as exc:
        db.rollback()
        for public_id,resource_type in stored_files:
            try:delete_file(public_id,resource_type)
            except Exception:pass
        row=db.get(InboundEmailMessage,message_id);row.status='failed';row.error='Email attachment processing failed. Please retry or contact support.';db.commit();raise

def send_inbound_email_ack(db:Session,message_id:UUID,attachment_count:int,virus_scan:str):
    row=db.get(InboundEmailMessage,message_id)
    if not row or row.status!='done':return
    _ack(row.sender,'We received your DocuMind upload',f'We received your email and queued {attachment_count} attachment(s) for indexing. You can review them in your selected folder. Virus scan: {virus_scan}.',str(row.id))

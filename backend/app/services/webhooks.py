"""Signed outbound webhooks with durable, retryable delivery records."""
from datetime import datetime, timezone, timedelta
import hashlib, hmac, socket, ipaddress, json
from urllib.parse import urlparse
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.entities import Job, WebhookDelivery, WebhookEndpoint

EVENTS={'document.ready','event.created','reminder.sent'}

def webhook_retry_seconds(attempt:int)->int:
    return min(30*(2**max(attempt-1,0)),21600)

def api_key_digest(raw_key:str)->str:
    return hashlib.sha256(raw_key.encode()).hexdigest()

def sign_webhook_payload(secret:str,timestamp:str,body:bytes)->str:
    return hmac.new(secret.encode(),timestamp.encode()+b'.'+body,hashlib.sha256).hexdigest()

def validate_webhook_url(value:str)->str:
    parsed=urlparse(value.strip())
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Webhook URL must use HTTPS and must not contain credentials.')
    host=parsed.hostname.lower().rstrip('.')
    try: addresses=[ipaddress.ip_address(host)]
    except ValueError:
        try: addresses=[ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)]
        except OSError as exc: raise ValueError('Webhook host did not resolve.') from exc
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError('Webhook URLs cannot target local or private network addresses.')
    return value.strip()

def emit_webhook(db:Session,event_type:str,payload:dict,user_id=None,organization_id=None):
    if event_type not in EVENTS:return 0
    query=select(WebhookEndpoint).where(WebhookEndpoint.active.is_(True),WebhookEndpoint.events.contains([event_type]))
    if organization_id:
        from app.models.entities import OrganizationMember
        organization_hooks=select(WebhookEndpoint).join(OrganizationMember,OrganizationMember.organization_id==WebhookEndpoint.organization_id).where(
            WebhookEndpoint.active.is_(True),WebhookEndpoint.events.contains([event_type]),WebhookEndpoint.organization_id==organization_id,
            OrganizationMember.user_id==WebhookEndpoint.user_id,OrganizationMember.role.in_(['owner','admin']))
        personal_hooks=query.where(WebhookEndpoint.organization_id.is_(None),WebhookEndpoint.user_id==user_id)
        endpoints=list(db.scalars(organization_hooks).all())+list(db.scalars(personal_hooks).all())
    else:query=query.where(WebhookEndpoint.user_id==user_id,WebhookEndpoint.organization_id.is_(None))
    count=0
    for endpoint in (endpoints if organization_id else db.scalars(query).all()):
        row=WebhookDelivery(endpoint_id=endpoint.id,event_type=event_type,payload=payload,status='queued')
        db.add(row);db.flush();db.add(Job(type='deliver_webhook',payload={'delivery_id':str(row.id)},max_attempts=8));count+=1
    return count

def deliver_webhook(db:Session,delivery_id):
    row=db.get(WebhookDelivery,delivery_id)
    if not row:return
    endpoint=db.get(WebhookEndpoint,row.endpoint_id)
    if not endpoint or not endpoint.active:row.status='cancelled';db.commit();return
    timestamp=str(int(datetime.now(timezone.utc).timestamp()))
    body=json.dumps({'id':str(row.id),'type':row.event_type,'created_at':row.created_at.isoformat(),'data':row.payload},separators=(',',':')).encode()
    signature=sign_webhook_payload(endpoint.secret,timestamp,body)
    row.attempts+=1
    try:
        url=validate_webhook_url(endpoint.url)
        response=httpx.post(url,content=body,headers={'Content-Type':'application/json','X-DocuMind-Event':row.event_type,'X-DocuMind-Delivery':str(row.id),'X-DocuMind-Timestamp':timestamp,'X-DocuMind-Signature':'sha256='+signature},timeout=httpx.Timeout(12,connect=5),follow_redirects=False)
        row.http_status=response.status_code
        if 200<=response.status_code<300:
            row.status='delivered';row.delivered_at=datetime.now(timezone.utc);row.last_error=None;db.commit();return
        raise RuntimeError('Webhook target returned HTTP '+str(response.status_code))
    except Exception as exc:
        row.last_error='Webhook delivery failed. Check the endpoint and retry.'
        if row.attempts>=8:row.status='failed';row.next_attempt_at=None
        else:row.status='queued';row.next_attempt_at=datetime.now(timezone.utc)+timedelta(seconds=webhook_retry_seconds(row.attempts))
        db.commit()
        if row.status=='queued':raise RuntimeError(row.last_error)

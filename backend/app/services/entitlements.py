"""Central plan lookup and quota enforcement for paid and free accounts."""
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session
from app.models.entities import (Document, KnowledgeBase, OrganizationMember,
    SchoolStudentRoster, Subscription, SubscriptionPlan, UsageEvent, User)

FREE = {
    'limits': {'documents': 10, 'storage_mb': 250, 'questions': 100, 'ocr_pages': 100,
        'whatsapp_messages': 0, 'seats': 1, 'teacher_seats': 0, 'student_seats': 0,
        'concurrent_jobs': 1, 'requests_per_minute': 10, 'language_pages': 0},
    'features': {'library': True, 'kra_reader': False, 'tender_checker': False,
        'cbc_planner': False, 'exam_generator': False, 'contract_review': False, 'language_tools': False},
}

def grace_deadline(expires_at):
    return expires_at+timedelta(days=3)

def _organization_id(resource):
    if resource is None:return None
    return getattr(resource,'organization_id',None) or (getattr(resource,'id',None) if resource.__class__.__name__=='Organization' else None)

def resolve_plan(db: Session, user_id, organization_id=None):
    now = datetime.now(timezone.utc)
    query = select(Subscription, SubscriptionPlan).join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id).where(
        Subscription.status.in_(['active','grace']), Subscription.starts_at <= now,
        (Subscription.expires_at > now) | (Subscription.grace_until > now))
    if organization_id:
        query = query.where(Subscription.organization_id == organization_id)
    else:
        query = query.where(Subscription.user_id == user_id, Subscription.organization_id.is_(None))
    row = db.execute(query.order_by(Subscription.expires_at.desc()).limit(1)).first()
    if row:
        subscription, plan = row
        return plan, subscription, (plan.entitlements or FREE)
    if organization_id:
        return None, None, FREE
    return None, None, FREE

def entitlement_context(db: Session, user, knowledge_base=None):
    org_id = _organization_id(knowledge_base)
    if org_id:
        return resolve_plan(db, user.id, org_id)
    return resolve_plan(db, user.id)

def require_feature(db: Session, user, feature: str, knowledge_base=None):
    _plan, _subscription, entitlements = entitlement_context(db, user, knowledge_base)
    if user.is_superuser:return entitlements
    assert_write_access(db,user,knowledge_base)
    if not feature_included(entitlements,feature):
        raise HTTPException(402, f'This feature is not included in your plan. Upgrade your plan to use {feature.replace("_", " ")}.')
    return entitlements

def feature_included(entitlements,feature):
    return entitlements.get('features',{}).get(feature,False) is True

def _usage(db: Session, user, organization_id, metric, since):
    return int(db.scalar(select(func.coalesce(func.sum(UsageEvent.quantity), 0)).where(
        UsageEvent.event_type == metric, UsageEvent.created_at >= since,
        UsageEvent.user_id == user.id if organization_id is None else UsageEvent.organization_id == organization_id)) or 0)

def enforce_limit(db: Session, user, metric: str, *, knowledge_base=None, amount=1):
    """Reject a costly operation before work starts, with a direct upgrade path."""
    plan, subscription, entitlements = entitlement_context(db, user, knowledge_base)
    if user.is_superuser:
        return entitlements
    assert_write_access(db,user,knowledge_base)
    limits = entitlements.get('limits', {})
    limit = limits.get(metric)
    if limit is None:
        return entitlements
    organization_id = _organization_id(knowledge_base)
    now = datetime.now(timezone.utc)
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if metric == 'seats' and organization_id:
        current=int(db.scalar(select(func.count(OrganizationMember.id)).where(OrganizationMember.organization_id==organization_id)) or 0)
    elif metric == 'student_seats' and organization_id:
        current=int(db.scalar(select(func.count(SchoolStudentRoster.id)).where(SchoolStudentRoster.organization_id==organization_id,SchoolStudentRoster.status.in_(['active','invited']))) or 0)
    elif metric == 'teacher_seats' and organization_id:
        members=int(db.scalar(select(func.count(OrganizationMember.id)).where(OrganizationMember.organization_id==organization_id)) or 0)
        students=int(db.scalar(select(func.count(SchoolStudentRoster.id)).where(SchoolStudentRoster.organization_id==organization_id,SchoolStudentRoster.status=='active')) or 0)
        current=max(0,members-students)
    elif metric == 'documents':
        q = select(func.count(Document.id)).join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        q = q.where(Document.created_at >= month)
        q = q.where(KnowledgeBase.organization_id == organization_id) if organization_id else q.where(KnowledgeBase.user_id == user.id)
        current = int(db.scalar(q) or 0)
    elif metric == 'storage_mb':
        q = select(func.coalesce(func.sum(Document.file_size_bytes), 0)).join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        q = q.where(KnowledgeBase.organization_id == organization_id) if organization_id else q.where(KnowledgeBase.user_id == user.id)
        current_bytes=int(db.scalar(q) or 0)
        current=(current_bytes+999_999)//1_000_000
        amount=max(1,(int(amount)+999_999)//1_000_000)
    else:
        current = _usage(db, user, organization_id, metric, month)
    assert_within_limit(metric, current, amount, int(limit))
    if subscription and subscription.grace_until and subscription.grace_until > now:
        raise HTTPException(423, 'Your subscription is in its payment grace period. You can view and export existing data; renew your plan to upload or chat.')
    return entitlements

def assert_within_limit(metric: str, current: int, amount: int, limit: int):
    if current + amount > limit:
        label = metric.replace('_', ' ')
        raise HTTPException(402, f'Your plan limit of {limit} {label} has been reached. Upgrade your plan to continue.')

def record_usage(db: Session, user, event_type: str, quantity=1, estimated_cost_kes=0.0, *, knowledge_base=None, details=None):
    db.add(UsageEvent(user_id=user.id if user else None,
        organization_id=knowledge_base.organization_id if knowledge_base else None,
        event_type=event_type, quantity=max(0, int(quantity)),
        estimated_cost_kes=max(0.0, float(estimated_cost_kes)), details=details or {}))

def record_ai_estimate(db:Session,user,inputs,output,*,knowledge_base=None,model=None,count_request=True):
    import os, json
    input_chars=len(inputs) if isinstance(inputs,str) else len(json.dumps(inputs,ensure_ascii=False,default=str))
    output_chars=len(output) if isinstance(output,str) else len(json.dumps(output,ensure_ascii=False,default=str))
    tokens=max(1,(input_chars+output_chars)//4)
    per_thousand=float(os.getenv('DEEPSEEK_COST_PER_1K_TOKENS_KES','0.10'))
    if count_request:record_usage(db,user,'questions',1,knowledge_base=knowledge_base)
    record_usage(db,user,'deepseek_tokens',tokens,estimated_cost_kes=tokens*per_thousand/1000,
        knowledge_base=knowledge_base,details={'estimated':True,'model':model or 'configured'})

def check_concurrent_jobs(db: Session, user, knowledge_base=None):
    from app.models.entities import Job
    _plan, _subscription, entitlements = entitlement_context(db, user, knowledge_base)
    maximum = int(entitlements.get('limits', {}).get('concurrent_jobs', 1))
    document_query=select(cast(Document.id, String)).join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
    if knowledge_base and knowledge_base.organization_id:
        owned_documents=document_query.where(KnowledgeBase.organization_id==knowledge_base.organization_id)
    else:
        owned_documents=document_query.where(KnowledgeBase.user_id==user.id)
    active = db.scalar(select(func.count(Job.id)).where(Job.type == 'index_document', Job.status.in_(['queued','running']),
        Job.payload['document_id'].astext.in_(owned_documents))) or 0
    if active >= maximum:
        raise HTTPException(429, 'Your plan has reached its concurrent processing limit. Wait for a document to finish or upgrade your plan.')

def apply_subscription_expiry(db: Session, now=None):
    """Move expired subscriptions into a short, read-only grace period, then expire them."""
    from email.message import EmailMessage
    import os, smtplib, ssl
    now=now or datetime.now(timezone.utc)
    subscriptions=db.scalars(select(Subscription).where(Subscription.status.in_(['active','grace'])).with_for_update()).all()
    changed=0
    for subscription in subscriptions:
        if not subscription.expires_at:continue
        if subscription.status=='active' and subscription.expires_at<=now:
            subscription.status='grace';subscription.grace_until=grace_deadline(subscription.expires_at);changed+=1
        if subscription.status=='grace' and subscription.grace_until and subscription.grace_until<=now:
            subscription.status='expired';changed+=1
        if subscription.status=='active' and subscription.expires_at<=now+timedelta(days=3):
            marker=f'expiry-reminder:{subscription.id}:{subscription.expires_at.date()}'
            exists=db.scalar(select(UsageEvent.id).where(UsageEvent.event_type=='subscription_reminder',UsageEvent.details['marker'].astext==marker).limit(1))
            if not exists:
                member=db.get(User,subscription.user_id)
                host=os.getenv('SMTP_HOST','').strip()
                if member and host:
                    try:
                        message=EmailMessage();message['Subject']='Your DocuMind plan is expiring soon';message['From']=os.getenv('SMTP_FROM',os.getenv('SMTP_USER',''));message['To']=member.email
                        message.set_content('Your DocuMind subscription expires soon. Renew in Billing to keep uploads and chat available. You can still export your data during the three-day grace period.')
                        with smtplib.SMTP(host,int(os.getenv('SMTP_PORT','587')),timeout=15) as client:
                            if os.getenv('SMTP_STARTTLS','true').lower() in {'1','true','yes'}:client.starttls(context=ssl.create_default_context())
                            if os.getenv('SMTP_USER',''):client.login(os.getenv('SMTP_USER',''),os.getenv('SMTP_PASSWORD',''))
                            client.send_message(message)
                    except Exception:pass
                db.add(UsageEvent(user_id=subscription.user_id,organization_id=subscription.organization_id,event_type='subscription_reminder',quantity=1,details={'marker':marker}))
    db.commit()
    return changed

def assert_write_access(db:Session,user,knowledge_base=None):
    now=datetime.now(timezone.utc)
    organization_id=_organization_id(knowledge_base)
    query=select(Subscription).where(Subscription.status.in_(['active','grace','expired']))
    if organization_id:
        query=query.where(Subscription.organization_id==organization_id)
    else:
        from app.models.entities import OrganizationMember
        member_orgs=select(OrganizationMember.organization_id).where(OrganizationMember.user_id==user.id)
        query=query.where(or_((Subscription.user_id==user.id)&Subscription.organization_id.is_(None),Subscription.organization_id.in_(member_orgs)))
    subscription=db.scalar(query.order_by(Subscription.expires_at.desc()).limit(1))
    if not subscription or not subscription.expires_at:return
    grace_until=subscription.grace_until or grace_deadline(subscription.expires_at)
    if subscription.status=='expired':
        raise HTTPException(402,'Your subscription has expired. Renew your plan to upload or chat; existing data remains available for export.')
    if subscription.expires_at<=now and grace_until>now:
        raise HTTPException(423,'Your subscription is in its three-day grace period. You can read and export existing data; renew to upload or chat.')
    if grace_until<=now:
        raise HTTPException(402,'Your subscription has expired. Renew your plan to upload or chat; existing data remains available for export.')

"""Member plan listings, monthly M-Pesa checkout, and payment callbacks."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import logging
import secrets
from zoneinfo import ZoneInfo
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.api.dependencies import current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models.entities import MpesaPayment, PaymentRecoveryRequest, SchoolStudentRoster, Subscription, SubscriptionPlan, User
from app.models.entities import Organization, OrganizationMember
from app.services.permissions import can
from app.schemas.billing import BillingStatus, CheckoutRequest, CheckoutResponse, PaymentRecoveryCreate, PaymentRecoveryView, PaymentView, PlanResponse, SubscriptionView
from app.services.mpesa import initiate_stk_push, mpesa_ready, normalize_phone

router = APIRouter(tags=['Billing'])
logger = logging.getLogger('documind.billing')

def _subscription_view(db: Session, subscription: Subscription) -> SubscriptionView:
    plan = db.get(SubscriptionPlan, subscription.plan_id)
    return SubscriptionView(id=subscription.id, plan_id=subscription.plan_id,
        plan_name=plan.name if plan else 'Subscription plan', status=subscription.status,
        starts_at=subscription.starts_at, expires_at=subscription.expires_at,
        grace_until=subscription.grace_until,
        created_at=subscription.created_at)

@router.get('/billing/plans', response_model=list[PlanResponse])
def plans(db: Session=Depends(get_db)):
    return list(db.scalars(select(SubscriptionPlan).where(SubscriptionPlan.is_active.is_(True)).order_by(SubscriptionPlan.price_kes)).all())

@router.get('/billing/me', response_model=BillingStatus)
def my_billing(user: User=Depends(current_user), db: Session=Depends(get_db)):
    now = datetime.now(timezone.utc)
    expired = db.scalars(select(Subscription).where(
        Subscription.user_id == user.id, Subscription.organization_id.is_(None), Subscription.status == 'active',
        Subscription.expires_at <= now,
    )).all()
    for item in expired:
        item.status = 'grace'
        item.grace_until = (item.expires_at or now) + timedelta(days=3)
    past_grace=db.scalars(select(Subscription).where(Subscription.user_id==user.id,Subscription.organization_id.is_(None),Subscription.status=='grace',Subscription.grace_until<=now)).all()
    for item in past_grace:item.status='expired'
    if expired or past_grace:
        db.commit()
    subscription = db.scalar(select(Subscription).where(
        Subscription.user_id == user.id, Subscription.organization_id.is_(None),
        ((Subscription.status == 'active') & (Subscription.expires_at > now)) | ((Subscription.status == 'grace') & (Subscription.grace_until > now)),
    ).order_by(Subscription.expires_at.desc()))
    if subscription is None:
        subscription = db.scalar(select(Subscription).where(
            Subscription.user_id == user.id, Subscription.organization_id.is_(None), Subscription.status == 'pending',
        ).order_by(Subscription.created_at.desc()))
    payments = db.scalars(select(MpesaPayment).where(MpesaPayment.user_id == user.id)
        .order_by(MpesaPayment.created_at.desc()).limit(20)).all()
    return BillingStatus(
        subscription=_subscription_view(db, subscription) if subscription else None,
        payments=[PaymentView.model_validate(payment) for payment in payments],
        mpesa_ready=mpesa_ready(),
    )

@router.get('/billing/payments/{payment_id}/receipt.pdf')
def mpesa_receipt_pdf(payment_id:UUID,user:User=Depends(current_user),db:Session=Depends(get_db)):
    payment=db.get(MpesaPayment,payment_id)
    if not payment or payment.status!='paid':raise HTTPException(404,'Confirmed payment receipt not found.')
    if payment.user_id!=user.id:
        subscription=db.get(Subscription,payment.subscription_id)
        organization=db.get(Organization,subscription.organization_id) if subscription and subscription.organization_id else None
        if not organization or not can(user,'manage_billing',organization,db):raise HTTPException(404,'Confirmed payment receipt not found.')
    subscription=db.get(Subscription,payment.subscription_id);plan=db.get(SubscriptionPlan,subscription.plan_id) if subscription else None
    lines=[f'DocuMind AI M-Pesa receipt {payment.mpesa_receipt or payment.id}',f'Amount paid: KES {payment.amount_kes:,}',f'Payment receipt: {payment.mpesa_receipt or "Not supplied"}',f'Phone: {payment.phone_number}',f'Plan: {plan.name if plan else "Subscription"}',f'Date: {payment.updated_at:%Y-%m-%d %H:%M UTC}']
    def escape(value):
        value=' '.join(str(value).splitlines())
        value=''.join(char for char in value if ord(char)>=32 and ord(char)!=127)
        return value.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
    stream='BT /F1 12 Tf 54 760 Td '+' '.join(f'({escape(line)}) Tj 0 -24 Td' for line in lines)+' ET'
    objects=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>','<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',f'<< /Length {len(stream.encode("latin-1", "replace"))} >>\nstream\n{stream}\nendstream']
    body='%PDF-1.4\n';offsets=[0]
    for index,obj in enumerate(objects,1):offsets.append(len(body.encode('latin-1','replace')));body+=f'{index} 0 obj\n{obj}\nendobj\n'
    xref=len(body.encode('latin-1','replace'));body+=f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'+''.join(f'{offset:010d} 00000 n \n' for offset in offsets[1:])+f'trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'
    return Response(body.encode('latin-1','replace'),media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="DocuMind-{payment.mpesa_receipt or payment.id}.pdf"'})

@router.get('/billing/payment-recovery', response_model=list[PaymentRecoveryView])
def my_payment_recovery_requests(user: User=Depends(current_user), db: Session=Depends(get_db)):
    return list(db.scalars(
        select(PaymentRecoveryRequest)
        .where(PaymentRecoveryRequest.user_id == user.id)
        .order_by(PaymentRecoveryRequest.created_at.desc())
        .limit(20)
    ).all())

@router.post('/billing/payment-recovery', response_model=PaymentRecoveryView, status_code=201)
def create_payment_recovery_request(data: PaymentRecoveryCreate, user: User=Depends(current_user), db: Session=Depends(get_db)):
    # Lock the member row to prevent two simultaneous requests both passing the pending check.
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    pending = db.scalar(select(PaymentRecoveryRequest.id).where(
        PaymentRecoveryRequest.user_id == user.id,
        PaymentRecoveryRequest.status == 'pending',
    ).limit(1))
    if pending:
        raise HTTPException(409, 'You already have a payment recovery request waiting for review.')
    paid_at = data.paid_at
    if paid_at.tzinfo is None:
        paid_at = paid_at.replace(tzinfo=ZoneInfo('Africa/Nairobi'))
    paid_at = paid_at.astimezone(timezone.utc)
    if paid_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise HTTPException(422, 'Payment time cannot be in the future.')
    payment_message = data.mpesa_message.strip()
    if len(payment_message) < 5:
        raise HTTPException(422, 'Paste the M-Pesa confirmation message or receipt so the administrator can review it.')
    request_record = PaymentRecoveryRequest(
        user_id=user.id,
        phone_number=normalize_phone(data.phone_number),
        paid_at=paid_at,
        mpesa_message=payment_message,
        status='pending',
    )
    db.add(request_record)
    db.commit()
    db.refresh(request_record)
    return request_record

@router.post('/billing/checkout', response_model=CheckoutResponse, status_code=202)
async def checkout(data: CheckoutRequest, user: User=Depends(current_user), db: Session=Depends(get_db)):
    if data.organization_id:
        organization = db.get(Organization, data.organization_id)
        if not organization or not can(user, 'manage_billing', organization, db):
            raise HTTPException(404, 'Organization not found or you cannot manage its billing.')
        current_seats = db.scalar(select(func.count(OrganizationMember.id)).where(OrganizationMember.organization_id == organization.id)) or 0
        plan = db.scalar(select(SubscriptionPlan).where(
            SubscriptionPlan.id == data.plan_id, SubscriptionPlan.is_active.is_(True)))
        if not plan:
            raise HTTPException(404, 'Subscription plan not found')
        configured_limits=(plan.entitlements or {}).get('limits',{})
        if plan.plan_type in {'business','organization','law_firm','school'}:
            if plan.plan_type=='school':
                data.teacher_seat_limit=data.teacher_seat_limit if data.teacher_seat_limit is not None else configured_limits.get('teacher_seats')
                data.student_seat_limit=data.student_seat_limit if data.student_seat_limit is not None else configured_limits.get('student_seats')
                if 'teacher_seats' in configured_limits and data.teacher_seat_limit is not None and data.teacher_seat_limit>configured_limits['teacher_seats']:
                    raise HTTPException(422,'Requested teacher seats exceed this plan’s limit.')
                if 'student_seats' in configured_limits and data.student_seat_limit is not None and data.student_seat_limit>configured_limits['student_seats']:
                    raise HTTPException(422,'Requested student seats exceed this plan’s limit.')
            else:
                data.seat_limit=data.seat_limit if data.seat_limit is not None else configured_limits.get('seats')
                if 'seats' in configured_limits and data.seat_limit is not None and data.seat_limit>configured_limits['seats']:
                    raise HTTPException(422,'Requested seats exceed this plan’s limit.')
        if plan.plan_type == 'school' and organization.type != 'school':
            raise HTTPException(422, 'A School plan can only be purchased for a school workspace.')
        if plan.plan_type in {'organization','business','law_firm'} and organization.type == 'school':
            raise HTTPException(422, 'Choose a School plan for this workspace.')
        if plan.plan_type == 'school':
            if data.teacher_seat_limit is None or data.student_seat_limit is None:
                raise HTTPException(422, 'Enter both the teacher seat limit and student seat limit.')
            active_students = db.scalar(select(func.count(SchoolStudentRoster.id)).where(
                SchoolStudentRoster.organization_id == organization.id, SchoolStudentRoster.status == 'active')) or 0
            current_teachers = max(0, current_seats - active_students)
            if data.student_seat_limit < active_students or data.teacher_seat_limit < current_teachers:
                raise HTTPException(422, 'Teacher and student seat limits must cover all current school members.')
            data.seat_limit = data.teacher_seat_limit + data.student_seat_limit
        if data.seat_limit is None or data.seat_limit < current_seats:
            raise HTTPException(422, f'Seat limit must cover all current members ({current_seats}).')
        if plan.plan_type == 'school' and data.organization_id is None:
            raise HTTPException(422, 'A School plan must be purchased for a school workspace.')
    elif data.seat_limit is not None or data.teacher_seat_limit is not None or data.student_seat_limit is not None:
        raise HTTPException(422, 'Seat limits are only used for organization subscriptions.')
    plan = db.scalar(select(SubscriptionPlan).where(
        SubscriptionPlan.id == data.plan_id, SubscriptionPlan.is_active.is_(True)))
    if not plan:
        raise HTTPException(404, 'Subscription plan not found')
    if plan.plan_type == 'free' or plan.price_kes == 0:
        raise HTTPException(422, 'Free plans do not require M-Pesa checkout.')
    if plan.plan_type == 'school' and not data.organization_id:
        raise HTTPException(422, 'A School plan must be purchased for a school workspace.')
    if plan.plan_type in {'organization','business','law_firm'} and not data.organization_id:
        raise HTTPException(422, 'This plan must be purchased for an organization workspace.')
    if not mpesa_ready():
        raise HTTPException(503, 'M-Pesa payments are not configured yet.')
    recent_pending = db.scalar(select(MpesaPayment.id).where(
        MpesaPayment.user_id == user.id, MpesaPayment.status == 'pending',
        MpesaPayment.created_at > datetime.now(timezone.utc) - timedelta(minutes=2),
    ).limit(1))
    if recent_pending:
        raise HTTPException(409, 'An M-Pesa prompt is already pending. Complete or wait for that request before trying again.')
    phone = normalize_phone(data.phone_number)
    subscription = Subscription(user_id=user.id, organization_id=data.organization_id, seat_limit=data.seat_limit,
        teacher_seat_limit=data.teacher_seat_limit, student_seat_limit=data.student_seat_limit,
        plan_id=plan.id, status='pending')
    db.add(subscription)
    db.flush()
    payment = MpesaPayment(
        user_id=user.id, subscription_id=subscription.id, amount_kes=plan.price_kes,
        phone_number=phone, status='pending', callback_token=secrets.token_urlsafe(32),
    )
    db.add(payment)
    db.commit()
    settings = get_settings()
    callback_base = (settings.MPESA_CALLBACK_BASE_URL or settings.FRONTEND_ORIGIN).rstrip('/')
    callback_url = f'{callback_base}{settings.API_V1_PREFIX}/billing/mpesa/callback/{payment.callback_token}'
    try:
        provider_response = await initiate_stk_push(
            phone_number=phone, amount_kes=payment.amount_kes,
            callback_url=callback_url, account_reference=f'DM{str(payment.id)[:8]}',
        )
    except HTTPException as exc:
        payment.status = 'failed'
        payment.result_description = str(exc.detail)[:255]
        subscription.status = 'failed'
        db.commit()
        raise
    payment.checkout_request_id = provider_response['CheckoutRequestID']
    payment.merchant_request_id = provider_response.get('MerchantRequestID')
    db.commit()
    return CheckoutResponse(payment_id=payment.id, subscription_id=subscription.id,
        status='pending', customer_message=provider_response.get('CustomerMessage', 'Check your phone and approve the M-Pesa prompt.'))

@router.post('/billing/mpesa/callback/{callback_token}')
async def mpesa_callback(callback_token: str, request: Request, db: Session=Depends(get_db)):
    try:
        payload = await request.json()
    except Exception as exc:
        logger.error('Malformed M-Pesa callback JSON.')
        raise HTTPException(400, 'Invalid payment callback') from exc
    if not isinstance(payload, dict) or not isinstance(payload.get('Body'), dict):
        logger.error('Malformed M-Pesa callback envelope.')
        raise HTTPException(400, 'Invalid payment callback body.')
    callback = payload['Body'].get('stkCallback')
    if not isinstance(callback, dict):
        logger.error('Malformed M-Pesa callback structure.')
        raise HTTPException(400, 'Invalid payment callback body.')
    checkout_id = callback.get('CheckoutRequestID')
    if not isinstance(checkout_id, str) or not checkout_id or 'ResultCode' not in callback:
        logger.error('M-Pesa callback is missing required fields.')
        raise HTTPException(400, 'Payment callback is missing required fields.')
    payment = db.scalar(select(MpesaPayment).where(MpesaPayment.callback_token == callback_token).with_for_update())
    if payment is None or checkout_id != payment.checkout_request_id:
        logger.error('M-Pesa callback did not match a pending payment.')
        raise HTTPException(404, 'Payment request not found')
    # Callbacks may be retried; never extend access twice for the same payment.
    if payment.status == 'paid':
        return {'ResultCode': 0, 'ResultDesc': 'Already processed'}
    raw_result_code = callback.get('ResultCode')
    try:
        result_code = int(raw_result_code)
    except (TypeError, ValueError):
        result_code = None
    payment.result_code = result_code
    payment.result_description = str(callback.get('ResultDesc', ''))[:255]
    if result_code == 0:
        callback_metadata = callback.get('CallbackMetadata') or {}
        items = callback_metadata.get('Item') if isinstance(callback_metadata, dict) else None
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise HTTPException(400, 'Payment callback metadata is malformed.')
        metadata = {item.get('Name'): item.get('Value') for item in items}
        receipt = metadata.get('MpesaReceiptNumber')
        amount = metadata.get('Amount')
        try:
            paid_amount = Decimal(str(amount))
            amount_matches = paid_amount.is_finite() and paid_amount == Decimal(payment.amount_kes)
        except (InvalidOperation, TypeError, ValueError):
            amount_matches = False
        if not isinstance(receipt, str) or not receipt.strip() or not amount_matches:
            logger.error('M-Pesa successful callback requires payment reconciliation.')
            payment.status = 'review'
            payment.result_description = 'Payment callback requires reconciliation.'
            db.commit()
            return {'ResultCode': 0, 'ResultDesc': 'Accepted for reconciliation'}
        subscription = db.get(Subscription, payment.subscription_id)
        plan = db.get(SubscriptionPlan, subscription.plan_id) if subscription else None
        if not subscription or not plan:
            payment.status = 'review'
            payment.result_description = 'Payment callback requires reconciliation.'
            db.commit()
            return {'ResultCode': 0, 'ResultDesc': 'Accepted for reconciliation'}
        payment.status = 'paid'
        payment.mpesa_receipt = receipt[:40]
        now = datetime.now(timezone.utc)
        current_query = select(Subscription).where(
            Subscription.status == 'active', Subscription.expires_at > now,
        )
        if subscription.organization_id:
            current_query = current_query.where(Subscription.organization_id == subscription.organization_id)
        else:
            current_query = current_query.where(Subscription.user_id == payment.user_id, Subscription.organization_id.is_(None))
        current = db.scalar(current_query.order_by(Subscription.expires_at.desc()).with_for_update())
        starts = current.expires_at if current else now
        subscription.status = 'active'
        subscription.starts_at = starts
        subscription.expires_at = starts + timedelta(days=plan.duration_days)
    else:
        logger.error('M-Pesa payment callback returned a failed result code.')
        payment.status = 'failed'
        subscription = db.get(Subscription, payment.subscription_id)
        if subscription:
            subscription.status = 'failed'
    db.commit()
    return {'ResultCode': 0, 'ResultDesc': 'Accepted'}

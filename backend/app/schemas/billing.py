"""Request and response models for plans and subscriptions."""
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

LIMIT_KEYS={'documents','storage_mb','questions','ocr_pages','whatsapp_messages','seats','teacher_seats','student_seats','concurrent_jobs','requests_per_minute','language_pages'}
FEATURE_KEYS={'library','kra_reader','tender_checker','cbc_planner','exam_generator','contract_review','language_tools'}

def validate_entitlements(value):
    if not isinstance(value,dict):raise ValueError('Entitlements must be an object.')
    limits=value.get('limits',{});features=value.get('features',{})
    if not isinstance(limits,dict) or not isinstance(features,dict):raise ValueError('Entitlements need limits and features objects.')
    if set(limits)!=LIMIT_KEYS or set(features)!=FEATURE_KEYS:raise ValueError('Set every supported plan limit and feature.')
    if any(not isinstance(v,int) or isinstance(v,bool) or v<0 for v in limits.values()):raise ValueError('Plan limits must be non-negative whole numbers.')
    if any(not isinstance(v,bool) for v in features.values()):raise ValueError('Plan feature values must be true or false.')
    return {'limits':limits,'features':features}

class PlanCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    price_kes: int = Field(ge=0, le=1_000_000)
    duration_days: int = Field(default=30, ge=1, le=366)
    is_active: bool = True
    plan_type: str = Field(default='personal', pattern='^(free|personal|individual|business|organization|school|law_firm)$')
    entitlements: dict
    _validate_entitlements = field_validator('entitlements')(validate_entitlements)

class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    price_kes: int | None = Field(default=None, ge=0, le=1_000_000)
    duration_days: int | None = Field(default=None, ge=1, le=366)
    is_active: bool | None = None
    plan_type: str | None = Field(default=None, pattern='^(free|personal|individual|business|organization|school|law_firm)$')
    entitlements: dict | None = None
    _validate_entitlements = field_validator('entitlements')(validate_entitlements)

class PlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    description: str
    price_kes: int
    duration_days: int
    is_active: bool
    plan_type: str = 'individual'
    entitlements: dict = Field(default_factory=dict)
    created_at: datetime

class CheckoutRequest(BaseModel):
    plan_id: UUID
    phone_number: str = Field(min_length=9, max_length=16)
    organization_id: UUID | None = None
    seat_limit: int | None = Field(default=None, ge=1, le=55000)
    teacher_seat_limit: int | None = Field(default=None, ge=1, le=5000)
    student_seat_limit: int | None = Field(default=None, ge=1, le=50000)

class PaymentRecoveryCreate(BaseModel):
    phone_number: str = Field(min_length=9, max_length=16)
    paid_at: datetime
    mpesa_message: str = Field(min_length=5, max_length=2000)

class PaymentRecoveryView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    phone_number: str
    paid_at: datetime
    mpesa_message: str
    status: str
    rejection_reason: str | None
    created_at: datetime
    reviewed_at: datetime | None

class RecoveryMatch(BaseModel):
    payment_id: UUID
    plan_id: UUID
    member_name: str
    member_email: str
    plan_name: str
    amount_kes: int
    phone_number: str
    status: str
    mpesa_receipt: str | None
    created_at: datetime
    match_reason: str

class AdminPaymentRecoveryView(PaymentRecoveryView):
    user_id: UUID
    member_name: str
    member_email: str
    matched_payment_id: UUID | None
    granted_subscription_id: UUID | None
    reviewed_by_user_id: UUID | None
    admin_note: str | None
    matches: list[RecoveryMatch]

class PaymentRecoveryReview(BaseModel):
    action: str = Field(pattern="^(grant|reject)$")
    plan_id: UUID | None = None
    matched_payment_id: UUID | None = None
    reason: str | None = Field(default=None, max_length=1000)

class PaymentRecoveryReviewResult(BaseModel):
    id: UUID
    status: str
    granted_subscription_id: UUID | None
    reviewed_at: datetime

class AdminAuditEntry(BaseModel):
    id: UUID
    admin_user_id: UUID | None
    admin_email: str | None
    payment_recovery_request_id: UUID | None
    action: str
    reason: str | None
    details: str | None
    created_at: datetime

class CheckoutResponse(BaseModel):
    payment_id: UUID
    subscription_id: UUID
    status: str
    customer_message: str

class SubscriptionView(BaseModel):
    id: UUID
    plan_id: UUID
    plan_name: str
    status: str
    starts_at: datetime | None
    expires_at: datetime | None
    grace_until: datetime | None = None
    created_at: datetime

class PaymentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    subscription_id: UUID
    amount_kes: int
    phone_number: str
    status: str
    mpesa_receipt: str | None
    result_description: str | None
    created_at: datetime

class BillingStatus(BaseModel):
    subscription: SubscriptionView | None
    payments: list[PaymentView]
    mpesa_ready: bool

class AdminOverview(BaseModel):
    members_total: int
    members_active: int
    documents_total: int
    documents_ready: int
    documents_failed: int
    conversations_total: int
    questions_total: int
    questions_last_7_days: int
    subscriptions_active: int
    subscriptions_expiring: int
    payments_total: int
    payments_pending: int
    revenue_kes: int
    mpesa_ready: bool
    google_ready: bool
    ai_ready: bool
    storage_ready: bool

class AdminActivity(BaseModel):
    id: str
    kind: str
    member_name: str
    member_email: str
    summary: str
    created_at: datetime

class AdminMember(BaseModel):
    id: UUID
    full_name: str
    email: str
    is_active: bool
    is_superuser: bool
    created_at: datetime
    current_plan: str | None = None
    subscription_status: str | None = None
    expires_at: datetime | None = None

class AdminSubscription(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str
    email: str
    plan_name: str
    price_kes: int
    status: str
    starts_at: datetime | None
    expires_at: datetime | None
    created_at: datetime

class AdminPayment(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str
    email: str
    amount_kes: int
    phone_number: str
    status: str
    mpesa_receipt: str | None
    result_description: str | None
    created_at: datetime

class AdminSubscriptionUpdate(BaseModel):
    status: str = Field(pattern="^cancelled$")

class MemberUpdate(BaseModel):
    is_active: bool

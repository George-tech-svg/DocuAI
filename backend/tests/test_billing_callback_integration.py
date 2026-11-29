"""Exercise the Daraja callback endpoint and its payment/subscription transitions."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import json
import uuid

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api.v1.endpoints.billing import mpesa_callback
from app.models.entities import MpesaPayment, Subscription, SubscriptionPlan


def _request(body: bytes) -> Request:
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request({
        "type": "http", "http_version": "1.1", "method": "POST", "scheme": "https",
        "path": "/api/v1/billing/mpesa/callback/callback-token", "raw_path": b"/api/v1/billing/mpesa/callback/callback-token",
        "query_string": b"", "headers": [(b"content-type", b"application/json")],
        "server": ("test", 443), "client": ("127.0.0.1", 12345),
    }, receive)


class CallbackSession:
    def __init__(self, *, organization_id=None, current=None, expected_token="callback-token"):
        self.user_id = uuid.uuid4()
        self.subscription_id = uuid.uuid4()
        self.plan_id = uuid.uuid4()
        self.payment = SimpleNamespace(
            id=uuid.uuid4(), user_id=self.user_id, subscription_id=self.subscription_id,
            amount_kes=1200, phone_number="+254700000000", callback_token="callback-token",
            checkout_request_id="checkout-1", status="pending", result_code=None,
            result_description=None, mpesa_receipt=None,
        )
        self.subscription = SimpleNamespace(
            id=self.subscription_id, user_id=self.user_id, organization_id=organization_id,
            plan_id=self.plan_id, status="pending", starts_at=None, expires_at=None,
        )
        self.plan = SimpleNamespace(duration_days=30)
        self.current = current
        self.expected_token = expected_token
        self.commits = 0
        self.last_subscription_query = None

    def scalar(self, statement):
        entity = statement.column_descriptions[0]["entity"]
        if entity is MpesaPayment:
            return self.payment if self.expected_token == self.payment.callback_token else None
        if entity is Subscription:
            self.last_subscription_query = statement
            return self.current
        return None

    def get(self, model, _identity):
        if model is Subscription:
            return self.subscription
        if model is SubscriptionPlan:
            return self.plan
        return None

    def commit(self):
        self.commits += 1


def _payload(result_code=0, amount=1200, receipt="QAZ1234567"):
    description = "Request cancelled by user." if result_code == 1032 else ("Payment failed." if result_code else "Completed")
    callback = {"CheckoutRequestID": "checkout-1", "ResultCode": result_code, "ResultDesc": description}
    if result_code == 0:
        callback["CallbackMetadata"] = {"Item": [
            {"Name": "MpesaReceiptNumber", "Value": receipt}, {"Name": "Amount", "Value": amount},
        ]}
    return {"Body": {"stkCallback": callback}}


@pytest.mark.anyio
async def test_callback_success_extends_personal_subscription_once_on_replay():
    db = CallbackSession()
    body = json.dumps(_payload()).encode()
    first = await mpesa_callback("callback-token", _request(body), db)
    expiry = db.subscription.expires_at
    commits = db.commits
    second = await mpesa_callback("callback-token", _request(body), db)
    assert first["ResultDesc"] == "Accepted"
    assert second["ResultDesc"] == "Already processed"
    assert db.payment.status == "paid"
    assert db.subscription.status == "active"
    assert db.subscription.expires_at == expiry
    assert db.commits == commits


@pytest.mark.anyio
@pytest.mark.parametrize("result_code", [1, 1032], ids=["failed", "cancelled"])
async def test_callback_failure_and_cancellation_do_not_grant_access(result_code):
    db = CallbackSession()
    result = await mpesa_callback("callback-token", _request(json.dumps(_payload(result_code)).encode()), db)
    assert result["ResultDesc"] == "Accepted"
    assert db.payment.status == "failed"
    assert db.subscription.status == "failed"
    assert db.subscription.expires_at is None


@pytest.mark.anyio
async def test_callback_amount_mismatch_is_held_for_reconciliation():
    db = CallbackSession()
    result = await mpesa_callback("callback-token", _request(json.dumps(_payload(amount=1199)).encode()), db)
    assert result["ResultDesc"] == "Accepted for reconciliation"
    assert db.payment.status == "review"
    assert db.subscription.status == "pending"


@pytest.mark.anyio
@pytest.mark.parametrize("body", [b"{bad json", b"[]", b'{"Body":{}}'])
async def test_malformed_callback_body_is_rejected(body):
    with pytest.raises(HTTPException) as error:
        await mpesa_callback("callback-token", _request(body), CallbackSession())
    assert error.value.status_code == 400


@pytest.mark.anyio
async def test_wrong_callback_token_does_not_change_payment():
    db = CallbackSession(expected_token="not-the-callback-token")
    with pytest.raises(HTTPException) as error:
        await mpesa_callback("wrong-token", _request(json.dumps(_payload()).encode()), db)
    assert error.value.status_code == 404
    assert db.payment.status == "pending"
    assert db.commits == 0


@pytest.mark.anyio
async def test_organization_callback_extends_only_organization_subscription():
    organization_id = uuid.uuid4()
    renewal_date = datetime.now(timezone.utc) + timedelta(days=10)
    active = SimpleNamespace(status="active", expires_at=renewal_date, organization_id=organization_id)
    db = CallbackSession(organization_id=organization_id, current=active)
    result = await mpesa_callback("callback-token", _request(json.dumps(_payload()).encode()), db)
    assert result["ResultDesc"] == "Accepted"
    assert db.subscription.organization_id == organization_id
    assert db.subscription.starts_at == renewal_date
    assert db.subscription.expires_at == renewal_date + timedelta(days=30)
    where_clause = str(db.last_subscription_query.whereclause)
    assert "subscriptions.organization_id" in where_clause

from datetime import datetime, timezone
from types import SimpleNamespace
import hashlib, hmac
import pytest

pytest.importorskip('fastapi')
pytest.importorskip('sqlalchemy')
pytest.importorskip('pgvector')

from app.services.automation import digest_due, format_digest
from app.services.inbound_email import sender_is_allowed, verify_inbound_signature
from app.services.webhooks import api_key_digest, sign_webhook_payload, webhook_retry_seconds

def test_weekly_digest_is_due_only_monday_at_local_seven():
    assert digest_due('weekly',datetime(2026,11,30,7,0))
    assert not digest_due('weekly',datetime(2026,12,1,7,0))
    assert not digest_due('weekly',datetime(2026,11,30,7,1))
    assert digest_due('daily',datetime(2026,12,1,7,0))

def test_digest_contains_dates_library_updates_failures_and_review_count():
    event=SimpleNamespace(due_at=datetime(2026,12,3,8,tzinfo=timezone.utc),title='Court hearing')
    doc=SimpleNamespace(original_filename='notice.pdf',processing_error='Unreadable scan')
    update=(None,SimpleNamespace(title='Tax guide',source_url='https://example.test/guide'),SimpleNamespace(name='Tax'))
    result=format_digest('Amina',[(event,doc)],[update],[doc],1)
    assert 'Court hearing' in result and 'Tax guide' in result
    assert 'Unreadable scan' in result and '1 dates need review' in result

def test_webhook_signature_uses_timestamp_and_raw_body():
    secret='whsec-test';timestamp='1790000000';body=b'{"type":"document.ready"}'
    expected=hmac.new(secret.encode(),timestamp.encode()+b'.'+body,hashlib.sha256).hexdigest()
    assert sign_webhook_payload(secret,timestamp,body)==expected

def test_webhook_retry_uses_bounded_exponential_backoff():
    assert [webhook_retry_seconds(i) for i in (1,2,3)]==[30,60,120]
    assert webhook_retry_seconds(20)==21600

def test_api_keys_are_stored_as_one_way_hashes():
    raw='dm_live_example-secret'
    assert api_key_digest(raw)==hashlib.sha256(raw.encode()).hexdigest()
    assert api_key_digest(raw)!=raw

def test_email_sender_must_be_verified_and_allowlisted():
    allow=['owner@example.test']
    assert sender_is_allowed('OWNER@example.test',True,allow)
    assert not sender_is_allowed('owner@example.test',False,allow)
    assert not sender_is_allowed('attacker@example.test',True,allow)

def test_inbound_provider_signature_is_verified_over_exact_bytes():
    secret='inbound-test-secret';body=b'{"message_id":"mail-1"}'
    signature=hmac.new(secret.encode(),body,hashlib.sha256).hexdigest()
    assert verify_inbound_signature(secret,body,'sha256='+signature)
    assert not verify_inbound_signature(secret,body+b'!', 'sha256='+signature)

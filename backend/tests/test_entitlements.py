from datetime import datetime, timedelta, timezone
import pytest

from fastapi import HTTPException
from app.services.entitlements import FREE, assert_within_limit, feature_included, grace_deadline


@pytest.mark.parametrize('metric', [
    'documents','storage_mb','questions','ocr_pages','whatsapp_messages',
    'seats','teacher_seats','student_seats','concurrent_jobs','requests_per_minute','language_pages',
])
def test_each_plan_limit_allows_usage_at_cap(metric):
    limit=FREE['limits'][metric]
    assert_within_limit(metric,limit,0,limit)
    if limit:assert_within_limit(metric,limit-1,1,limit)


@pytest.mark.parametrize('metric', [
    'documents','storage_mb','questions','ocr_pages','whatsapp_messages',
    'seats','teacher_seats','student_seats','concurrent_jobs','requests_per_minute','language_pages',
])
def test_each_plan_limit_rejects_usage_over_cap_with_upgrade_message(metric):
    limit=FREE['limits'][metric]
    with pytest.raises(HTTPException) as error:
        assert_within_limit(metric,limit,1,limit)
    assert error.value.status_code==402
    assert 'upgrade' in error.value.detail.lower()


def test_plan_feature_matrix_has_every_requested_tool():
    assert set(FREE['features'])=={'library','kra_reader','tender_checker','cbc_planner','exam_generator','contract_review','language_tools'}

@pytest.mark.parametrize('feature', ['library','kra_reader','tender_checker','cbc_planner','exam_generator','contract_review'])
def test_each_feature_flag_is_respected(feature):
    assert feature_included(FREE,feature) is FREE['features'][feature]
    assert feature_included({'features':{}},feature) is False


def test_grace_period_policy_remains_three_days():
    expired=datetime(2026,1,1,tzinfo=timezone.utc)
    assert grace_deadline(expired)==expired+timedelta(days=3)

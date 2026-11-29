"""Scheduled retention for operational counters, completed jobs and audit rows."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, text, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import AdminAuditLog, AuditEvent, HelpInteraction, Job, SecurityCounter


def cleanup_operational_records(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(timezone.utc)
    settings = get_settings()
    counters_before = now - timedelta(days=settings.SECURITY_COUNTER_RETENTION_DAYS)
    jobs_before = now - timedelta(days=settings.FINISHED_JOB_RETENTION_DAYS)
    audits_before = now - timedelta(days=settings.AUDIT_EVENT_RETENTION_DAYS)
    help_text_before = now - timedelta(days=30)

    # The migration trigger permits DELETE only in this transaction's explicit
    # retention context; all ordinary audit mutations remain blocked.
    db.execute(text("SELECT set_config('app.audit_retention_cleanup', 'on', true)"))
    counts = {
        'security_counters': db.execute(delete(SecurityCounter).where(SecurityCounter.updated_at < counters_before)).rowcount or 0,
        'finished_jobs': db.execute(delete(Job).where(
            Job.status.in_(['done', 'failed']), Job.locked_at.is_(None), Job.updated_at < jobs_before,
        )).rowcount or 0,
        'audit_events': db.execute(delete(AuditEvent).where(AuditEvent.created_at < audits_before)).rowcount or 0,
        'admin_audit_logs': db.execute(delete(AdminAuditLog).where(AdminAuditLog.created_at < audits_before)).rowcount or 0,
        'help_question_text': db.execute(update(HelpInteraction).where(
            HelpInteraction.question_text.is_not(None), HelpInteraction.created_at < help_text_before,
        ).values(question_text=None)).rowcount or 0,
    }
    db.commit()
    return counts

"""Shared worker heartbeat, deep health and operational alert queries."""
from datetime import datetime, timedelta, timezone
import logging

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.observability import capture_operational_alert
from app.models.entities import Job, WorkerHeartbeat

logger = logging.getLogger('documind.alerts')


def record_worker_heartbeat(db: Session, worker_id: str) -> None:
    now = datetime.now(timezone.utc)
    statement = insert(WorkerHeartbeat).values(
        worker_id=worker_id, last_seen_at=now, version=None,
    ).on_conflict_do_update(
        index_elements=[WorkerHeartbeat.worker_id],
        set_={"last_seen_at": now},
    )
    db.execute(statement)
    db.commit()


def deep_health(db: Session) -> dict:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    db.execute(text("SELECT 1"))
    queued_count = db.scalar(select(func.count(Job.id)).where(Job.status == "queued", Job.run_after <= now)) or 0
    oldest_queued = db.scalar(select(func.min(Job.created_at)).where(Job.status == "queued", Job.run_after <= now))
    latest_heartbeat = db.scalar(select(func.max(WorkerHeartbeat.last_seen_at)))
    queue_age = max(0, int((now - oldest_queued).total_seconds())) if oldest_queued else 0
    heartbeat_age = max(0, int((now - latest_heartbeat).total_seconds())) if latest_heartbeat else None
    worker_ok = heartbeat_age is not None and heartbeat_age <= settings.WORKER_HEARTBEAT_STALE_SECONDS
    queue_ok = queue_age <= settings.QUEUE_BACKLOG_ALERT_SECONDS and queued_count < settings.QUEUE_BACKLOG_ALERT_COUNT
    return {
        "status": "ok" if worker_ok and queue_ok else "degraded",
        "database": "ok",
        "queue": {"queued": queued_count, "oldest_age_seconds": queue_age, "status": "ok" if queue_ok else "degraded"},
        "worker": {"status": "ok" if worker_ok else "stale", "heartbeat_age_seconds": heartbeat_age},
    }


def scan_operational_alerts(db: Session) -> dict:
    """Log and report failure signals; delivery is handled by Sentry/log alerts."""
    from app.models.entities import MpesaPayment

    settings = get_settings()
    now = datetime.now(timezone.utc)
    queued_count = db.scalar(select(func.count(Job.id)).where(Job.status == "queued", Job.run_after <= now)) or 0
    oldest_queued = db.scalar(select(func.min(Job.created_at)).where(Job.status == "queued", Job.run_after <= now))
    queue_age = int((now - oldest_queued).total_seconds()) if oldest_queued else 0
    recent = now - timedelta(minutes=15)
    terminal_failed = db.scalar(select(func.count(Job.id)).where(Job.status == "failed", Job.updated_at >= recent)) or 0
    stale_leases = db.scalar(select(func.count(Job.id)).where(
        Job.status == "running", Job.locked_at < now - timedelta(minutes=10),
    )) or 0
    callback_failures = db.scalar(select(func.count(MpesaPayment.id)).where(
        MpesaPayment.status.in_(["failed", "review"]), MpesaPayment.result_code.is_not(None),
        MpesaPayment.updated_at >= now - timedelta(minutes=15),
    )) or 0
    cloudinary_cleanup_failures = db.scalar(select(func.count(Job.id)).where(
        Job.type == "cleanup_cloudinary_asset", Job.status == "failed", Job.updated_at >= recent,
    )) or 0
    signals = {
        "terminal_job_failures": terminal_failed,
        "stale_job_leases": stale_leases,
        "queue_backlog_age_seconds": queue_age,
        "queue_backlog_count": queued_count,
        "payment_callback_failures_15m": callback_failures,
        "cloudinary_cleanup_failures": cloudinary_cleanup_failures,
    }
    alerts = []
    if terminal_failed: alerts.append(("terminal_job_failures", terminal_failed))
    if stale_leases: alerts.append(("stale_job_leases", stale_leases))
    if queue_age >= settings.QUEUE_BACKLOG_ALERT_SECONDS or queued_count >= settings.QUEUE_BACKLOG_ALERT_COUNT:
        alerts.append(("queue_backlog", f"age={queue_age}s count={queued_count}"))
    if callback_failures: alerts.append(("payment_callback_failures", callback_failures))
    if cloudinary_cleanup_failures >= settings.CLOUDINARY_RECONCILE_ALERT_COUNT:
        alerts.append(("cloudinary_cleanup_failures", cloudinary_cleanup_failures))
    for signal, value in alerts:
        message = f"Operational alert: {signal}={value}"
        logger.error(message)
        capture_operational_alert(message, signal=signal)
    return {**signals, "alerts": [name for name, _ in alerts]}

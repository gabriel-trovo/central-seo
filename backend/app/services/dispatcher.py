import logging
import threading
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.clock import as_utc, utcnow
from app.config import Settings, get_settings
from app.database import SessionLocal
from app.models import GscSyncJob, SearchConsoleProperty
from app.services.gsc_sync import run_sync
from app.services.token_manager import build_client
from app.services.windows import compute_sync_window, validate_manual_range

logger = logging.getLogger(__name__)


def last_successful_end(session: Session, property_id) -> date | None:
    job = (
        session.query(GscSyncJob)
        .filter(GscSyncJob.property_id == property_id, GscSyncJob.status == "succeeded")
        .order_by(GscSyncJob.range_end.desc())
        .first()
    )
    return job.range_end if job else None


def resolve_range(
    session: Session,
    prop: SearchConsoleProperty,
    settings: Settings,
    today: date,
    start: date | None,
    end: date | None,
) -> tuple[date, date]:
    if start or end:
        if not start or not end:
            raise ValueError("Informe a data inicial e a data final.")
        validate_manual_range(
            start, end, today, settings.gsc_manual_max_range_days, settings.gsc_retention_days
        )
        return start, end
    return compute_sync_window(
        today,
        last_successful_end(session, prop.id),
        backfill_days=settings.gsc_backfill_days,
        refresh_days=settings.gsc_refresh_days,
        max_range_days=settings.gsc_max_range_days,
        retention_days=settings.gsc_retention_days,
    )


def queue_property_sync(
    session: Session,
    prop: SearchConsoleProperty,
    *,
    trigger: str,
    settings: Settings,
    today: date | None = None,
    start: date | None = None,
    end: date | None = None,
) -> GscSyncJob:
    today = today or utcnow().date()
    active = (
        session.query(GscSyncJob)
        .filter(GscSyncJob.property_id == prop.id, GscSyncJob.status.in_(["pending", "running"]))
        .order_by(GscSyncJob.created_at.desc())
        .first()
    )
    if active:
        stale_before = utcnow() - timedelta(hours=6)
        created = as_utc(active.created_at)
        if created < stale_before:
            active.status = "failed"
            active.error_message = "Sincronização interrompida por tempo excedido."
            active.finished_at = utcnow()
        else:
            raise RuntimeError("Já existe uma sincronização em andamento para esta propriedade.")

    range_start, range_end = resolve_range(session, prop, settings, today, start, end)
    job = GscSyncJob(
        property_id=prop.id,
        trigger=trigger,
        status="pending",
        range_start=range_start,
        range_end=range_end,
    )
    session.add(job)
    session.commit()
    dispatch_sync(str(job.id))
    session.refresh(job)
    return job


def execute_sync_job(job_id: str) -> None:
    settings = get_settings()
    session = SessionLocal()
    try:
        job = session.get(GscSyncJob, _uuid(job_id))
        if job is None:
            return
        prop = session.get(SearchConsoleProperty, job.property_id)
        if prop is None or prop.connection is None:
            job.status = "failed"
            job.error_message = "Propriedade não encontrada."
            job.finished_at = utcnow()
            session.commit()
            return
        if prop.connection.status == "revoked":
            job.status = "failed"
            job.error_message = "A conexão com o Google foi revogada. Conecte novamente."
            job.finished_at = utcnow()
            session.commit()
            return
        client = build_client(session, prop.connection, settings)
        try:
            run_sync(session, job, client, settings)
        finally:
            client.close()
    finally:
        session.close()


def dispatch_sync(job_id: str) -> None:
    settings = get_settings()
    if settings.testing:
        execute_sync_job(job_id)
        return
    if settings.sync_inline:
        threading.Thread(target=execute_sync_job, args=(job_id,), daemon=True).start()
        return
    from app.tasks.gsc import sync_property_job

    sync_property_job.delay(job_id)


def enqueue_daily_syncs() -> int:
    settings = get_settings()
    session = SessionLocal()
    queued = 0
    try:
        properties = session.query(SearchConsoleProperty).all()
        for prop in properties:
            if not prop.is_listed or prop.connection.status != "active":
                continue
            try:
                queue_property_sync(session, prop, trigger="schedule", settings=settings)
                queued += 1
            except RuntimeError:
                continue
            except Exception:
                logger.exception("daily sync skipped property=%s", prop.id)
        return queued
    finally:
        session.close()


def _uuid(value: str):
    import uuid

    return uuid.UUID(value)

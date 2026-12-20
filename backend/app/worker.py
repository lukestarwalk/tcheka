import logging
import signal
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db import get_sessionmaker
from app.log import mask_personal_data, setup_logging
from app.models import Job, JobStatus, Verification, VerificationStatus
from app.pipeline.intake import delete_stored_files
from app.pipeline.runner import run_verification

logger = logging.getLogger("app.worker")

JOB_VERIFY = "verify"
RETENTION_LOCK_ID = 7_310_001
BACKOFF_SECONDS = 30
TECHNICAL_FAILURE = "Erro técnico ao processar o comprovativo. Envie-o novamente."


def enqueue(db: Session, kind: str, payload: dict[str, Any]) -> Job:
    job = Job(kind=kind, payload=payload)
    db.add(job)
    return job


def claim_job(db: Session) -> Job | None:
    """Apanha o próximo job; jobs "running" há demasiado tempo (worker morto) voltam à fila."""
    settings = get_settings()
    now = datetime.now(UTC)
    stale = now - timedelta(minutes=settings.job_lock_minutes)
    job = db.scalar(
        select(Job)
        .where(
            or_(
                and_(Job.status == JobStatus.QUEUED.value, Job.run_after <= now),
                and_(Job.status == JobStatus.RUNNING.value, Job.locked_at < stale),
            )
        )
        .order_by(Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = JobStatus.RUNNING.value
    job.locked_at = now
    job.attempts += 1
    db.commit()
    return job


def handle_verify(db: Session, payload: dict[str, Any]) -> None:
    verification_id = uuid.UUID(payload["verification_id"])
    verification = db.get(Verification, verification_id, with_for_update=True)
    if verification is not None and verification.status == VerificationStatus.PENDING.value:
        verification.status = VerificationStatus.PROCESSING.value
    db.commit()
    run_verification(db, verification_id)


HANDLERS: dict[str, Callable[[Session, dict[str, Any]], None]] = {JOB_VERIFY: handle_verify}


def _mark_failed(db: Session, job: Job) -> None:
    if job.kind != JOB_VERIFY:
        return
    verification = db.get(Verification, uuid.UUID(job.payload["verification_id"]))
    if verification is not None and verification.status in (
        VerificationStatus.PENDING.value,
        VerificationStatus.PROCESSING.value,
    ):
        verification.status = VerificationStatus.FAILED.value
        verification.failure_reason = TECHNICAL_FAILURE
        verification.finished_at = datetime.now(UTC)


def record_failure(db: Session, job_id: int, error: Exception) -> None:
    job = db.get(Job, job_id)
    if job is None:
        return
    job.last_error = f"{type(error).__name__}: {mask_personal_data(str(error))}"[:500]
    job.locked_at = None
    if job.attempts < get_settings().job_max_attempts:
        job.status = JobStatus.QUEUED.value
        job.run_after = datetime.now(UTC) + timedelta(
            seconds=BACKOFF_SECONDS * 2 ** (job.attempts - 1)
        )
    else:
        job.status = JobStatus.FAILED.value
        _mark_failed(db, job)
    db.commit()
    logger.warning(
        "job %s (%s) falhou na tentativa %s: %s",
        job.id,
        job.kind,
        job.attempts,
        type(error).__name__,
    )


def process_one(session_factory: sessionmaker[Session] | None = None) -> bool:
    session_factory = session_factory or get_sessionmaker()
    with session_factory() as db:
        job = claim_job(db)
        if job is None:
            return False
        job_id, kind, payload = job.id, job.kind, dict(job.payload)

    with session_factory() as db:
        try:
            handler = HANDLERS.get(kind)
            if handler is None:
                raise ValueError(f"tipo de job desconhecido: {kind}")
            handler(db, payload)
            finished = db.get(Job, job_id)
            finished.status = JobStatus.DONE.value
            finished.locked_at = None
            finished.last_error = None
            db.commit()
        except Exception as error:  # noqa: BLE001 - qualquer falha fica registada no job
            db.rollback()
            logger.exception("erro no job %s", job_id)
            record_failure(db, job_id, error)
    return True


def run_retention(db: Session, now: datetime | None = None) -> int:
    """Apaga os ficheiros expirados. Os campos minimizados, sinais e impressões ficam."""
    now = now or datetime.now(UTC)
    # Advisory lock: com vários workers, só um faz a limpeza de cada vez.
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(:id)"), {"id": RETENTION_LOCK_ID}):
        return 0
    expired = db.scalars(
        select(Verification).where(
            Verification.file_path.is_not(None), Verification.file_expires_at <= now
        )
    ).all()
    for verification in expired:
        delete_stored_files(verification.file_path)
        verification.file_path = None
    db.commit()
    if expired:
        logger.info("retenção: %s ficheiros apagados", len(expired))
    return len(expired)


def main() -> None:
    setup_logging()
    settings = get_settings()
    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    logger.info("worker a arrancar")

    next_retention = 0.0
    while running:
        if time.monotonic() >= next_retention:
            with get_sessionmaker()() as db:
                run_retention(db)
            next_retention = time.monotonic() + settings.retention_interval_minutes * 60
        if not process_one():
            time.sleep(settings.worker_poll_seconds)
    logger.info("worker parado")


if __name__ == "__main__":
    main()

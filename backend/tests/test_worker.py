from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import worker
from app.models import Job, Verification
from app.worker import TECHNICAL_FAILURE, claim_job, enqueue, process_one, run_retention
from scripts.make_samples import ReceiptData, make_pdf

from conftest import upload


def queue_upload(client, headers) -> str:
    response = upload(client, headers, make_pdf(ReceiptData()))
    assert response.status_code == 202
    return response.json()["id"]


def only_job(db: Session) -> Job:
    db.expire_all()
    return db.scalars(select(Job)).one()


def test_claim_skips_jobs_locked_by_another_worker(database):
    with Session(database) as setup:
        enqueue(setup, "a", {})
        enqueue(setup, "b", {})
        setup.commit()

    with Session(database) as first, Session(database) as second:
        locked = first.scalar(select(Job).order_by(Job.id).limit(1).with_for_update())
        assert locked.kind == "a"
        claimed = claim_job(second)
        assert claimed.kind == "b"
        assert claimed.status == "running" and claimed.attempts == 1
        first.rollback()


def test_claim_ignores_jobs_scheduled_for_later(db):
    job = enqueue(db, "a", {})
    job.run_after = datetime.now(UTC) + timedelta(minutes=5)
    db.commit()
    assert claim_job(db) is None


def test_stale_running_job_goes_back_to_queue(db):
    job = enqueue(db, "a", {})
    job.status = "running"
    job.attempts = 1
    job.locked_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    claimed = claim_job(db)
    assert claimed.id == job.id and claimed.attempts == 2


def test_failure_is_retried_with_backoff(client, merchant_a, db, monkeypatch):
    queue_upload(client, merchant_a)

    def boom(session, payload):
        raise RuntimeError("falha no IBAN AO06004000000000000000123")

    monkeypatch.setitem(worker.HANDLERS, worker.JOB_VERIFY, boom)
    before = datetime.now(UTC)
    assert process_one() is True

    job = only_job(db)
    assert job.status == "queued" and job.attempts == 1
    assert job.run_after >= before + timedelta(seconds=worker.BACKOFF_SECONDS - 1)
    assert "RuntimeError" in job.last_error
    assert "AO06004000000000000000123" not in job.last_error
    assert process_one() is False


def test_last_attempt_marks_verification_failed(client, merchant_a, db, monkeypatch):
    verification_id = queue_upload(client, merchant_a)
    monkeypatch.setitem(worker.HANDLERS, worker.JOB_VERIFY, lambda s, p: 1 / 0)
    for attempt in range(1, 4):
        job = only_job(db)
        job.run_after = datetime.now(UTC)
        db.commit()
        assert process_one() is True
        assert only_job(db).attempts == attempt

    assert only_job(db).status == "failed"
    result = client.get(f"/v1/verifications/{verification_id}", headers=merchant_a).json()
    assert result["status"] == "failed"
    assert result["failure_reason"] == TECHNICAL_FAILURE


def test_unknown_job_kind_is_recorded(db):
    enqueue(db, "desconhecido", {})
    db.commit()
    assert process_one() is True
    job = only_job(db)
    assert job.status == "queued"
    assert "desconhecido" in job.last_error


def test_job_runs_only_once(client, merchant_a, db):
    verification_id = queue_upload(client, merchant_a)
    assert process_one() is True
    assert process_one() is False
    assert only_job(db).status == "done"
    result = client.get(f"/v1/verifications/{verification_id}", headers=merchant_a).json()
    assert result["status"] == "done"


@pytest.mark.parametrize("expired", [True, False])
def test_retention_deletes_only_expired_files(client, merchant_a, db, expired):
    verification_id = queue_upload(client, merchant_a)
    process_one()
    verification = db.scalars(select(Verification)).one()
    path = Path(verification.file_path)
    assert path.exists()

    now = datetime.now(UTC)
    if expired:
        now = verification.file_expires_at + timedelta(seconds=1)
    assert run_retention(db, now) == (1 if expired else 0)

    db.expire_all()
    verification = db.get(Verification, verification.id)
    assert path.exists() is not expired
    assert (verification.file_path is None) is expired
    result = client.get(f"/v1/verifications/{verification_id}", headers=merchant_a).json()
    assert result["fields"]["amount_cents"] == ReceiptData().amount_cents

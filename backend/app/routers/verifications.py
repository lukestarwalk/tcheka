import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select

from app import audit
from app.config import get_settings
from app.deps import DbSession, MerchantUser, client_ip
from app.models import (
    Alert,
    Job,
    JobStatus,
    MerchantAccount,
    Signal,
    Verdict,
    Verification,
    VerificationStatus,
)
from app.pipeline.intake import (
    IntakeError,
    delete_stored_files,
    ela_map_path,
    inspect_file,
    store_file,
)
from app.pipeline.runner import copy_from_original
from app.pipeline.scoring import load_rules
from app.record import build_record
from app.worker import JOB_VERIFY, enqueue

router = APIRouter(prefix="/v1", tags=["verificações"])

NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Verificação não encontrada.")
FINISHED = (VerificationStatus.DONE.value, VerificationStatus.UNREADABLE.value)

# Mapeamento para os estados do front-end (frontend/src/domain.ts).
FRONTEND_RESULT = {
    Verdict.CONFIRMED.value: "clear",
    Verdict.ISSUED_BY_BANK.value: "clear",
    Verdict.CONSISTENT.value: "clear",
    Verdict.SUSPICIOUS.value: "irregular",
    Verdict.REUSED.value: "irregular",
}


class SignalOut(BaseModel):
    code: str
    category: str
    weight: int
    confidence: float
    message: str


class VerificationSummary(BaseModel):
    id: uuid.UUID
    status: str
    verdict: str | None
    result: str | None
    file_kind: str
    bank_name: str | None
    amount_cents: int | None
    duplicate_of: uuid.UUID | None
    created_at: datetime
    finished_at: datetime | None


class VerificationOut(VerificationSummary):
    score: float | None
    rules_version: str | None
    failure_reason: str | None
    file_size: int
    pages: int | None
    file_available: bool
    expected_amount_cents: int | None
    expected_account_id: uuid.UUID | None
    fields: dict[str, Any] | None
    reasons: list[str]
    signals: list[SignalOut]


class VerificationPage(BaseModel):
    items: list[VerificationSummary]
    total: int
    page: int
    page_size: int


class AlertOut(BaseModel):
    id: uuid.UUID
    kind: str
    verification_id: uuid.UUID | None
    message: str
    created_at: datetime
    read_at: datetime | None


def frontend_result(verification: Verification) -> str | None:
    if verification.status == VerificationStatus.UNREADABLE.value:
        return "inconclusive"
    return FRONTEND_RESULT.get(verification.verdict or "")


def summary(verification: Verification) -> VerificationSummary:
    fields = verification.fields or {}
    return VerificationSummary(
        id=verification.id,
        status=verification.status,
        verdict=verification.verdict,
        result=frontend_result(verification),
        file_kind=verification.file_kind,
        bank_name=fields.get("bank_name"),
        amount_cents=fields.get("amount_cents"),
        duplicate_of=verification.duplicate_of,
        created_at=verification.created_at,
        finished_at=verification.finished_at,
    )


def detail(db: DbSession, verification: Verification) -> VerificationOut:
    signals = db.scalars(
        select(Signal).where(Signal.verification_id == verification.id).order_by(Signal.id)
    ).all()
    ranked = sorted((s for s in signals if s.weight > 0), key=lambda s: -s.weight * s.confidence)
    return VerificationOut(
        **summary(verification).model_dump(),
        score=verification.score,
        rules_version=verification.rules_version,
        failure_reason=verification.failure_reason,
        file_size=verification.file_size,
        pages=verification.pages,
        file_available=verification.file_path is not None,
        expected_amount_cents=verification.expected_amount_cents,
        expected_account_id=verification.expected_account_id,
        fields=verification.fields,
        reasons=[s.message for s in ranked[: load_rules().top_reasons]],
        signals=[SignalOut.model_validate(s, from_attributes=True) for s in signals],
    )


def own_verification(db: DbSession, user: MerchantUser, verification_id: uuid.UUID) -> Verification:
    verification = db.scalar(
        select(Verification).where(
            Verification.id == verification_id, Verification.merchant_id == user.merchant_id
        )
    )
    if verification is None:
        raise NOT_FOUND
    return verification


@router.post(
    "/verifications",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=VerificationOut,
    responses={413: {"description": "Ficheiro demasiado grande"}},
)
def create_verification(
    request: Request,
    user: MerchantUser,
    db: DbSession,
    file: Annotated[UploadFile, File(description="Comprovativo em PDF, PNG ou JPG")],
    expected_amount: Annotated[
        int | None, Form(ge=1, description="Valor esperado em cêntimos")
    ] = None,
    expected_account_id: Annotated[uuid.UUID | None, Form()] = None,
):
    """Recebe o comprovativo e põe-no na fila; o resultado vem em GET /v1/verifications/{id}."""
    settings = get_settings()
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"O ficheiro é demasiado grande (máximo {settings.max_upload_mb} MB).",
        )
    try:
        intake = inspect_file(data)
    except IntakeError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None

    if expected_account_id and not db.scalar(
        select(MerchantAccount.id).where(
            MerchantAccount.id == expected_account_id,
            MerchantAccount.merchant_id == user.merchant_id,
        )
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conta não encontrada.")

    now = datetime.now(UTC)
    verification = Verification(
        id=uuid.uuid4(),
        merchant_id=user.merchant_id,
        user_id=user.id,
        file_kind=intake.kind,
        file_sha256=intake.sha256,
        file_size=intake.size,
        pages=intake.pages,
        expected_amount_cents=expected_amount,
        expected_account_id=expected_account_id,
        created_at=now,
    )

    # Reenvio do mesmo ficheiro no mesmo comerciante: não é fraude, devolve-se o resultado anterior.
    original = db.scalar(
        select(Verification)
        .where(
            Verification.merchant_id == user.merchant_id,
            Verification.file_sha256 == intake.sha256,
            Verification.status.in_(FINISHED),
            Verification.duplicate_of.is_(None),
        )
        .order_by(Verification.created_at)
        .limit(1)
    )
    if original is not None:
        db.add(verification)
        db.flush()
        copy_from_original(db, verification, original)
        verification.finished_at = now
    else:
        verification.file_path = str(store_file(data, intake.kind))
        verification.file_expires_at = now + timedelta(days=settings.file_retention_days)
        db.add(verification)
        db.flush()
        enqueue(db, JOB_VERIFY, {"verification_id": str(verification.id)})

    audit.record(
        db, "verification_created", "verification", verification.id, user.id, client_ip(request)
    )
    db.commit()
    return detail(db, verification)


@router.get("/verifications", response_model=VerificationPage)
def list_verifications(
    user: MerchantUser,
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    verdict: Verdict | None = None,
    status_filter: Annotated[VerificationStatus | None, Query(alias="status")] = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
):
    conditions = [Verification.merchant_id == user.merchant_id]
    if verdict:
        conditions.append(Verification.verdict == verdict.value)
    if status_filter:
        conditions.append(Verification.status == status_filter.value)
    if date_from:
        conditions.append(Verification.created_at >= date_from)
    if date_to:
        conditions.append(Verification.created_at <= date_to)

    total = db.scalar(select(func.count()).select_from(Verification).where(*conditions))
    items = db.scalars(
        select(Verification)
        .where(*conditions)
        .order_by(Verification.created_at.desc(), Verification.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return VerificationPage(
        items=[summary(v) for v in items], total=total, page=page, page_size=page_size
    )


@router.get("/verifications/{verification_id}", response_model=VerificationOut)
def get_verification(verification_id: uuid.UUID, user: MerchantUser, db: DbSession):
    return detail(db, own_verification(db, user, verification_id))


@router.delete("/verifications/{verification_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_verification(
    request: Request, verification_id: uuid.UUID, user: MerchantUser, db: DbSession
):
    """Apaga o ficheiro e os campos. As impressões HMAC ficam para a anti-reutilização."""
    verification = own_verification(db, user, verification_id)
    file_path = verification.file_path
    db.execute(
        delete(Job).where(
            Job.kind == JOB_VERIFY,
            Job.status == JobStatus.QUEUED.value,
            Job.payload["verification_id"].astext == str(verification.id),
        )
    )
    db.delete(verification)
    audit.record(
        db, "verification_deleted", "verification", verification_id, user.id, client_ip(request)
    )
    db.commit()
    delete_stored_files(file_path)


@router.get(
    "/verifications/{verification_id}/record",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_record(verification_id: uuid.UUID, user: MerchantUser, db: DbSession):
    verification = own_verification(db, user, verification_id)
    if verification.status not in FINISHED:
        raise HTTPException(status.HTTP_409_CONFLICT, "A verificação ainda não terminou.")
    signals = db.scalars(select(Signal).where(Signal.verification_id == verification.id)).all()
    return Response(
        build_record(verification, list(signals)),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="tcheka-{verification.id}.pdf"'},
    )


@router.get(
    "/verifications/{verification_id}/ela-map",
    response_class=FileResponse,
    responses={200: {"content": {"image/png": {}}}},
)
def ela_map(verification_id: uuid.UUID, user: MerchantUser, db: DbSession):
    verification = own_verification(db, user, verification_id)
    path = ela_map_path(Path(verification.file_path)) if verification.file_path else None
    if path is None or not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mapa ELA não disponível.")
    return FileResponse(path, media_type="image/png")


ALERT_MESSAGES = {
    "reused_elsewhere": "Um comprovativo que analisou foi apresentado noutro estabelecimento.",
}


@router.get("/alerts", response_model=list[AlertOut], tags=["alertas"])
def list_alerts(user: MerchantUser, db: DbSession):
    alerts = db.scalars(
        select(Alert).where(Alert.merchant_id == user.merchant_id).order_by(Alert.created_at.desc())
    ).all()
    return [
        AlertOut(
            id=a.id,
            kind=a.kind,
            verification_id=a.verification_id,
            message=ALERT_MESSAGES.get(a.kind, "Alerta."),
            created_at=a.created_at,
            read_at=a.read_at,
        )
        for a in alerts
    ]


@router.post("/alerts/{alert_id}/read", status_code=status.HTTP_204_NO_CONTENT, tags=["alertas"])
def mark_alert_read(alert_id: uuid.UUID, user: MerchantUser, db: DbSession):
    alert = db.scalar(
        select(Alert).where(Alert.id == alert_id, Alert.merchant_id == user.merchant_id)
    )
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alerta não encontrado.")
    alert.read_at = alert.read_at or datetime.now(UTC)
    db.commit()

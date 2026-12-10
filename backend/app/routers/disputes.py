import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.config import get_settings
from app.deps import DbSession, MerchantUser, client_ip, limiter
from app.models import AuditLog, Dispute, DisputeStatus, Verdict, Verification
from app.pipeline.checks.iban import InvalidIban, validate_iban
from app.security import iban_hmac

router = APIRouter(prefix="/v1", tags=["contestações"])

OPEN_STATES = (DisputeStatus.OPEN.value, DisputeStatus.IN_REVIEW.value)
CONTESTABLE = (Verdict.SUSPICIOUS.value, Verdict.REUSED.value)


class DisputeIn(BaseModel):
    verification_id: uuid.UUID
    reason: str = Field(min_length=10, max_length=2000)


class PublicDisputeIn(BaseModel):
    iban: str = Field(max_length=40)
    contact: str = Field(min_length=5, max_length=200)
    reason: str = Field(min_length=10, max_length=2000)


class HistoryEntry(BaseModel):
    action: str
    status: str | None
    at: datetime


class DisputeOut(BaseModel):
    id: uuid.UUID
    target_kind: str
    target_id: str
    status: str
    reason: str
    decision: str | None
    decided_at: datetime | None
    created_at: datetime
    history: list[HistoryEntry]


class PublicDisputeOut(BaseModel):
    id: uuid.UUID
    status: str


def history(db: Session, dispute_id: uuid.UUID) -> list[HistoryEntry]:
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.entity == "dispute", AuditLog.entity_id == str(dispute_id))
        .order_by(AuditLog.id)
    ).all()
    return [
        HistoryEntry(action=row.action, status=(row.data or {}).get("status"), at=row.created_at)
        for row in rows
    ]


def dispute_out(db: Session, dispute: Dispute) -> DisputeOut:
    return DisputeOut(
        id=dispute.id,
        target_kind=dispute.target_kind,
        target_id=dispute.target_id,
        status=dispute.status,
        reason=dispute.reason,
        decision=dispute.decision,
        decided_at=dispute.decided_at,
        created_at=dispute.created_at,
        history=history(db, dispute.id),
    )


def ensure_no_open_dispute(db: Session, target_kind: str, target_id: str) -> None:
    if db.scalar(
        select(Dispute.id).where(
            Dispute.target_kind == target_kind,
            Dispute.target_id == target_id,
            Dispute.status.in_(OPEN_STATES),
        )
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe uma contestação em aberto.")


@router.post("/disputes", status_code=status.HTTP_201_CREATED, response_model=DisputeOut)
def create_dispute(request: Request, body: DisputeIn, user: MerchantUser, db: DbSession):
    verification = db.scalar(
        select(Verification).where(
            Verification.id == body.verification_id,
            Verification.merchant_id == user.merchant_id,
        )
    )
    if verification is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Verificação não encontrada.")
    if verification.verdict not in CONTESTABLE:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Só pode contestar um resultado suspeito ou de comprovativo reutilizado.",
        )
    ensure_no_open_dispute(db, "verification", str(verification.id))
    dispute = Dispute(
        target_kind="verification",
        target_id=str(verification.id),
        author_kind="merchant",
        merchant_id=user.merchant_id,
        reason=body.reason,
    )
    db.add(dispute)
    db.flush()
    audit.record(
        db,
        "dispute_created",
        "dispute",
        dispute.id,
        user.id,
        client_ip(request),
        {"status": "open"},
    )
    db.commit()
    db.refresh(dispute)
    return dispute_out(db, dispute)


@router.get("/disputes", response_model=list[DisputeOut])
def list_disputes(user: MerchantUser, db: DbSession):
    disputes = db.scalars(
        select(Dispute)
        .where(Dispute.merchant_id == user.merchant_id)
        .order_by(Dispute.created_at.desc())
    ).all()
    return [dispute_out(db, d) for d in disputes]


@router.get("/disputes/{dispute_id}", response_model=DisputeOut)
def get_dispute(dispute_id: uuid.UUID, user: MerchantUser, db: DbSession):
    dispute = db.scalar(
        select(Dispute).where(Dispute.id == dispute_id, Dispute.merchant_id == user.merchant_id)
    )
    if dispute is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contestação não encontrada.")
    return dispute_out(db, dispute)


@router.post(
    "/public/disputes", status_code=status.HTTP_201_CREATED, response_model=PublicDisputeOut
)
@limiter.limit(lambda: get_settings().public_dispute_rate_limit)
def create_public_dispute(request: Request, body: PublicDisputeIn, db: DbSession):
    """Pedido de revisão do titular de um IBAN denunciado. Não exige conta."""
    try:
        iban = validate_iban(body.iban)
    except InvalidIban as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    target = iban_hmac(iban)
    ensure_no_open_dispute(db, "iban", target)
    dispute = Dispute(
        target_kind="iban",
        target_id=target,
        author_kind="iban_holder",
        contact=body.contact.strip(),
        reason=body.reason,
    )
    db.add(dispute)
    db.flush()
    audit.record(
        db, "dispute_created", "dispute", dispute.id, ip=client_ip(request), data={"status": "open"}
    )
    db.commit()
    return PublicDisputeOut(id=dispute.id, status=dispute.status)

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from app import audit
from app.deps import DbSession, client_ip, require_roles
from app.models import Dispute, DisputeStatus, Report, ReportStatus, Role, User
from app.pipeline.scoring import load_rules
from app.reputation import recompute_reputation
from app.routers.disputes import DisputeOut, dispute_out

router = APIRouter(prefix="/v1/admin", tags=["administração"])
AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]


class AdminDisputeOut(DisputeOut):
    author_kind: str
    merchant_id: uuid.UUID | None
    contact: str | None
    iban_masked: str | None


class DecisionIn(BaseModel):
    status: Literal["accepted", "rejected"]
    decision: str = Field(min_length=5, max_length=2000)


def _get(db: DbSession, dispute_id: uuid.UUID) -> Dispute:
    dispute = db.get(Dispute, dispute_id, with_for_update=True)
    if dispute is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contestação não encontrada.")
    return dispute


def admin_out(db: DbSession, dispute: Dispute) -> AdminDisputeOut:
    masked = None
    if dispute.target_kind == "iban":
        masked = db.scalar(
            select(Report.iban_masked).where(Report.iban_hmac == dispute.target_id).limit(1)
        )
    return AdminDisputeOut(
        **dispute_out(db, dispute).model_dump(),
        author_kind=dispute.author_kind,
        merchant_id=dispute.merchant_id,
        contact=dispute.contact,
        iban_masked=masked,
    )


@router.get("/disputes", response_model=list[AdminDisputeOut])
def list_disputes(
    admin: AdminUser,
    db: DbSession,
    status_filter: Annotated[DisputeStatus | None, Query(alias="status")] = None,
):
    query = select(Dispute).order_by(Dispute.created_at)
    if status_filter:
        query = query.where(Dispute.status == status_filter.value)
    return [admin_out(db, d) for d in db.scalars(query)]


@router.post("/disputes/{dispute_id}/review", response_model=AdminDisputeOut)
def start_review(request: Request, dispute_id: uuid.UUID, admin: AdminUser, db: DbSession):
    dispute = _get(db, dispute_id)
    if dispute.status != DisputeStatus.OPEN.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "A contestação já não está em aberto.")
    dispute.status = DisputeStatus.IN_REVIEW.value
    audit.record(
        db, "dispute_in_review", "dispute", dispute.id, admin.id, client_ip(request),
        {"status": dispute.status},
    )  # fmt: skip
    db.commit()
    return admin_out(db, dispute)


def _annul_reports(db: DbSession, dispute: Dispute) -> set[str]:
    """Contestação aceite anula as denúncias associadas; devolve os IBAN a recalcular."""
    if dispute.target_kind == "verification":
        condition = Report.verification_id == uuid.UUID(dispute.target_id)
    else:
        condition = Report.iban_hmac == dispute.target_id
    affected = set(
        db.scalars(
            select(Report.iban_hmac).where(
                condition, Report.status == ReportStatus.VALID.value, Report.iban_hmac.is_not(None)
            )
        )
    )
    db.execute(
        update(Report)
        .where(condition, Report.status == ReportStatus.VALID.value)
        .values(status=ReportStatus.ANNULLED.value)
    )
    return affected


@router.post("/disputes/{dispute_id}/decide", response_model=AdminDisputeOut)
def decide_dispute(
    request: Request, dispute_id: uuid.UUID, body: DecisionIn, admin: AdminUser, db: DbSession
):
    dispute = _get(db, dispute_id)
    if dispute.status not in (DisputeStatus.OPEN.value, DisputeStatus.IN_REVIEW.value):
        raise HTTPException(status.HTTP_409_CONFLICT, "A contestação já foi decidida.")
    dispute.status = body.status
    dispute.decision = body.decision
    dispute.decided_by = admin.id
    dispute.decided_at = datetime.now(UTC)
    if body.status == DisputeStatus.ACCEPTED.value:
        rules = load_rules()
        for iban_hmac in _annul_reports(db, dispute):
            recompute_reputation(db, rules, iban_hmac)
    audit.record(
        db, "dispute_decided", "dispute", dispute.id, admin.id, client_ip(request),
        {"status": body.status},
    )  # fmt: skip
    db.commit()
    return admin_out(db, dispute)

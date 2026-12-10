import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from app import audit
from app.deps import DbSession, MerchantUser, client_ip
from app.log import mask_iban
from app.models import Report, ReportReason, Verification
from app.pipeline.checks.iban import InvalidIban, validate_iban
from app.pipeline.scoring import load_rules
from app.reputation import recompute_reputation
from app.security import iban_hmac

router = APIRouter(prefix="/v1/reports", tags=["denúncias"])


class ReportIn(BaseModel):
    verification_id: uuid.UUID | None = None
    iban: str | None = Field(default=None, max_length=40)
    reason: ReportReason
    description: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def needs_target(self):
        if self.verification_id is None and not self.iban:
            raise ValueError("Indique a verificação ou o IBAN a denunciar.")
        return self


class ReportOut(BaseModel):
    id: uuid.UUID
    verification_id: uuid.UUID | None
    iban_masked: str | None
    reason: str
    description: str | None
    status: str
    created_at: datetime


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ReportOut)
def create_report(request: Request, body: ReportIn, user: MerchantUser, db: DbSession):
    """Denuncia um comprovativo e/ou o IBAN de origem. O IBAN completo nunca fica guardado."""
    hmac_value = masked = None
    if body.verification_id:
        verification = db.scalar(
            select(Verification).where(
                Verification.id == body.verification_id,
                Verification.merchant_id == user.merchant_id,
            )
        )
        if verification is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Verificação não encontrada.")
        fields = verification.fields or {}
        hmac_value, masked = fields.get("source_iban_hmac"), fields.get("source_iban_masked")
    if body.iban:
        try:
            iban = validate_iban(body.iban)
        except InvalidIban as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
        hmac_value, masked = iban_hmac(iban), mask_iban(iban)

    report = Report(
        merchant_id=user.merchant_id,
        verification_id=body.verification_id,
        iban_hmac=hmac_value,
        iban_masked=masked,
        reason=body.reason.value,
        description=body.description,
    )
    db.add(report)
    db.flush()
    if hmac_value:
        recompute_reputation(db, load_rules(), hmac_value)
    audit.record(db, "report_created", "report", report.id, user.id, client_ip(request))
    db.commit()
    db.refresh(report)
    return report


@router.get("", response_model=list[ReportOut])
def list_reports(user: MerchantUser, db: DbSession):
    return db.scalars(
        select(Report)
        .where(Report.merchant_id == user.merchant_id)
        .order_by(Report.created_at.desc())
    ).all()

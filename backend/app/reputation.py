import math
import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import IbanReputation, Report, ReportStatus, SignalCategory
from app.pipeline.scoring import Rules, Signal


def _reliability(db: Session, merchant_ids: set[uuid.UUID]) -> dict[uuid.UUID, float]:
    # Comerciantes com denúncias anuladas (contestação aceite) pesam menos.
    annulled = dict(
        db.execute(
            select(Report.merchant_id, func.count())
            .where(
                Report.merchant_id.in_(merchant_ids),
                Report.status == ReportStatus.ANNULLED.value,
            )
            .group_by(Report.merchant_id)
        ).all()
    )
    return {merchant_id: 1 / (1 + annulled.get(merchant_id, 0)) for merchant_id in merchant_ids}


def compute_reputation(
    db: Session, rules: Rules, iban_hmac: str, now: datetime | None = None
) -> tuple[float, int, int]:
    """Devolve (pontuação 0-1, denúncias válidas, comerciantes distintos)."""
    config = rules.section("reputation")
    now = now or datetime.now(UTC)
    reports = db.scalars(
        select(Report).where(
            Report.iban_hmac == iban_hmac, Report.status == ReportStatus.VALID.value
        )
    ).all()
    if not reports:
        return 0.0, 0, 0

    reliability = _reliability(db, {report.merchant_id for report in reports})
    by_merchant: dict[uuid.UUID, float] = defaultdict(float)
    for report in reports:
        age_days = (now - report.created_at).total_seconds() / 86400
        decayed = 0.5 ** (max(age_days, 0) / config["half_life_days"])
        # Várias denúncias do mesmo comerciante contam como uma só.
        by_merchant[report.merchant_id] = max(
            by_merchant[report.merchant_id], decayed * reliability[report.merchant_id]
        )

    total = sum(by_merchant.values())
    score = 1 - math.exp(-total / config["saturation"])
    if len(by_merchant) < config["min_distinct_merchants"]:
        score = min(score, config["single_merchant_cap"])
    return round(score, 4), len(reports), len(by_merchant)


def recompute_reputation(db: Session, rules: Rules, iban_hmac: str) -> IbanReputation:
    score, valid_reports, distinct = compute_reputation(db, rules, iban_hmac)
    reputation = db.get(IbanReputation, iban_hmac) or IbanReputation(iban_hmac=iban_hmac)
    reputation.score = score
    reputation.valid_reports = valid_reports
    reputation.distinct_merchants = distinct
    reputation.updated_at = datetime.now(UTC)
    db.add(reputation)
    return reputation


def reputation_signals(db: Session, rules: Rules, iban_hmac: str | None) -> list[Signal]:
    """Entra só como sinal, nunca como bloqueio automático."""
    if iban_hmac is None:
        return []
    score, _, distinct = compute_reputation(db, rules, iban_hmac)
    if score <= 0:
        return []
    return [
        rules.signal(
            "IBAN_REPUTATION",
            SignalCategory.REPUTATION,
            "O IBAN de origem já foi denunciado por comerciantes.",
            confidence=score,
            details={"distinct_merchants": distinct},
        )
    ]

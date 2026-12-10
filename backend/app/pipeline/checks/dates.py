from datetime import datetime, timedelta

from app.models import SignalCategory
from app.pipeline.scoring import Rules, Signal


def check_dates(
    rules: Rules,
    transaction_at: datetime | None,
    uploaded_at: datetime,
    pdf_created_at: datetime | None = None,
) -> list[Signal]:
    if transaction_at is None:
        return []
    config = rules.section("dates")
    signals: list[Signal] = []

    if transaction_at > uploaded_at + timedelta(minutes=config["future_margin_minutes"]):
        signals.append(
            rules.signal(
                "DATE_IN_FUTURE",
                SignalCategory.STRUCTURE,
                "A data da transacção é posterior ao momento em que o comprovativo foi enviado.",
            )
        )
    age = uploaded_at - transaction_at
    if age > timedelta(days=config["max_age_days"]):
        signals.append(
            rules.signal(
                "DATE_TOO_OLD",
                SignalCategory.STRUCTURE,
                f"O comprovativo tem mais de {config['max_age_days']} dias.",
                details={"age_days": age.days},
            )
        )
    margin = timedelta(minutes=config["pdf_creation_margin_minutes"])
    if pdf_created_at is not None and pdf_created_at < transaction_at - margin:
        signals.append(
            rules.signal(
                "PDF_CREATED_BEFORE_TRANSACTION",
                SignalCategory.FORENSIC,
                "O PDF foi criado antes da hora da transacção que descreve.",
            )
        )
    return signals

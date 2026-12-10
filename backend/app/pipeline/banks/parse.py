from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.pipeline.banks.detect import BankTemplate
from app.pipeline.checks.amounts import parse_amount_cents


@dataclass
class ParsedFields:
    """Campos lidos do comprovativo. Só existem em memória; à BD vai a versão minimizada."""

    raw: dict[str, str] = field(default_factory=dict)
    amount: int | None = None
    fee: int | None = None
    fee_tax: int | None = None
    total: int | None = None
    transaction_at: datetime | None = None
    missing: list[str] = field(default_factory=list)

    def get(self, name: str) -> str | None:
        return self.raw.get(name)


def parse_datetime(raw: str, formats: list[str]) -> datetime | None:
    zone = ZoneInfo(get_settings().timezone)
    value = " ".join(raw.split())
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=zone)
        except ValueError:
            continue
    return None


def parse_fields(text: str, template: BankTemplate) -> ParsedFields:
    parsed = ParsedFields()
    for name, pattern in template.fields.items():
        match = pattern.search(text)
        if match:
            parsed.raw[name] = (match.group(1) if match.groups() else match.group(0)).strip()

    for name in ("amount", "fee", "fee_tax", "total"):
        if name in parsed.raw:
            setattr(parsed, name, parse_amount_cents(parsed.raw[name]))
    if "transaction_at" in parsed.raw:
        parsed.transaction_at = parse_datetime(
            parsed.raw["transaction_at"], template.datetime_formats
        )

    converted = {
        "amount": parsed.amount,
        "fee": parsed.fee,
        "fee_tax": parsed.fee_tax,
        "total": parsed.total,
        "transaction_at": parsed.transaction_at,
    }
    parsed.missing = [
        name
        for name in template.required
        if name not in parsed.raw or (name in converted and converted[name] is None)
    ]
    return parsed

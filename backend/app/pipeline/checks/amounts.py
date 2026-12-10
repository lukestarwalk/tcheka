import re

from app.models import SignalCategory
from app.pipeline.scoring import Rules, Signal

AMOUNT_RE = re.compile(r"^(?P<int>\d{1,3}(?:[.\s]\d{3})*|\d+),(?P<dec>\d{2})$")
TOLERANCE_CENTS = 1


def parse_amount_cents(raw: str) -> int | None:
    """'1.250.000,00 Kz' ou '1 250 000,00 AOA' -> 125000000. Nunca passa por float."""
    cleaned = re.sub(r"(?i)\s*(kz|kwanzas?|aoa)\s*$", "", raw.strip()).replace(" ", " ")
    cleaned = cleaned.strip()
    match = AMOUNT_RE.match(cleaned)
    if not match:
        return None
    integer = re.sub(r"[.\s]", "", match["int"])
    return int(integer) * 100 + int(match["dec"])


def check_amounts(
    rules: Rules,
    amount: int | None,
    fee: int | None,
    fee_tax: int | None,
    total: int | None,
    fee_has_tax: bool,
) -> list[Signal]:
    if amount is None or total is None:
        return []
    expected = amount + (fee or 0) + ((fee_tax or 0) if fee_has_tax else 0)
    if abs(expected - total) <= TOLERANCE_CENTS:
        return []
    return [
        rules.signal(
            "AMOUNTS_INCONSISTENT",
            SignalCategory.STRUCTURE,
            "O valor, a comissão e o total do comprovativo não batem certo.",
            details={"difference_cents": total - expected},
        )
    ]

from app.models import SignalCategory
from app.pipeline.scoring import Rules, Signal


def check_beneficiary(
    rules: Rules,
    dest_iban_hmac: str | None,
    merchant_ibans: set[str],
    expected_iban_hmac: str | None,
) -> list[Signal]:
    """Compara o IBAN de destino com as contas do comerciante (por HMAC, nunca em claro)."""
    allowed = {expected_iban_hmac} if expected_iban_hmac else merchant_ibans
    if not allowed or dest_iban_hmac is None or dest_iban_hmac in allowed:
        return []
    message = (
        "O IBAN de destino não é a conta indicada para esta verificação."
        if expected_iban_hmac
        else "O IBAN de destino não é nenhuma das contas de recebimento registadas."
    )
    return [rules.signal("BENEFICIARY_NOT_REGISTERED", SignalCategory.STRUCTURE, message)]


def check_expected_amount(rules: Rules, amount: int | None, expected: int | None) -> list[Signal]:
    if expected is None or amount is None or amount == expected:
        return []
    return [
        rules.signal(
            "EXPECTED_AMOUNT_MISMATCH",
            SignalCategory.STRUCTURE,
            "O valor do comprovativo é diferente do valor esperado.",
            details={"difference_cents": amount - expected},
        )
    ]

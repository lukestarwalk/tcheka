from app.models import SignalCategory
from app.pipeline.checks.iban import bank_code
from app.pipeline.scoring import Rules, Signal


def check_bank_match(rules: Rules, template_code: str, source_iban: str | None) -> list[Signal]:
    # Sem IBAN de origem (ex.: transferência por telefone) não há nada a comparar;
    # se o template o exigir, a falta já conta como campo obrigatório em falta.
    if source_iban is None or bank_code(source_iban) == template_code:
        return []
    return [
        rules.signal(
            "BANK_MISMATCH",
            SignalCategory.STRUCTURE,
            "O banco do IBAN de origem não corresponde ao banco que emitiu o comprovativo.",
            details={"iban_bank_code": bank_code(source_iban), "template_bank_code": template_code},
        )
    ]

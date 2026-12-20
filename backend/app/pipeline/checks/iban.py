import re

from app.models import SignalCategory
from app.pipeline.scoring import Rules, Signal

IBAN_LENGTH = 25


class InvalidIban(ValueError):
    pass


def normalize_iban(raw: str) -> str:
    return re.sub(r"\s+", "", raw).upper()


def _mod97(digits: str) -> int:
    # Por blocos (resto anterior + 7 dígitos), para não depender de inteiros gigantes.
    remainder = 0
    for start in range(0, len(digits), 7):
        remainder = int(f"{remainder}{digits[start : start + 7]}") % 97
    return remainder


def validate_iban(raw: str) -> str:
    """Devolve o IBAN normalizado ou levanta InvalidIban com a razão em português."""
    iban = normalize_iban(raw)
    if not iban.startswith("AO"):
        raise InvalidIban("O IBAN tem de ser angolano (começar por AO).")
    if len(iban) != IBAN_LENGTH:
        raise InvalidIban(f"O IBAN angolano tem {IBAN_LENGTH} caracteres.")
    if not iban[2:].isdigit():
        raise InvalidIban("Depois de AO, o IBAN só pode ter dígitos.")

    rearranged = iban[4:] + iban[:4]
    digits = "".join(str(int(char, 36)) for char in rearranged)
    if _mod97(digits) != 1:
        raise InvalidIban("Os dígitos de controlo do IBAN não batem certo.")
    return iban


def bank_code(iban: str) -> str:
    return iban[4:8]


def check_extracted_ibans(rules: Rules, raw: dict[str, str]) -> tuple[dict[str, str], list[Signal]]:
    """Valida os IBAN lidos do comprovativo; devolve os válidos (normalizados) e os sinais."""
    valid: dict[str, str] = {}
    signals: list[Signal] = []
    labels = {"source_iban": "de origem", "dest_iban": "de destino"}
    for name, label in labels.items():
        if name not in raw:
            continue
        try:
            valid[name] = validate_iban(raw[name])
        except InvalidIban as exc:
            signals.append(
                rules.signal(
                    "IBAN_INVALID",
                    SignalCategory.STRUCTURE,
                    f"O IBAN {label} do comprovativo não é válido. {exc}",
                    details={"field": name},
                )
            )
    return valid, signals

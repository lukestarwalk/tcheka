from app.models import SignalCategory
from app.pipeline.extract.document import Word
from app.pipeline.scoring import Rules, Signal

CRITICAL_FIELDS = (
    "amount",
    "total",
    "transaction_at",
    "reference",
    "source_iban",
    "dest_iban",
    "dest_name",
)
SIZE_TOLERANCE = 0.3


def words_for_value(words: list[Word], value: str) -> list[Word]:
    tokens = set(value.split())
    return [word for word in words if word.text in tokens]


def field_words(words: list[Word], raw: dict[str, str]) -> dict[str, list[Word]]:
    return {name: words_for_value(words, raw[name]) for name in CRITICAL_FIELDS if name in raw}


def check_pdf_fonts(
    rules: Rules, fields: dict[str, list[Word]], expected_fonts: list[str]
) -> list[Signal]:
    """Num PDF, cada campo usa uma só fonte (com o mesmo prefixo de subset) e um só tamanho."""
    signals: list[Signal] = []
    for name, words in fields.items():
        chars = [char for word in words for char in word.chars if char.fontname]
        if not chars:
            continue
        fonts = {char.fontname for char in chars}
        sizes = [char.size or 0 for char in chars]
        mixed = len(fonts) > 1 or max(sizes) - min(sizes) > SIZE_TOLERANCE
        base_names = {font.split("+", 1)[-1] for font in fonts}
        unexpected = bool(expected_fonts) and not base_names <= set(expected_fonts)
        if mixed or unexpected:
            signals.append(
                rules.signal(
                    "FONT_MISMATCH_IN_FIELD",
                    SignalCategory.FORENSIC,
                    "Um campo do comprovativo tem caracteres com uma fonte diferente da "
                    "dos restantes.",
                    confidence=1.0 if mixed else 0.7,
                    details={"field": name, "fonts": sorted(fonts)},
                )
            )
    return signals

import re
from typing import Any

from app.models import SignalCategory
from app.pipeline.scoring import Rules, Signal


def normalize_reference(raw: str) -> str:
    return re.sub(r"\s+", "", raw).upper()


def check_reference(rules: Rules, reference: str | None, fmt: dict[str, Any]) -> list[Signal]:
    """Formato por banco, definido no template. Formato por confirmar não gera sinal."""
    if reference is None or not fmt.get("confirmed") or not fmt.get("pattern"):
        return []
    value = normalize_reference(reference)
    ok = re.fullmatch(fmt["pattern"], value) is not None
    if ok and fmt.get("length"):
        ok = len(value) == int(fmt["length"])
    if ok and fmt.get("prefixes"):
        ok = value.startswith(tuple(fmt["prefixes"]))
    if ok:
        return []
    return [
        rules.signal(
            "REFERENCE_FORMAT",
            SignalCategory.STRUCTURE,
            "A referência não tem o formato usado por este banco.",
            details={"length": len(value)},
        )
    ]

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.config import get_settings
from app.models import SignalCategory, Verdict, VerificationStatus


@dataclass
class Signal:
    code: str
    category: SignalCategory
    weight: int
    confidence: float
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def strength(self) -> float:
        return self.weight / 100 * self.confidence


@dataclass
class Rules:
    version: str
    suspicious_threshold: float
    top_reasons: int
    hard_rules: set[str]
    weights: dict[str, int]
    raw: dict[str, Any]

    def section(self, name: str) -> dict[str, Any]:
        return self.raw.get(name, {})

    def signal(
        self,
        code: str,
        category: SignalCategory,
        message: str,
        confidence: float = 1.0,
        details: dict[str, Any] | None = None,
        weight: int | None = None,
    ) -> Signal:
        return Signal(
            code=code,
            category=category,
            weight=self.weights[code] if weight is None else weight,
            confidence=round(min(max(confidence, 0.0), 1.0), 3),
            message=message,
            details=details or {},
        )


def parse_rules(raw: dict[str, Any]) -> Rules:
    return Rules(
        version=str(raw["version"]),
        suspicious_threshold=float(raw["suspicious_threshold"]),
        top_reasons=int(raw.get("top_reasons", 5)),
        hard_rules=set(raw.get("hard_rules", [])),
        weights={code: int(weight) for code, weight in raw["weights"].items()},
        raw=raw,
    )


@lru_cache
def load_rules(path: Path | None = None) -> Rules:
    path = path or get_settings().rules_path
    return parse_rules(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass
class Decision:
    status: VerificationStatus
    verdict: Verdict | None
    score: float
    reasons: list[str]


def noisy_or(signals: list[Signal]) -> float:
    remaining = 1.0
    for signal in signals:
        remaining *= 1 - signal.strength
    return round(1 - remaining, 4)


def top_reasons(signals: list[Signal], limit: int) -> list[str]:
    relevant = sorted((s for s in signals if s.weight > 0), key=lambda s: -s.strength)
    return [s.message for s in relevant[:limit]]


def decide(
    rules: Rules,
    signals: list[Signal],
    *,
    reused: bool,
    readable: bool,
    cryptographic_proof: bool,
) -> Decision:
    """Ordem da secção 5.6: reutilização, legibilidade, regras duras, prova, pontuação."""
    score = noisy_or(signals)
    reasons = top_reasons(signals, rules.top_reasons)

    if reused:
        return Decision(VerificationStatus.DONE, Verdict.REUSED, score, reasons)
    if not readable:
        return Decision(VerificationStatus.UNREADABLE, None, score, reasons)
    if any(s.code in rules.hard_rules and s.weight > 0 for s in signals):
        return Decision(VerificationStatus.DONE, Verdict.SUSPICIOUS, score, reasons)
    # A prova criptográfica só vale se o resto não apontar para suspeita.
    if score >= rules.suspicious_threshold:
        return Decision(VerificationStatus.DONE, Verdict.SUSPICIOUS, score, reasons)
    if cryptographic_proof:
        return Decision(VerificationStatus.DONE, Verdict.ISSUED_BY_BANK, score, reasons)
    return Decision(VerificationStatus.DONE, Verdict.CONSISTENT, score, reasons)

"""Matriz de confusão do motor de risco num conjunto rotulado.

Uso: python -m scripts.eval_samples <pasta com labels.json> [pasta de templates]
labels.json: {"ficheiro": "genuine" | "tampered"}. Positivo = veredito suspicious ou reused.
Precisa da BD (DATABASE_URL) para as consultas de reutilização; não grava nada.
"""

import hashlib
import json
import sys
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from app.db import get_sessionmaker
from app.models import Verdict, Verification, VerificationStatus
from app.pipeline.banks.detect import load_templates
from app.pipeline.extract.ocr import OcrUnavailable
from app.pipeline.intake import detect_kind
from app.pipeline.runner import analyse
from app.pipeline.scoring import load_rules

POSITIVE = {Verdict.SUSPICIOUS.value, Verdict.REUSED.value}


def predict(db, rules, templates, path: Path) -> str:
    data = path.read_bytes()
    verification = Verification(
        id=uuid.uuid4(),
        merchant_id=uuid.uuid4(),
        file_kind=detect_kind(data),
        file_sha256=hashlib.sha256(data).hexdigest(),
        file_size=len(data),
        created_at=datetime.now(UTC),
    )
    try:
        decision, *_ = analyse(db, rules, verification, data, templates)
    finally:
        db.rollback()
    if decision.status == VerificationStatus.UNREADABLE:
        return "unreadable"
    return "tampered" if decision.verdict and decision.verdict.value in POSITIVE else "genuine"


def evaluate(folder: Path, templates_dir: Path | None = None) -> tuple[Counter, list[str]]:
    labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    rules, templates = load_rules(), load_templates(templates_dir)
    counts: Counter = Counter()
    errors: list[str] = []
    with get_sessionmaker()() as db:
        for name, expected in sorted(labels.items()):
            try:
                predicted = predict(db, rules, templates, folder / name)
            except OcrUnavailable:
                counts["skipped_no_ocr"] += 1
                continue
            counts[(expected, predicted)] += 1
            if predicted != expected:
                errors.append(f"{name}: esperado {expected}, obtido {predicted}")
    return counts, errors


def report(counts: Counter) -> str:
    tp, fn = counts[("tampered", "tampered")], counts[("tampered", "genuine")]
    fp, tn = counts[("genuine", "tampered")], counts[("genuine", "genuine")]
    unreadable = counts[("genuine", "unreadable")] + counts[("tampered", "unreadable")]
    lines = [
        "                 previsto adulterado   previsto genuíno",
        f"real adulterado  {tp:>19}   {fn:>16}",
        f"real genuíno     {fp:>19}   {tn:>16}",
        f"ilegíveis: {unreadable}   sem OCR (saltados): {counts['skipped_no_ocr']}",
    ]
    if tp + fn:
        lines.append(f"taxa de falsos negativos: {fn / (tp + fn):.1%}")
    if fp + tn:
        lines.append(f"taxa de falsos positivos: {fp / (fp + tn):.1%}")
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        sys.exit(1)
    result, mistakes = evaluate(
        Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) == 3 else None
    )
    print(report(result))
    for line in mistakes:
        print(line)

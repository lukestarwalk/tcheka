"""Precisão da extracção por campo e por banco, com ground truth.

Uso: python -m scripts.eval_ocr <pasta> [pasta de templates]
Cada comprovativo <nome>.pdf|png|jpg tem ao lado <nome>.json com o banco e os campos esperados:
{"bank_code": "...", "reference": "...", "amount_cents": 0, "total_cents": 0,
 "transaction_at": "dd/mm/aaaa hh:mm", "dest_iban": "AO..."}
Os comprovativos reais ficam em samples/, fora do repositório.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

from app.pipeline.banks.detect import detect_bank, load_templates
from app.pipeline.banks.parse import parse_fields
from app.pipeline.checks.iban import normalize_iban
from app.pipeline.checks.reference import normalize_reference
from app.pipeline.intake import detect_kind
from app.pipeline.runner import extract_document

EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}


def extracted_values(path: Path, templates) -> dict:
    data = path.read_bytes()
    document = extract_document(data, detect_kind(data))
    template = detect_bank(document.text, templates)
    if template is None:
        return {"bank_code": None}
    parsed = parse_fields(document.text, template)
    return {
        "bank_code": template.code,
        "reference": normalize_reference(parsed.get("reference") or "") or None,
        "amount_cents": parsed.amount,
        "total_cents": parsed.total,
        "transaction_at": parsed.transaction_at.strftime("%d/%m/%Y %H:%M")
        if parsed.transaction_at
        else None,
        "dest_iban": normalize_iban(parsed.get("dest_iban") or "") or None,
    }


def normalized_truth(truth: dict) -> dict:
    values = dict(truth)
    if values.get("reference"):
        values["reference"] = normalize_reference(values["reference"])
    if values.get("dest_iban"):
        values["dest_iban"] = normalize_iban(values["dest_iban"])
    return values


def evaluate(folder: Path, templates_dir: Path | None = None) -> dict[str, dict[str, list[int]]]:
    """Devolve {banco: {campo: [certos, total]}}."""
    templates = load_templates(templates_dir)
    scores: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for path in sorted(folder.rglob("*")):
        truth_path = path.with_suffix(".json")
        if path.suffix.lower() not in EXTENSIONS or not truth_path.exists():
            continue
        truth = normalized_truth(json.loads(truth_path.read_text(encoding="utf-8")))
        got = extracted_values(path, templates)
        bank = truth.get("bank_code", "?")
        for name, expected in truth.items():
            scores[bank][name][1] += 1
            scores[bank][name][0] += int(got.get(name) == expected)
    return scores


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        sys.exit(1)
    result = evaluate(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) == 3 else None)
    for bank, fields in sorted(result.items()):
        print(f"banco {bank}")
        for name, (right, total) in sorted(fields.items()):
            print(f"  {name:<16} {right}/{total} ({right / total:.0%})")

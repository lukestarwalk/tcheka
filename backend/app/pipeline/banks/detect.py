import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.config import get_settings

REQUIRED_KEYS = {"code", "name", "short_name", "detect", "fields", "required"}
KNOWN_FIELDS = {
    "reference",
    "amount",
    "fee",
    "fee_tax",
    "total",
    "transaction_at",
    "source_iban",
    "dest_iban",
    "source_name",
    "dest_name",
}


class TemplateError(ValueError):
    pass


@dataclass
class BankTemplate:
    code: str
    name: str
    short_name: str
    anchors: list[str]
    min_anchors: int
    fields: dict[str, re.Pattern[str]]
    required: list[str]
    datetime_formats: list[str]
    confirmed: bool = False
    reference_format: dict[str, Any] = field(default_factory=dict)
    fee_has_tax: bool = False
    expected_producers: list[str] = field(default_factory=list)
    expected_fonts: list[str] = field(default_factory=list)
    expects_text_layer: bool = False

    def matches(self, text: str) -> int:
        upper = text.upper()
        return sum(1 for anchor in self.anchors if anchor.upper() in upper)


def parse_template(raw: dict[str, Any], source: str = "") -> BankTemplate:
    missing = REQUIRED_KEYS - raw.keys()
    if missing:
        raise TemplateError(f"{source}: faltam as chaves {sorted(missing)}")
    unknown = set(raw["fields"]) - KNOWN_FIELDS
    if unknown:
        raise TemplateError(f"{source}: campos desconhecidos {sorted(unknown)}")
    if not set(raw["required"]) <= set(raw["fields"]):
        raise TemplateError(f"{source}: campos obrigatórios sem regex")
    code = str(raw["code"])
    if not re.fullmatch(r"\d{4}", code):
        raise TemplateError(f"{source}: o código do banco tem 4 dígitos")
    return BankTemplate(
        code=code,
        name=raw["name"],
        short_name=raw["short_name"],
        anchors=list(raw["detect"]),
        min_anchors=int(raw.get("min_anchors", 1)),
        fields={
            name: re.compile(pattern, re.IGNORECASE | re.MULTILINE)
            for name, pattern in raw["fields"].items()
        },
        required=list(raw["required"]),
        datetime_formats=list(raw.get("datetime_formats", ["%d/%m/%Y %H:%M"])),
        confirmed=bool(raw.get("confirmed", False)),
        reference_format=dict(raw.get("reference_format") or {}),
        fee_has_tax=bool(raw.get("fee_has_tax", False)),
        expected_producers=[p.lower() for p in raw.get("expected_producers", [])],
        expected_fonts=list(raw.get("expected_fonts", [])),
        expects_text_layer=bool(raw.get("expects_text_layer", False)),
    )


def load_templates(folder: Path | None = None) -> list[BankTemplate]:
    folder = folder or get_settings().templates_dir
    return [
        parse_template(yaml.safe_load(path.read_text(encoding="utf-8")), path.name)
        for path in sorted(folder.glob("*.yaml"))
    ]


def detect_bank(text: str, templates: list[BankTemplate]) -> BankTemplate | None:
    best, best_hits = None, 0
    for template in templates:
        hits = template.matches(text)
        if hits >= template.min_anchors and hits > best_hits:
            best, best_hits = template, hits
    return best

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.pipeline.banks.detect import TemplateError, detect_bank, load_templates, parse_template
from app.pipeline.banks.parse import parse_fields
from app.pipeline.extract.pdf_text import extract_pdf_words
from scripts.make_samples import ReceiptData, format_iban, make_pdf

from conftest import FIXTURES

LUANDA = ZoneInfo("Africa/Luanda")


@pytest.fixture
def templates():
    return load_templates(FIXTURES / "templates")


def test_production_templates_folder_has_no_invented_banks():
    from app.config import BASE_DIR

    assert load_templates(BASE_DIR / "app" / "pipeline" / "banks" / "templates") == []


def test_detects_bank_by_anchors(templates):
    text, _ = extract_pdf_words(make_pdf(ReceiptData()))
    assert detect_bank(text, templates).code == "9999"
    assert detect_bank("Banco qualquer\nComprovativo", templates) is None


def test_parses_all_fields(templates):
    data = ReceiptData(
        reference="TST0000012345",
        when=datetime(2026, 12, 5, 14, 22, tzinfo=LUANDA),
        amount_cents=125_000_000,
        fee_cents=50_000,
    )
    text, _ = extract_pdf_words(make_pdf(data))
    parsed = parse_fields(text, templates[0])

    assert parsed.missing == []
    assert parsed.get("reference") == "TST0000012345"
    assert parsed.amount == 125_000_000
    assert parsed.fee == 50_000
    assert parsed.total == 125_050_000
    assert parsed.transaction_at == datetime(2026, 12, 5, 14, 22, tzinfo=LUANDA)
    assert parsed.get("dest_iban") == format_iban(data.dest_iban)
    assert parsed.get("dest_name") == "Loja Exemplo Ficticia"


def test_reports_missing_required_fields(templates):
    parsed = parse_fields("BANCO FICTICIO DE TESTES\nValor: 10,00", templates[0])
    assert set(parsed.missing) == {"reference", "total", "transaction_at", "dest_iban"}


def test_unparseable_amount_counts_as_missing(templates):
    text = "Referencia: TST0000012345\nData: 05/12/2026 14:22\nValor: 1,0\nTotal: 2,00\n"
    text += "IBAN beneficiario: AO06 0044 0000 6729 5030 1010 2"
    assert "amount" in parse_fields(text, templates[0]).missing


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"code": "12"}, "4 dígitos"),
        ({"fields": {"cor": "x"}}, "desconhecidos"),
        ({"required": ["total"]}, "sem regex"),
    ],
)
def test_template_schema_is_validated(change, message):
    raw = {
        "code": "9999",
        "name": "x",
        "short_name": "x",
        "detect": ["X"],
        "fields": {"amount": "Valor: (.+)"},
        "required": ["amount"],
    }
    with pytest.raises(TemplateError, match=message):
        parse_template({**raw, **change}, "teste.yaml")

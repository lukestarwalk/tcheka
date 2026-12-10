import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from PIL import Image

from app.pipeline.checks.amounts import check_amounts, parse_amount_cents
from app.pipeline.checks.bank_match import check_bank_match
from app.pipeline.checks.beneficiary import check_beneficiary, check_expected_amount
from app.pipeline.checks.dates import check_dates
from app.pipeline.checks.fonts import check_pdf_fonts, field_words
from app.pipeline.checks.iban import check_extracted_ibans
from app.pipeline.checks.metadata import (
    check_image_metadata,
    check_pdf_metadata,
    read_pdf_metadata,
)
from app.pipeline.checks.pdf_structure import check_pdf_structure, count_revisions
from app.pipeline.checks.reference import check_reference
from app.pipeline.extract.pdf_text import extract_pdf_words
from scripts.make_samples import (
    ReceiptData,
    add_incremental_update,
    format_money,
    make_iban,
    make_pdf,
)

LUANDA = ZoneInfo("Africa/Luanda")
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=LUANDA)


def codes(signals):
    return [signal.code for signal in signals]


@pytest.mark.parametrize(
    ("raw", "cents"),
    [
        ("1.250.000,00 Kz", 125_000_000),
        ("1 250 000,00 AOA", 125_000_000),
        ("1250000,00", 125_000_000),
        ("500,05", 50_005),
        ("0,01 kz", 1),
        ("1.250.000.00", None),
        ("12,5", None),
        ("abc", None),
    ],
)
def test_parse_amount_cents(raw, cents):
    assert parse_amount_cents(raw) == cents


def test_amounts_consistent_within_one_cent(rules):
    assert check_amounts(rules, 10_000, 500, None, 10_500, False) == []
    assert check_amounts(rules, 10_000, 500, None, 10_501, False) == []
    assert codes(check_amounts(rules, 10_000, 500, None, 10_600, False)) == ["AMOUNTS_INCONSISTENT"]


def test_fee_tax_only_counts_when_template_says_so(rules):
    assert check_amounts(rules, 10_000, 500, 70, 10_570, True) == []
    assert codes(check_amounts(rules, 10_000, 500, 70, 10_570, False)) == ["AMOUNTS_INCONSISTENT"]


def test_amounts_without_total_give_no_signal(rules):
    assert check_amounts(rules, 10_000, 500, None, None, False) == []


def test_extracted_ibans(rules):
    good = make_iban("9999", "0001", "00000012345")
    valid, signals = check_extracted_ibans(
        rules, {"source_iban": good, "dest_iban": good[:-1] + "9"}
    )
    assert valid == {"source_iban": good}
    assert codes(signals) == ["IBAN_INVALID"]
    assert signals[0].details == {"field": "dest_iban"}


def test_bank_match(rules):
    iban = make_iban("9999", "0001", "00000012345")
    assert check_bank_match(rules, "9999", iban) == []
    assert check_bank_match(rules, "9999", None) == []
    signal = check_bank_match(rules, "1234", iban)[0]
    assert signal.code == "BANK_MISMATCH"
    assert signal.details == {"iban_bank_code": "9999", "template_bank_code": "1234"}


def test_beneficiary(rules):
    assert check_beneficiary(rules, "h1", {"h1", "h2"}, None) == []
    assert codes(check_beneficiary(rules, "h3", {"h1"}, None)) == ["BENEFICIARY_NOT_REGISTERED"]
    assert codes(check_beneficiary(rules, "h2", {"h1", "h2"}, "h1")) == [
        "BENEFICIARY_NOT_REGISTERED"
    ]
    # Sem contas registadas ou sem IBAN de destino não há comparação.
    assert check_beneficiary(rules, "h3", set(), None) == []
    assert check_beneficiary(rules, None, {"h1"}, None) == []


def test_expected_amount(rules):
    assert check_expected_amount(rules, 1000, None) == []
    assert check_expected_amount(rules, 1000, 1000) == []
    signal = check_expected_amount(rules, 1000, 1500)[0]
    assert (signal.code, signal.details) == ("EXPECTED_AMOUNT_MISMATCH", {"difference_cents": -500})


def test_reference_format(rules):
    fmt = {"pattern": r"^TST\d{10}$", "confirmed": True}
    assert check_reference(rules, "tst 0000012345", fmt) == []
    assert codes(check_reference(rules, "TST12", fmt)) == ["REFERENCE_FORMAT"]
    assert codes(check_reference(rules, "TST0000012345", {**fmt, "prefixes": ["XYZ"]})) == [
        "REFERENCE_FORMAT"
    ]


def test_unconfirmed_reference_format_gives_no_signal(rules):
    assert check_reference(rules, "qualquer", {"pattern": "^X$", "confirmed": False}) == []
    assert check_reference(rules, "qualquer", {}) == []


def test_dates(rules):
    assert check_dates(rules, NOW - timedelta(hours=1), NOW) == []
    assert check_dates(rules, NOW + timedelta(minutes=5), NOW) == []
    assert codes(check_dates(rules, NOW + timedelta(hours=1), NOW)) == ["DATE_IN_FUTURE"]
    old = check_dates(rules, NOW - timedelta(days=31), NOW)
    assert codes(old) == ["DATE_TOO_OLD"]
    assert old[0].weight < 20
    created_before = check_dates(rules, NOW - timedelta(hours=1), NOW, NOW - timedelta(hours=3))
    assert codes(created_before) == ["PDF_CREATED_BEFORE_TRANSACTION"]
    assert check_dates(rules, None, NOW) == []


def test_pdf_metadata_editor_and_unexpected_producer(rules):
    genuine = read_pdf_metadata(make_pdf(ReceiptData()))
    assert check_pdf_metadata(rules, genuine, ["bft sistema"]) == []

    edited = read_pdf_metadata(make_pdf(ReceiptData(), producer="iLovePDF"))
    found = check_pdf_metadata(rules, edited, ["bft sistema"])
    assert codes(found) == ["EDITOR_IN_METADATA", "PRODUCER_UNEXPECTED"]
    assert found[0].details == {"editor": "ilovepdf"}


def test_pdf_modified_after_creation(rules):
    metadata = {
        "producer": "BFT Sistema",
        "created_at": NOW,
        "modified_at": NOW + timedelta(hours=2),
        "xmp_agents": [],
    }
    assert codes(check_pdf_metadata(rules, metadata, [])) == ["PDF_MODIFIED_AFTER_CREATION"]
    metadata["modified_at"] = NOW + timedelta(minutes=1)
    assert check_pdf_metadata(rules, metadata, []) == []


def test_xmp_history_with_editor(rules):
    metadata = {"producer": "BFT Sistema", "xmp_agents": ["Adobe Photoshop 25.0"]}
    assert codes(check_pdf_metadata(rules, metadata, [])) == []
    metadata["xmp_agents"] = ["Sejda PDF Desktop"]
    assert codes(check_pdf_metadata(rules, metadata, [])) == ["EDITOR_IN_METADATA"]


def image_with_exif(kind: str, **tags) -> bytes:
    image = Image.new("RGB", (50, 50), "white")
    exif = Image.Exif()
    for tag, value in tags.items():
        exif[int(tag[1:], 16)] = value
    buffer = io.BytesIO()
    image.save(buffer, "PNG" if kind == "png" else "JPEG", exif=exif)
    return buffer.getvalue()


def test_image_metadata(rules):
    assert check_image_metadata(rules, image_with_exif("jpg"), "jpg") == []
    edited = image_with_exif("jpg", x0131="Adobe Photoshop 25.0 (Windows)")
    assert codes(check_image_metadata(rules, edited, "jpg")) == ["EDITOR_IN_METADATA"]
    camera_png = image_with_exif("png", x010F="Canon", x0110="EOS 80D")
    assert codes(check_image_metadata(rules, camera_png, "png")) == ["CAMERA_EXIF_ON_SCREENSHOT"]
    camera_jpg = image_with_exif("jpg", x010F="Canon")
    assert check_image_metadata(rules, camera_jpg, "jpg") == []


def test_pdf_structure_genuine(rules):
    pdf = make_pdf(ReceiptData())
    assert count_revisions(pdf) == 1
    assert check_pdf_structure(rules, pdf, True, True) == []


def test_pdf_incremental_update(rules):
    pdf = add_incremental_update(make_pdf(ReceiptData()))
    assert count_revisions(pdf) == 2
    assert codes(check_pdf_structure(rules, pdf, True, True)) == ["PDF_INCREMENTAL_UPDATE"]


def test_linearized_pdf_is_not_an_update():
    pdf = b"%PDF-1.5\n1 0 obj << /Linearized 1 >> endobj\n%%EOF\nxx\n%%EOF\n"
    assert count_revisions(pdf) == 1


def test_text_hidden_under_white_rectangle_is_detected_and_ignored(rules):
    data = ReceiptData(amount_cents=12_500_000)
    pdf = make_pdf(data, tamper="rect")
    found = codes(check_pdf_structure(rules, pdf, True, True))
    assert "TEXT_HIDDEN_UNDER_RECT" in found
    assert "TEXT_OVERLAPPING" in found
    text, _ = extract_pdf_words(pdf)
    # Só fica o texto visível, como num leitor de PDF.
    assert f"Valor: {format_money(data.amount_cents * 10)} Kz" in text
    assert format_money(data.amount_cents) + " " not in text


def test_pdf_without_text_layer_when_bank_expects_text(rules):
    pdf = make_pdf(ReceiptData())
    assert codes(check_pdf_structure(rules, pdf, False, True)) == ["PDF_NO_TEXT_LAYER"]
    assert check_pdf_structure(rules, pdf, False, False) == []


def test_font_mismatch_in_amount(rules):
    data = ReceiptData()
    raw = {"amount": format_money(data.amount_cents), "reference": data.reference}

    _, genuine_words = extract_pdf_words(make_pdf(data))
    assert check_pdf_fonts(rules, field_words(genuine_words, raw), []) == []

    _, tampered_words = extract_pdf_words(make_pdf(data, tamper="font"))
    signals = check_pdf_fonts(rules, field_words(tampered_words, raw), [])
    assert codes(signals) == ["FONT_MISMATCH_IN_FIELD"]
    assert signals[0].details == {"field": "amount", "fonts": ["Courier", "Courier-Bold"]}


def test_unexpected_font_for_bank(rules):
    data = ReceiptData()
    raw = {"reference": data.reference}
    _, words = extract_pdf_words(make_pdf(data))
    signals = check_pdf_fonts(rules, field_words(words, raw), ["Arial"])
    assert codes(signals) == ["FONT_MISMATCH_IN_FIELD"]
    assert signals[0].confidence == 0.7

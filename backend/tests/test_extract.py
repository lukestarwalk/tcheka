import io

import pytest
from PIL import Image, ImageDraw, ImageFilter

from app.pipeline.extract.ocr import OcrUnavailable, ocr_image
from app.pipeline.extract.pdf_text import extract_pdf_words
from app.pipeline.extract.qr import read_qr
from app.pipeline.extract.render import render_pdf
from app.pipeline.runner import extract_document
from scripts.make_samples import ReceiptData, make_image, make_pdf, make_qr_image, render_image

from conftest import needs_tesseract, tesseract_ready


def scanned_pdf() -> bytes:
    image, _ = render_image(ReceiptData())
    buffer = io.BytesIO()
    image.save(buffer, "PDF", resolution=150)
    return buffer.getvalue()


def test_pdf_text_has_positions_and_fonts():
    text, words = extract_pdf_words(make_pdf(ReceiptData(amount_cents=12_500_000)))
    assert "Valor: 125.000,00 Kz" in text
    amount = next(w for w in words if w.text == "125.000,00")
    assert amount.x1 > amount.x0 and amount.bottom > amount.top
    assert {c.fontname for c in amount.chars} == {"Courier"}


def test_pdf_with_text_layer_does_not_need_ocr():
    document = extract_document(make_pdf(ReceiptData()), "pdf")
    assert document.has_text_layer
    assert not document.ocr_used
    assert len(document.images) == 1
    assert document.pdf_metadata["producer"] == "BFT Sistema"


def test_render_pdf_pages():
    images = render_pdf(make_pdf(ReceiptData()))
    assert images[0].width > 1000


def test_scanned_pdf_without_tesseract_raises_technical_error():
    if tesseract_ready():
        pytest.skip("o Tesseract está instalado")
    with pytest.raises(OcrUnavailable):
        extract_document(scanned_pdf(), "pdf")


@needs_tesseract
def test_scanned_pdf_is_read_with_ocr():
    document = extract_document(scanned_pdf(), "pdf")
    assert not document.has_text_layer
    assert document.ocr_used
    assert "TRANSFERENCIA" in document.text.upper()
    assert document.ocr_confidence and document.ocr_confidence > 0.5


@needs_tesseract
def test_ocr_on_image_returns_boxes_in_original_coordinates():
    jpeg, words = make_image(ReceiptData())
    image = Image.open(io.BytesIO(jpeg))
    result = ocr_image(image)
    found = {w.text for w in result.words}
    assert "BANCO" in found
    banco = next(w for w in result.words if w.text == "BANCO")
    expected = next(w for w in words if w.text == "BANCO")
    assert abs(banco.x0 - expected.x0) < 15 and abs(banco.top - expected.top) < 15


@needs_tesseract
def test_illegible_image_gives_low_or_no_text():
    image, _ = render_image(ReceiptData())
    blurred = image.resize((90, 125)).filter(ImageFilter.GaussianBlur(3))
    result = ocr_image(blurred)
    assert "TRANSFERENCIA" not in result.text.upper()


def test_qr_is_read():
    image = Image.new("RGB", (600, 600), "white")
    image.paste(make_qr_image("TCK1.abc.def"), (150, 150))
    assert read_qr([image]) == ("ok", ["TCK1.abc.def"])


def test_no_qr():
    image, _ = render_image(ReceiptData())
    assert read_qr([image]) == ("none", [])


def test_damaged_qr_is_reported_as_unreadable_or_absent():
    image = Image.new("RGB", (600, 600), "white")
    image.paste(make_qr_image("TCK1.abc.def"), (150, 150))
    draw = ImageDraw.Draw(image)
    draw.rectangle((250, 250, 360, 360), fill="black")
    status, payloads = read_qr([image])
    assert payloads == []
    assert status in ("unreadable", "none")

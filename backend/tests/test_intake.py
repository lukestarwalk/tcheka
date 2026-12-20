import io

import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, TextStringObject

from app.config import get_settings
from app.pipeline.intake import IntakeError, inspect_file
from scripts.make_samples import ReceiptData, make_pdf


def png_bytes(width=40, height=30) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, "PNG")
    return buffer.getvalue()


def jpeg_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(buffer, "JPEG")
    return buffer.getvalue()


def pdf_with(pages: int = 1, **actions) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(200, 200)
    if actions.get("javascript"):
        action = DictionaryObject(
            {
                NameObject("/S"): NameObject("/JavaScript"),
                NameObject("/JS"): TextStringObject("app.alert('x');"),
            }
        )
        writer.root_object[NameObject("/OpenAction")] = action
    if actions.get("attachment"):
        writer.add_attachment("x.txt", b"conteudo")
    if actions.get("password"):
        writer.encrypt("segredo")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_detects_type_by_magic_bytes():
    pdf = make_pdf(ReceiptData())
    result = inspect_file(pdf)
    assert (result.kind, result.pages, result.size) == ("pdf", 1, len(pdf))
    assert len(result.sha256) == 64
    assert inspect_file(png_bytes()).kind == "png"
    assert inspect_file(jpeg_bytes()).kind == "jpg"


@pytest.mark.parametrize(
    "content",
    [b"GIF89a....", b"<html>%PDF-</html>", b"PK\x03\x04 zip disfarcado de pdf"],
)
def test_rejects_other_types_regardless_of_extension(content):
    with pytest.raises(IntakeError, match="Formato não suportado"):
        inspect_file(content)


def test_rejects_empty_and_too_large(monkeypatch):
    with pytest.raises(IntakeError, match="vazio"):
        inspect_file(b"")
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    with pytest.raises(IntakeError, match="demasiado grande"):
        inspect_file(png_bytes())


def test_rejects_pdf_with_too_many_pages():
    with pytest.raises(IntakeError, match="entre 1 e 3 páginas"):
        inspect_file(pdf_with(pages=4))


@pytest.mark.parametrize(
    ("action", "message"),
    [
        ("password", "cifrado"),
        ("javascript", "JavaScript ou ficheiros embutidos"),
        ("attachment", "JavaScript ou ficheiros embutidos"),
    ],
)
def test_rejects_dangerous_pdfs(action, message):
    with pytest.raises(IntakeError, match=message):
        inspect_file(pdf_with(**{action: True}))


def test_rejects_corrupt_files():
    with pytest.raises(IntakeError, match="PDF está danificado"):
        inspect_file(b"%PDF-1.4\nlixo sem estrutura")
    with pytest.raises(IntakeError, match="imagem está danificada"):
        inspect_file(png_bytes()[:40])


def test_rejects_images_with_too_many_pixels(monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", Image.MAX_IMAGE_PIXELS)
    monkeypatch.setattr(get_settings(), "max_image_pixels", 1000)
    with pytest.raises(IntakeError, match="demasiados píxeis"):
        inspect_file(png_bytes(100, 100))

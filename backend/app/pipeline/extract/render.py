import pypdfium2 as pdfium
from PIL import Image

# 216 dpi: o suficiente para o Tesseract sem gerar imagens enormes.
RENDER_SCALE = 3.0


def render_pdf(data: bytes, scale: float = RENDER_SCALE) -> list[Image.Image]:
    pdf = pdfium.PdfDocument(data)
    try:
        return [page.render(scale=scale).to_pil().convert("RGB") for page in pdf]
    finally:
        pdf.close()

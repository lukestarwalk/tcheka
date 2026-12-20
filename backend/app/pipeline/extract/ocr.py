from dataclasses import dataclass

import cv2
import numpy as np
import pytesseract
from PIL import Image

from app.pipeline.extract.document import Word

OCR_LANGUAGE = "por"
MIN_HEIGHT = 1000


class OcrUnavailable(RuntimeError):
    pass


@dataclass
class OcrResult:
    text: str
    words: list[Word]
    confidence: float | None


def tesseract_languages() -> list[str]:
    try:
        return pytesseract.get_languages(config="")
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError, OSError):
        return []


def preprocess(image: Image.Image) -> tuple[np.ndarray, float]:
    """Escala de cinzentos, ampliação de imagens pequenas e binarização de Otsu."""
    gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    scale = 1.0
    if gray.shape[0] < MIN_HEIGHT:
        scale = MIN_HEIGHT / gray.shape[0]
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binary, scale


def ocr_image(image: Image.Image, page: int = 0) -> OcrResult:
    if OCR_LANGUAGE not in tesseract_languages():
        raise OcrUnavailable("Tesseract com o idioma 'por' não está instalado.")
    binary, scale = preprocess(image)
    data = pytesseract.image_to_data(
        binary, lang=OCR_LANGUAGE, config="--psm 6", output_type=pytesseract.Output.DICT
    )

    words: list[Word] = []
    lines: dict[tuple[int, int, int], list[str]] = {}
    confidences: list[float] = []
    for i, text in enumerate(data["text"]):
        text = text.strip()
        confidence = float(data["conf"][i])
        if not text or confidence < 0:
            continue
        # Coordenadas de volta à imagem original, para a ELA usar as mesmas caixas.
        left, top = data["left"][i] / scale, data["top"][i] / scale
        width, height = data["width"][i] / scale, data["height"][i] / scale
        words.append(Word(text, left, top, left + width, top + height, page, confidence / 100))
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(text)
        confidences.append(confidence / 100)

    text = "\n".join(" ".join(parts) for _, parts in sorted(lines.items()))
    mean = round(sum(confidences) / len(confidences), 3) if confidences else None
    return OcrResult(text, words, mean)

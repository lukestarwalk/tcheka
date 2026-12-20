from dataclasses import dataclass, field
from typing import Any

from PIL import Image


@dataclass
class Char:
    text: str
    fontname: str | None = None
    size: float | None = None


@dataclass
class Word:
    text: str
    x0: float
    top: float
    x1: float
    bottom: float
    page: int = 0
    confidence: float | None = None
    chars: list[Char] = field(default_factory=list)

    @property
    def box(self) -> tuple[int, int, int, int]:
        return int(self.x0), int(self.top), int(self.x1), int(self.bottom)

    @property
    def height(self) -> float:
        return self.bottom - self.top


@dataclass
class Document:
    kind: str
    text: str
    words: list[Word]
    images: list[Image.Image]
    has_text_layer: bool
    ocr_used: bool = False
    ocr_confidence: float | None = None
    # Escala entre as coordenadas das palavras e os píxeis das imagens (PDF com texto).
    image_scale: float = 1.0
    qr_payloads: list[str] = field(default_factory=list)
    qr_status: str = "none"
    pdf_metadata: dict[str, Any] = field(default_factory=dict)

import io
from dataclasses import dataclass

import pdfplumber
from pdfminer.layout import LTChar, LTContainer, LTCurve

from app.pipeline.extract.document import Char, Word

WHITE = 0.95
OVERLAP_TOLERANCE = 0.5


@dataclass
class LayoutAnomalies:
    hidden: set[int]  # índices em page.chars, incluindo espaços
    hidden_text: int  # só os caracteres que se veriam
    overlapping: int


def _is_white(color) -> bool:
    if color is None:
        return False
    values = color if isinstance(color, list | tuple) else [color]
    if len(values) == 4:  # CMYK: branco é sem tinta
        return all(v <= 1 - WHITE for v in values)
    return bool(values) and all(isinstance(v, int | float) and v >= WHITE for v in values)


def _iter_layout(container):
    for item in container:
        yield item
        if isinstance(item, LTContainer) and not isinstance(item, LTChar):
            yield from _iter_layout(item)


def _inside(char: LTChar, rect: LTCurve) -> bool:
    cx, cy = (char.x0 + char.x1) / 2, (char.y0 + char.y1) / 2
    return rect.x0 <= cx <= rect.x1 and rect.y0 <= cy <= rect.y1


def layout_anomalies(page) -> LayoutAnomalies:
    """Caracteres tapados por um rectângulo branco desenhado depois, e texto sobre texto."""
    page_area = page.width * page.height
    chars_so_far: list[tuple[int, LTChar]] = []
    positions: dict[tuple[int, int], str] = {}
    hidden: set[int] = set()
    overlapping = 0
    index = -1
    # Com laparams=None o pdfminer devolve os objectos pela ordem do conteúdo da página,
    # a mesma ordem de page.chars.
    for item in _iter_layout(page.layout):
        if isinstance(item, LTChar):
            index += 1
            chars_so_far.append((index, item))
            text = item.get_text()
            if not text.strip():
                continue
            slot = (round(item.x0 / OVERLAP_TOLERANCE), round(item.y0 / OVERLAP_TOLERANCE))
            if positions.get(slot, text) != text:
                overlapping += 1
            positions[slot] = text
        elif isinstance(item, LTCurve) and item.fill and _is_white(item.non_stroking_color):
            # Fundos da página inteira não contam; só rectângulos "colados" por cima.
            if item.width * item.height > page_area * 0.5:
                continue
            hidden.update(i for i, char in chars_so_far if _inside(char, item))
    chars = dict(chars_so_far)
    hidden_text = sum(1 for i in hidden if chars[i].get_text().strip())
    return LayoutAnomalies(hidden, hidden_text, overlapping)


def pdf_layout_anomalies(data: bytes) -> tuple[int, int]:
    hidden = overlapping = 0
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            anomalies = layout_anomalies(page)
            hidden += anomalies.hidden_text
            overlapping += anomalies.overlapping
    return hidden, overlapping


def extract_pdf_words(data: bytes) -> tuple[str, list[Word]]:
    """Texto visível por linhas e palavras com posição e fonte de cada carácter.

    O texto tapado por rectângulos fica de fora, como num leitor de PDF; quem o assinala é
    o check de estrutura.
    """
    lines: list[str] = []
    words: list[Word] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page_number, page in enumerate(pdf.pages):
            hidden = {id(page.chars[i]) for i in layout_anomalies(page).hidden}
            if hidden:
                page = page.filter(lambda obj, hidden=hidden: id(obj) not in hidden)
            lines.append(page.extract_text() or "")
            for item in page.extract_words(return_chars=True, use_text_flow=True):
                words.append(
                    Word(
                        text=item["text"],
                        x0=item["x0"],
                        top=item["top"],
                        x1=item["x1"],
                        bottom=item["bottom"],
                        page=page_number,
                        chars=[
                            Char(c["text"], c.get("fontname"), round(c.get("size", 0), 2))
                            for c in item.get("chars", [])
                        ],
                    )
                )
    return "\n".join(lines).strip(), words

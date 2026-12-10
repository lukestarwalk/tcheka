from app.models import SignalCategory
from app.pipeline.extract.pdf_text import pdf_layout_anomalies
from app.pipeline.scoring import Rules, Signal


def count_revisions(data: bytes) -> int:
    revisions = data.count(b"%%EOF")
    # Um PDF linearizado tem dois %%EOF logo à nascença.
    if b"/Linearized" in data[:2048]:
        revisions -= 1
    return max(revisions, 1)


def check_pdf_structure(
    rules: Rules, data: bytes, has_text_layer: bool, expects_text_layer: bool
) -> list[Signal]:
    signals: list[Signal] = []
    revisions = count_revisions(data)
    if revisions > 1:
        signals.append(
            rules.signal(
                "PDF_INCREMENTAL_UPDATE",
                SignalCategory.FORENSIC,
                "O PDF foi alterado depois de ter sido gerado (tem actualizações incrementais).",
                details={"revisions": revisions},
            )
        )
    if expects_text_layer and not has_text_layer:
        signals.append(
            rules.signal(
                "PDF_NO_TEXT_LAYER",
                SignalCategory.FORENSIC,
                "Este banco emite PDF com texto, mas este PDF só tem uma imagem.",
            )
        )
    if not has_text_layer:
        return signals

    hidden, overlapping = pdf_layout_anomalies(data)
    if hidden:
        signals.append(
            rules.signal(
                "TEXT_HIDDEN_UNDER_RECT",
                SignalCategory.FORENSIC,
                "Há texto tapado por um rectângulo branco colocado por cima.",
                details={"chars": hidden},
            )
        )
    if overlapping:
        signals.append(
            rules.signal(
                "TEXT_OVERLAPPING",
                SignalCategory.FORENSIC,
                "Há texto escrito por cima de outro texto na mesma posição.",
                details={"chars": overlapping},
            )
        )
    return signals

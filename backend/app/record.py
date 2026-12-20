from datetime import datetime
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.models import Signal, Verification
from app.pdf_writer import SimplePdf

DISCLAIMER = (
    "A análise do comprovativo não confirma que o dinheiro entrou na conta do beneficiário."
)
VERDICT_LABELS = {
    "confirmed": "Confirmado pelo banco",
    "issued_by_bank": "Emitido pelo banco (prova criptográfica)",
    "consistent": "Sem divergências detectadas",
    "suspicious": "Indícios de irregularidade",
    "reused": "Comprovativo já apresentado noutro estabelecimento",
}
STATUS_LABELS = {
    "pending": "Pendente",
    "processing": "Em análise",
    "done": "Concluída",
    "failed": "Falhou",
    "unreadable": "Ilegível (análise inconclusiva)",
}


def _local(moment: datetime | None) -> str:
    if moment is None:
        return "-"
    return moment.astimezone(ZoneInfo(get_settings().timezone)).strftime("%d/%m/%Y %H:%M")


def _money(cents: int | None) -> str:
    if cents is None:
        return "-"
    integer = f"{cents // 100:,}".replace(",", ".")
    return f"{integer},{cents % 100:02d} Kz"


def _wrap(text: str, width: int = 95) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        if current and len(current) + len(word) + 1 > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    return [*lines, current] if current else lines


def build_record(verification: Verification, signals: list[Signal]) -> bytes:
    fields = verification.fields or {}
    pdf = SimplePdf()
    top = 50.0

    def line(text: str, size: float = 10, font: str = "F1", gap: float = 15) -> None:
        nonlocal top
        pdf.text(50, top, text, size, font)
        top += gap

    line("Tcheka - Registo de verificação de comprovativo", 15, "F2", 26)
    line(f"Verificação: {verification.id}")
    line(f"Enviado em: {_local(verification.created_at)} (hora de Angola)")
    line(f"Concluído em: {_local(verification.finished_at)}")
    line(f"Ficheiro: {verification.file_kind.upper()}, {verification.file_size} bytes")
    line(f"SHA-256: {verification.file_sha256}", 8, "F3")
    line(f"Estado: {STATUS_LABELS.get(verification.status, verification.status)}")
    verdict = VERDICT_LABELS.get(verification.verdict or "", "Sem veredito")
    line(f"Resultado: {verdict}", 11, "F2")
    if verification.score is not None:
        score, version = verification.score, verification.rules_version
        line(f"Pontuação de risco: {score:.2f} (regras versão {version})")
    if verification.failure_reason:
        line(verification.failure_reason)

    top += 8
    line("Dados lidos do comprovativo", 12, "F2", 18)
    for label, value in [
        ("Banco", fields.get("bank_name")),
        ("Valor", _money(fields.get("amount_cents"))),
        ("Comissão", _money(fields.get("fee_cents"))),
        ("Total", _money(fields.get("total_cents"))),
        ("Data da transacção", _local(_parse(fields.get("transaction_at")))),
        ("Referência", fields.get("reference_last4")),
        ("IBAN de origem", fields.get("source_iban_masked")),
        ("IBAN de destino", fields.get("dest_iban_masked")),
    ]:
        line(f"{label}: {value or '-'}")

    reasons = [s for s in sorted(signals, key=lambda s: -s.weight * s.confidence) if s.weight > 0]
    top += 8
    line("Razões", 12, "F2", 18)
    if not reasons:
        line("Nenhum sinal de risco encontrado.")
    for signal in reasons[:10]:
        for i, part in enumerate(_wrap(signal.message)):
            line(("- " if i == 0 else "  ") + part)

    top += 12
    for part in _wrap(DISCLAIMER):
        line(part, 9)
    return pdf.build(producer="Tcheka")


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None

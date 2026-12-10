import io
import logging
from pathlib import Path

from asn1crypto import pem, x509
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.diff_analysis import ModificationLevel
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko.sign.validation.status import SignatureCoverageLevel
from pyhanko_certvalidator import ValidationContext

from app.config import get_settings
from app.models import SignalCategory
from app.pipeline.scoring import Rules, Signal

logger = logging.getLogger(__name__)


def load_trust_roots(bank_code: str | None, folder: Path | None = None) -> list[x509.Certificate]:
    folder = folder or get_settings().trust_dir
    if bank_code is None or not (folder / f"{bank_code}.pem").exists():
        return []
    certificates = []
    for _, _, der in pem.unarmor((folder / f"{bank_code}.pem").read_bytes(), multiple=True):
        certificates.append(x509.Certificate.load(der))
    return certificates


def check_pdf_signature(
    rules: Rules, data: bytes, bank_code: str | None, trust_dir: Path | None = None
) -> tuple[list[Signal], bool]:
    """Devolve (sinais, prova). Uma assinatura visual ou metadados não contam como assinatura."""
    try:
        signatures = PdfFileReader(io.BytesIO(data), strict=False).embedded_signatures
    except Exception:  # noqa: BLE001 - PDF que o pyHanko não consegue ler: tratar como inválido
        logger.warning("pdf_signature: estrutura de assinaturas ilegível")
        signatures = None
    if signatures is None:
        return [
            rules.signal(
                "PDF_SIGNATURE_INVALID",
                SignalCategory.SIGNATURE,
                "A assinatura digital do PDF não pôde ser lida.",
            )
        ], False
    if not signatures:
        return [], False

    roots = load_trust_roots(bank_code, trust_dir)
    signature = signatures[-1]
    moment = signature.self_reported_timestamp
    context = ValidationContext(
        trust_roots=roots, allow_fetching=False, revocation_mode="soft-fail", moment=moment
    )
    try:
        status = validate_pdf_signature(signature, context)
    except Exception:  # noqa: BLE001
        logger.warning("pdf_signature: falha a validar a assinatura")
        status = None

    if status is None or not status.intact or not status.valid:
        return [
            rules.signal(
                "PDF_SIGNATURE_INVALID",
                SignalCategory.SIGNATURE,
                "A assinatura digital do PDF não é válida: o documento foi alterado.",
            )
        ], False

    covers_all = status.coverage == SignatureCoverageLevel.ENTIRE_FILE
    unmodified = status.modification_level in (None, ModificationLevel.NONE)
    if not covers_all or not unmodified:
        return [
            rules.signal(
                "PDF_SIGNATURE_INVALID",
                SignalCategory.SIGNATURE,
                "O PDF foi alterado depois de ter sido assinado.",
                details={"coverage": str(status.coverage)},
            )
        ], False

    if not roots or not status.trusted:
        return [
            rules.signal(
                "PDF_SIGNATURE_UNTRUSTED",
                SignalCategory.SIGNATURE,
                "O PDF está assinado, mas por uma entidade que não é um banco conhecido.",
            )
        ], False

    return [
        rules.signal(
            "PDF_SIGNATURE_VALID",
            SignalCategory.SIGNATURE,
            "O PDF tem uma assinatura digital válida do banco que cobre o documento inteiro.",
        )
    ], True

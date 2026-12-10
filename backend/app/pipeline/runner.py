import io
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.log import mask_iban
from app.models import (
    BankKey,
    MerchantAccount,
    Verification,
    VerificationStatus,
)
from app.models import (
    Signal as SignalRow,
)
from app.pipeline.banks.detect import BankTemplate, detect_bank, load_templates
from app.pipeline.banks.parse import ParsedFields, parse_fields
from app.pipeline.checks import (
    amounts,
    bank_match,
    beneficiary,
    dates,
    ela,
    fonts,
    metadata,
    pdf_signature,
    pdf_structure,
    qr_signature,
    reference,
)
from app.pipeline.checks.iban import check_extracted_ibans
from app.pipeline.extract.document import Document
from app.pipeline.extract.ocr import ocr_image
from app.pipeline.extract.pdf_text import extract_pdf_words
from app.pipeline.extract.qr import read_qr
from app.pipeline.extract.render import RENDER_SCALE, render_pdf
from app.pipeline.intake import ela_map_path
from app.pipeline.reuse import (
    check_reuse,
    perceptual_hash,
    ref_hmac,
    save_fingerprints,
    tx_hmac,
)
from app.pipeline.scoring import Decision, Rules, Signal, decide, load_rules
from app.reputation import reputation_signals
from app.security import iban_hmac

logger = logging.getLogger(__name__)

MIN_TEXT_LAYER_CHARS = 20


def extract_document(data: bytes, kind: str) -> Document:
    if kind == "pdf":
        text, words = extract_pdf_words(data)
        images = render_pdf(data)
        document = Document(
            kind=kind,
            text=text,
            words=words,
            images=images,
            has_text_layer=len(text) >= MIN_TEXT_LAYER_CHARS,
            image_scale=RENDER_SCALE,
            pdf_metadata=metadata.read_pdf_metadata(data),
        )
        if not document.has_text_layer:
            _apply_ocr(document)
    else:
        image = Image.open(io.BytesIO(data))
        image.load()
        document = Document(kind=kind, text="", words=[], images=[image], has_text_layer=False)
        _apply_ocr(document)
    document.qr_status, document.qr_payloads = read_qr(document.images)
    return document


def _apply_ocr(document: Document) -> None:
    texts, confidences = [], []
    document.words = []
    for page, image in enumerate(document.images):
        result = ocr_image(image, page)
        texts.append(result.text)
        document.words.extend(result.words)
        if result.confidence is not None:
            confidences.append(result.confidence)
    document.text = "\n".join(texts).strip()
    document.ocr_used = True
    document.image_scale = 1.0
    document.ocr_confidence = round(sum(confidences) / len(confidences), 3) if confidences else None


def initials(name: str | None) -> str | None:
    if not name:
        return None
    return " ".join(f"{part[0].upper()}." for part in name.split() if part[0].isalpha()) or None


def minimized_fields(
    template: BankTemplate | None,
    parsed: ParsedFields,
    ibans: dict[str, str],
    document: Document,
    ela_result: ela.ElaResult | None,
) -> dict[str, Any]:
    """Só o necessário (Lei 22/11): IBAN em HMAC e mascarado, referência e nomes reduzidos."""
    ref = parsed.get("reference")
    fields: dict[str, Any] = {
        "bank_code": template.code if template else None,
        "bank_name": template.short_name if template else None,
        "amount_cents": parsed.amount,
        "fee_cents": parsed.fee,
        "fee_tax_cents": parsed.fee_tax,
        "total_cents": parsed.total,
        "transaction_at": parsed.transaction_at.astimezone(UTC).isoformat()
        if parsed.transaction_at
        else None,
        "reference_last4": f"••••{ref.replace(' ', '')[-4:]}" if ref else None,
        "source_name_initials": initials(parsed.get("source_name")),
        "dest_name_initials": initials(parsed.get("dest_name")),
        "missing_fields": parsed.missing,
        "ocr_used": document.ocr_used,
        "ocr_confidence": document.ocr_confidence,
        "qr_status": document.qr_status,
    }
    for name in ("source_iban", "dest_iban"):
        fields[f"{name}_masked"] = mask_iban(ibans[name]) if name in ibans else None
        fields[f"{name}_hmac"] = iban_hmac(ibans[name]) if name in ibans else None
    if ela_result is not None:
        fields["ela"] = {
            "score": ela_result.score,
            "estimated_quality": ela_result.estimated_quality,
            "jpeg_history": ela_result.jpeg_history,
            "regions": ela_result.regions,
        }
    return fields


def _bank_keys(db: Session) -> dict[str, qr_signature.BankKeyData]:
    return {
        key.kid: qr_signature.BankKeyData(
            key.bank_code,
            key.algorithm,
            key.public_key_pem,
            key.valid_from,
            key.valid_to,
            key.revoked_at,
        )
        for key in db.scalars(select(BankKey))
    }


def _merchant_ibans(db: Session, verification: Verification) -> tuple[set[str], str | None]:
    accounts = db.scalars(
        select(MerchantAccount).where(MerchantAccount.merchant_id == verification.merchant_id)
    ).all()
    expected = next(
        (a.iban_hmac for a in accounts if a.id == verification.expected_account_id), None
    )
    return {account.iban_hmac for account in accounts}, expected


def _fingerprints(
    verification: Verification,
    document: Document,
    template: BankTemplate | None,
    parsed: ParsedFields,
    ibans: dict[str, str],
) -> dict[str, str]:
    values = {"file_sha256": verification.file_sha256}
    if document.images:
        values["phash"] = perceptual_hash(document.images[0])
    if template and parsed.get("reference"):
        values["ref_hmac"] = ref_hmac(template.code, parsed.get("reference"))
    if template and parsed.amount is not None and parsed.transaction_at and "dest_iban" in ibans:
        values["tx_hmac"] = tx_hmac(
            template.code, parsed.amount, parsed.transaction_at, ibans["dest_iban"]
        )
    return values


def analyse(
    db: Session,
    rules: Rules,
    verification: Verification,
    data: bytes,
    templates: list[BankTemplate],
) -> tuple[Decision, list[Signal], dict[str, Any], dict[str, str], uuid.UUID | None]:
    document = extract_document(data, verification.file_kind)
    template = detect_bank(document.text, templates)
    parsed = parse_fields(document.text, template) if template else ParsedFields()

    signals: list[Signal] = []
    ibans, iban_signals = check_extracted_ibans(rules, parsed.raw)
    signals += iban_signals
    proof = False

    if template:
        merchant_ibans, expected_iban = _merchant_ibans(db, verification)
        dest_hmac = iban_hmac(ibans["dest_iban"]) if "dest_iban" in ibans else None
        signals += bank_match.check_bank_match(rules, template.code, ibans.get("source_iban"))
        signals += beneficiary.check_beneficiary(rules, dest_hmac, merchant_ibans, expected_iban)
        signals += beneficiary.check_expected_amount(
            rules, parsed.amount, verification.expected_amount_cents
        )
        signals += reference.check_reference(
            rules, parsed.get("reference"), template.reference_format
        )
        signals += amounts.check_amounts(
            rules, parsed.amount, parsed.fee, parsed.fee_tax, parsed.total, template.fee_has_tax
        )
        signals += dates.check_dates(
            rules,
            parsed.transaction_at,
            verification.created_at,
            document.pdf_metadata.get("created_at"),
        )

    critical = fonts.field_words(document.words, parsed.raw)
    ela_result = None
    if verification.file_kind == "pdf":
        signals += metadata.check_pdf_metadata(
            rules, document.pdf_metadata, template.expected_producers if template else []
        )
        signals += pdf_structure.check_pdf_structure(
            rules,
            data,
            document.has_text_layer,
            template.expects_text_layer if template else False,
        )
        if document.has_text_layer:
            signals += fonts.check_pdf_fonts(
                rules, critical, template.expected_fonts if template else []
            )
        signature_signals, signature_proof = pdf_signature.check_pdf_signature(
            rules, data, template.code if template else None
        )
        signals += signature_signals
        proof = proof or signature_proof
    else:
        signals += metadata.check_image_metadata(rules, data, verification.file_kind)
        heatmap = ela_map_path(Path(verification.file_path)) if verification.file_path else None
        ela_result = ela.analyse_ela(
            rules, document.images[0], document.words, critical, heatmap_path=heatmap
        )
        signals += ela_result.signals

    visible = {
        "bank_code": template.code if template else None,
        "reference": parsed.get("reference"),
        "amount": parsed.amount,
        "transaction_at": parsed.transaction_at,
        "dest_iban_last4": ibans["dest_iban"][-4:] if "dest_iban" in ibans else None,
    }
    qr_signals, qr_proof = qr_signature.check_qr(
        rules, document.qr_status, document.qr_payloads, _bank_keys(db), visible
    )
    signals += qr_signals
    proof = proof or qr_proof

    source_hmac = iban_hmac(ibans["source_iban"]) if "source_iban" in ibans else None
    signals += reputation_signals(db, rules, source_hmac)

    fingerprints = _fingerprints(verification, document, template, parsed, ibans)
    reuse = check_reuse(db, rules, verification, fingerprints)
    signals += reuse.signals

    readable = template is not None and not parsed.missing
    decision = decide(
        rules, signals, reused=reuse.reused, readable=readable, cryptographic_proof=proof
    )
    fields = minimized_fields(template, parsed, ibans, document, ela_result)
    return decision, signals, fields, fingerprints, reuse.duplicate_of


def unreadable_reason(fields: dict[str, Any]) -> str:
    if not fields.get("bank_code"):
        return "Não foi possível identificar o banco emissor do comprovativo."
    return "Não foi possível ler todos os campos obrigatórios do comprovativo."


def copy_from_original(db: Session, verification: Verification, original: Verification) -> None:
    verification.duplicate_of = original.id
    verification.status = original.status
    verification.verdict = original.verdict
    verification.score = original.score
    verification.rules_version = original.rules_version
    verification.bank_code = original.bank_code
    verification.fields = original.fields
    verification.failure_reason = original.failure_reason
    for row in db.scalars(select(SignalRow).where(SignalRow.verification_id == original.id)):
        db.add(
            SignalRow(
                verification_id=verification.id,
                code=row.code,
                category=row.category,
                weight=row.weight,
                confidence=row.confidence,
                message=row.message,
                details=row.details,
            )
        )


def run_verification(db: Session, verification_id: uuid.UUID) -> None:
    verification = db.get(Verification, verification_id, with_for_update=True)
    # Já processada, apagada ou a correr noutro worker: não se processa duas vezes.
    if verification is None or verification.status not in (
        VerificationStatus.PENDING.value,
        VerificationStatus.PROCESSING.value,
    ):
        return
    if not verification.file_path or not Path(verification.file_path).exists():
        raise FileNotFoundError("ficheiro da verificação em falta")

    rules = load_rules()
    data = Path(verification.file_path).read_bytes()
    decision, signals, fields, fingerprints, duplicate_of = analyse(
        db, rules, verification, data, load_templates()
    )

    original = db.get(Verification, duplicate_of) if duplicate_of else None
    if original is not None and original.status in (
        VerificationStatus.DONE.value,
        VerificationStatus.UNREADABLE.value,
    ):
        copy_from_original(db, verification, original)
    else:
        verification.duplicate_of = duplicate_of
        verification.status = decision.status.value
        verification.verdict = decision.verdict.value if decision.verdict else None
        verification.score = decision.score
        verification.rules_version = rules.version
        verification.bank_code = fields.get("bank_code")
        verification.fields = fields
        verification.failure_reason = (
            unreadable_reason(fields) if decision.status == VerificationStatus.UNREADABLE else None
        )
        for signal in signals:
            db.add(
                SignalRow(
                    verification_id=verification.id,
                    code=signal.code,
                    category=signal.category.value,
                    weight=signal.weight,
                    confidence=signal.confidence,
                    message=signal.message,
                    details=signal.details or None,
                )
            )
    save_fingerprints(db, verification, fingerprints)
    verification.finished_at = datetime.now(UTC)
    db.commit()
    logger.info(
        "verificação %s terminada: %s %s",
        verification.id,
        verification.status,
        verification.verdict,
    )

import base64
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

from app.models import SignalCategory
from app.pipeline.checks.reference import normalize_reference
from app.pipeline.scoring import Rules, Signal

PREFIX = "TCK1"
TIMESTAMP_TOLERANCE = timedelta(minutes=1)


@dataclass
class BankKeyData:
    bank_code: str
    algorithm: str
    public_key_pem: str
    valid_from: datetime
    valid_to: datetime | None
    revoked_at: datetime | None

    def valid_at(self, moment: datetime) -> bool:
        if moment < self.valid_from or (self.valid_to and moment > self.valid_to):
            return False
        return self.revoked_at is None or moment < self.revoked_at


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def parse_tck1(text: str) -> tuple[bytes, dict[str, Any], bytes] | None:
    parts = text.split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        return None
    try:
        payload_bytes = _b64decode(parts[1])
        payload = json.loads(payload_bytes)
        signature = _b64decode(parts[2])
    except (ValueError, json.JSONDecodeError):
        return None
    return (payload_bytes, payload, signature) if isinstance(payload, dict) else None


def verify_signature(key: BankKeyData, payload: bytes, signature: bytes) -> bool:
    public_key = serialization.load_pem_public_key(key.public_key_pem.encode())
    try:
        if key.algorithm == "Ed25519" and isinstance(public_key, ed25519.Ed25519PublicKey):
            public_key.verify(signature, payload)
            return True
        if key.algorithm == "ES256" and isinstance(public_key, ec.EllipticCurvePublicKey):
            public_key.verify(signature, payload, ec.ECDSA(hashes.SHA256()))
            return True
    except InvalidSignature:
        return False
    return False


def _differences(payload: dict[str, Any], visible: dict[str, Any]) -> list[str]:
    shown = {
        "bank": visible.get("bank_code"),
        "ref": normalize_reference(visible["reference"]) if visible.get("reference") else None,
        "amt": visible.get("amount"),
        "dst": visible.get("dest_iban_last4"),
    }
    signed = {name: payload.get(name) for name in shown}
    if signed["ref"] is not None:
        signed["ref"] = normalize_reference(str(signed["ref"]))
    differences = [
        name
        for name, value in shown.items()
        if value is not None and signed[name] is not None and str(signed[name]) != str(value)
    ]
    if visible.get("transaction_at") and "ts" in payload:
        signed_at = datetime.fromisoformat(payload["ts"])
        if abs(signed_at - visible["transaction_at"]) > TIMESTAMP_TOLERANCE:
            differences.append("ts")
    return differences


def check_qr(
    rules: Rules,
    qr_status: str,
    payloads: list[str],
    keys: dict[str, BankKeyData],
    visible: dict[str, Any],
) -> tuple[list[Signal], bool]:
    """Devolve (sinais, prova). Só um QR TCK1 com assinatura válida e campos iguais é prova."""
    if qr_status == "unreadable":
        return [
            rules.signal(
                "QR_UNREADABLE",
                SignalCategory.SIGNATURE,
                "O comprovativo tem um código QR que não foi possível ler.",
            )
        ], False

    tck1 = [text for text in payloads if text.startswith(PREFIX + ".")]
    if not tck1:
        return [], False

    parsed = parse_tck1(tck1[0])
    if parsed is None:
        return [
            rules.signal(
                "QR_SIGNATURE_INVALID",
                SignalCategory.SIGNATURE,
                "O código QR do banco está mal formado.",
            )
        ], False
    payload_bytes, payload, signature = parsed

    key = keys.get(str(payload.get("kid")))
    if key is None:
        return [
            rules.signal(
                "QR_UNKNOWN_KEY",
                SignalCategory.SIGNATURE,
                "O código QR foi assinado com uma chave que não está registada.",
            )
        ], False

    try:
        signed_at = datetime.fromisoformat(str(payload.get("ts")))
    except ValueError:
        signed_at = None
    if (
        signed_at is None
        or not key.valid_at(signed_at)
        or not verify_signature(key, payload_bytes, signature)
    ):
        return [
            rules.signal(
                "QR_SIGNATURE_INVALID",
                SignalCategory.SIGNATURE,
                "A assinatura do código QR não é válida.",
            )
        ], False

    differences = _differences(payload, visible)
    if differences:
        return [
            rules.signal(
                "QR_FIELDS_MISMATCH",
                SignalCategory.SIGNATURE,
                "Os dados assinados no código QR são diferentes dos que aparecem no comprovativo.",
                details={"fields": differences},
            )
        ], False
    return [
        rules.signal(
            "QR_SIGNATURE_VALID",
            SignalCategory.SIGNATURE,
            "O código QR tem uma assinatura válida do banco e coincide com o comprovativo.",
        )
    ], True

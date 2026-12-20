import hashlib
import hmac
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import imagehash
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Alert, Fingerprint, SignalCategory, Verification
from app.pipeline.checks.reference import normalize_reference
from app.pipeline.scoring import Rules, Signal

HARD_KINDS = ("file_sha256", "ref_hmac", "tx_hmac")


def _hmac(message: str) -> str:
    # HMAC com segredo e não SHA-256 simples: as referências têm pouca entropia e um hash
    # simples revertia-se por força bruta.
    key = get_settings().ref_pepper.encode()
    return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()


def ref_hmac(bank_code: str, reference: str) -> str:
    return _hmac(f"{bank_code}|{normalize_reference(reference)}")


def tx_hmac(bank_code: str, amount_cents: int, transaction_at: datetime, dest_iban: str) -> str:
    moment = transaction_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M")
    return _hmac(f"{bank_code}|{amount_cents}|{moment}|{dest_iban}")


def perceptual_hash(image: Image.Image) -> str:
    return str(imagehash.phash(image.convert("L")))


@dataclass
class ReuseOutcome:
    reused: bool = False
    duplicate_of: uuid.UUID | None = None
    signals: list[Signal] = field(default_factory=list)


def _matches(db: Session, kind: str, value: str, verification_id: uuid.UUID) -> list[Fingerprint]:
    return list(
        db.scalars(
            select(Fingerprint)
            .where(
                Fingerprint.kind == kind,
                Fingerprint.value == value,
                Fingerprint.verification_id.is_distinct_from(verification_id),
            )
            .order_by(Fingerprint.created_at)
        )
    )


def _has_ref(db: Session, fingerprint: Fingerprint) -> bool:
    # Pela data de criação e comerciante, para funcionar mesmo com a verificação apagada.
    return (
        db.scalar(
            select(Fingerprint.id).where(
                Fingerprint.kind == "ref_hmac",
                Fingerprint.merchant_id == fingerprint.merchant_id,
                Fingerprint.created_at == fingerprint.created_at,
            )
        )
        is not None
    )


def _phash_conflicts(
    db: Session, rules: Rules, verification: Verification, fingerprints: dict[str, str]
) -> list[Signal]:
    if "phash" not in fingerprints:
        return []
    ours = imagehash.hex_to_hash(fingerprints["phash"])
    limit = rules.section("reuse")["phash_max_distance"]
    candidates = db.execute(
        select(Fingerprint.verification_id, Fingerprint.value).where(
            Fingerprint.kind == "phash",
            Fingerprint.verification_id.is_not(None),
            Fingerprint.verification_id != verification.id,
        )
    ).all()
    for other_id, value in candidates:
        if ours - imagehash.hex_to_hash(value) > limit:
            continue
        theirs = dict(
            db.execute(
                select(Fingerprint.kind, Fingerprint.value).where(
                    Fingerprint.verification_id == other_id,
                    Fingerprint.kind.in_(("ref_hmac", "tx_hmac")),
                )
            ).all()
        )
        # Comprovativos genuínos do mesmo banco têm pHash quase igual (o layout domina o hash),
        # por isso só conta quando um identificador bate e o outro não: a mesma transacção com a
        # referência trocada. Se ambos diferem, é outra transacção.
        same = [
            theirs[kind] == fingerprints[kind]
            for kind in ("ref_hmac", "tx_hmac")
            if kind in theirs and kind in fingerprints
        ]
        if len(same) == 2 and same.count(True) == 1:
            return [
                rules.signal(
                    "PHASH_NEAR_DIFFERENT_DATA",
                    SignalCategory.REUSE,
                    "Esta imagem é quase igual a outro comprovativo já analisado, mas com "
                    "referência ou valor diferentes.",
                )
            ]
    return []


def check_reuse(
    db: Session, rules: Rules, verification: Verification, fingerprints: dict[str, str]
) -> ReuseOutcome:
    outcome = ReuseOutcome()
    other_merchant: list[Fingerprint] = []
    same_merchant: list[Fingerprint] = []
    for kind in HARD_KINDS:
        if kind not in fingerprints:
            continue
        for match in _matches(db, kind, fingerprints[kind], verification.id):
            # O tx_hmac é para quando não há referência legível: com referência dos dois lados,
            # referências diferentes são transacções diferentes.
            if kind == "tx_hmac" and "ref_hmac" in fingerprints and _has_ref(db, match):
                continue
            if match.merchant_id == verification.merchant_id:
                same_merchant.append(match)
            else:
                other_merchant.append(match)

    if other_merchant:
        first = min(other_merchant, key=lambda fp: fp.created_at)
        when = first.created_at.astimezone(ZoneInfo(get_settings().timezone))
        outcome.reused = True
        # A mensagem nunca identifica o outro comerciante.
        outcome.signals.append(
            rules.signal(
                "REUSED_OTHER_MERCHANT",
                SignalCategory.REUSE,
                "Este comprovativo já foi apresentado noutro estabelecimento em "
                f"{when:%d/%m/%Y às %H:%M}.",
                details={"first_seen_at": first.created_at.isoformat()},
            )
        )
        for merchant_id, original_id in {
            (fp.merchant_id, fp.verification_id) for fp in other_merchant
        }:
            db.add(
                Alert(merchant_id=merchant_id, verification_id=original_id, kind="reused_elsewhere")
            )
    elif same_merchant:
        originals = [fp.verification_id for fp in same_merchant if fp.verification_id]
        outcome.duplicate_of = originals[0] if originals else None

    outcome.signals.extend(_phash_conflicts(db, rules, verification, fingerprints))
    return outcome


def save_fingerprints(
    db: Session, verification: Verification, fingerprints: dict[str, str]
) -> None:
    for kind, value in fingerprints.items():
        db.add(
            Fingerprint(
                kind=kind,
                value=value,
                verification_id=verification.id,
                merchant_id=verification.merchant_id,
            )
        )

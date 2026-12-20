from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.pipeline.checks.qr_signature import BankKeyData, check_qr
from scripts.make_qr_keys import new_key, public_pem, sign_tck1

LUANDA = ZoneInfo("Africa/Luanda")
WHEN = datetime(2026, 11, 30, 14, 22, tzinfo=LUANDA)
PAYLOAD = {
    "v": 1,
    "bank": "9999",
    "ref": "TST0000012345",
    "amt": 125_000_000,
    "cur": "AOA",
    "ts": WHEN.isoformat(),
    "dst": "1234",
    "kid": "teste-1",
}
VISIBLE = {
    "bank_code": "9999",
    "reference": "TST0000012345",
    "amount": 125_000_000,
    "transaction_at": WHEN,
    "dest_iban_last4": "1234",
}


@pytest.fixture
def key():
    return new_key()


@pytest.fixture
def keys(key):
    return {
        "teste-1": BankKeyData(
            "9999", "Ed25519", public_pem(key), WHEN - timedelta(days=30), None, None
        )
    }


def run(rules, keys, qr: str, visible=VISIBLE, status="ok"):
    signals, proof = check_qr(rules, status, [qr] if qr else [], keys, visible)
    return [s.code for s in signals], proof


def test_valid_qr_with_matching_fields_is_proof(rules, key, keys):
    assert run(rules, keys, sign_tck1(key, PAYLOAD)) == (["QR_SIGNATURE_VALID"], True)


def test_reference_comparison_ignores_spaces_and_case(rules, key, keys):
    visible = {**VISIBLE, "reference": "tst 0000012345"}
    assert run(rules, keys, sign_tck1(key, PAYLOAD), visible)[1] is True


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("amount", 999_000_000),
        ("reference", "TST9999999999"),
        ("dest_iban_last4", "0000"),
        ("transaction_at", WHEN + timedelta(hours=1)),
    ],
)
def test_visible_field_edited_after_signing(rules, key, keys, field, value):
    visible = {**VISIBLE, field: value}
    assert run(rules, keys, sign_tck1(key, PAYLOAD), visible) == (["QR_FIELDS_MISMATCH"], False)


def test_signature_from_another_key_is_invalid(rules, keys):
    forged = sign_tck1(new_key(), PAYLOAD)
    assert run(rules, keys, forged) == (["QR_SIGNATURE_INVALID"], False)


def test_tampered_payload_is_invalid(rules, key, keys):
    qr = sign_tck1(key, PAYLOAD)
    other = sign_tck1(key, {**PAYLOAD, "amt": 1})
    spliced = ".".join([qr.split(".")[0], other.split(".")[1], qr.split(".")[2]])
    assert run(rules, keys, spliced) == (["QR_SIGNATURE_INVALID"], False)


def test_unknown_key(rules, key):
    assert run(rules, {}, sign_tck1(key, PAYLOAD)) == (["QR_UNKNOWN_KEY"], False)


def test_key_expired_or_revoked_at_signing_time(rules, key, keys):
    keys["teste-1"].valid_to = WHEN - timedelta(days=1)
    assert run(rules, keys, sign_tck1(key, PAYLOAD))[0] == ["QR_SIGNATURE_INVALID"]
    keys["teste-1"].valid_to = None
    keys["teste-1"].revoked_at = WHEN - timedelta(minutes=5)
    assert run(rules, keys, sign_tck1(key, PAYLOAD))[0] == ["QR_SIGNATURE_INVALID"]
    keys["teste-1"].revoked_at = datetime.now(UTC)
    assert run(rules, keys, sign_tck1(key, PAYLOAD))[1] is True


def test_malformed_tck1(rules, keys):
    assert run(rules, keys, "TCK1.nao-e-base64!.x") == (["QR_SIGNATURE_INVALID"], False)


def test_other_qr_formats_and_missing_qr_give_nothing(rules, keys):
    assert run(rules, keys, "https://exemplo.ao") == ([], False)
    assert run(rules, keys, "", status="none") == ([], False)


def test_unreadable_qr(rules, keys):
    assert run(rules, keys, "", status="unreadable") == (["QR_UNREADABLE"], False)

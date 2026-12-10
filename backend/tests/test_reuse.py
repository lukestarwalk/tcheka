from datetime import UTC, datetime, timedelta, timezone

from app.config import get_settings
from app.pipeline.reuse import ref_hmac, tx_hmac

WHEN = datetime(2026, 11, 30, 14, 22, 5, tzinfo=timezone(timedelta(hours=1)))
IBAN = "AO06999900020000006789000"


def test_reference_is_normalized_before_hmac():
    assert ref_hmac("9999", "tst 0000012345") == ref_hmac("9999", "TST0000012345")
    assert ref_hmac("9999", "TST0000012345") != ref_hmac("0040", "TST0000012345")
    assert "TST0000012345" not in ref_hmac("9999", "TST0000012345")


def test_hmac_depends_on_pepper(monkeypatch):
    before = ref_hmac("9999", "TST0000012345")
    monkeypatch.setattr(get_settings(), "ref_pepper", "outro-pepper-de-teste-0123456789")
    assert ref_hmac("9999", "TST0000012345") != before


def test_tx_hmac_uses_utc_minute():
    same_instant = WHEN.astimezone(UTC).replace(second=40)
    assert tx_hmac("9999", 100, WHEN, IBAN) == tx_hmac("9999", 100, same_instant, IBAN)
    assert tx_hmac("9999", 100, WHEN, IBAN) != tx_hmac("9999", 101, WHEN, IBAN)
    assert tx_hmac("9999", 100, WHEN, IBAN) != tx_hmac(
        "9999", 100, WHEN + timedelta(minutes=1), IBAN
    )

import logging

import pytest

from app.log import PersonalDataFilter, mask_iban, mask_personal_data

IBAN = "AO06004000001234567890123"


def test_mask_iban():
    assert mask_iban(IBAN) == "AO06 •••• •••• •••• •••• 0123"
    assert mask_iban("AO06 0040 0000 1234 5678 9012 3") == "AO06 •••• •••• •••• •••• 0123"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (f"conta {IBAN} registada", "conta AO06 •••• •••• •••• •••• 0123 registada"),
        ("login de filomeno@exemplo.ao", "login de f•••@exemplo.ao"),
        ("telefone 923456789", "telefone 9•• ••• 789"),
        ("telefone +244 923 456 789", "telefone 9•• ••• 789"),
        ("telefone 00244-923-456-789", "telefone 9•• ••• 789"),
        ("valor 1250000 cêntimos", "valor 1250000 cêntimos"),
    ],
)
def test_mask_personal_data(raw, expected):
    assert mask_personal_data(raw) == expected


def test_filter_masks_message_arguments(caplog):
    logger = logging.getLogger("test.masking")
    logger.addFilter(PersonalDataFilter())
    with caplog.at_level(logging.INFO, logger="test.masking"):
        logger.info("conta %s de %s", IBAN, "ana@exemplo.ao")

    assert IBAN not in caplog.text
    assert "ana@exemplo.ao" not in caplog.text
    assert "AO06 •••• •••• •••• •••• 0123" in caplog.text


def test_filter_keeps_args_for_access_formatter():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s" %d',
        ("1.2.3.4", "GET", "/x", 200),
        None,
    )
    PersonalDataFilter().filter(record)
    assert record.args == ("1.2.3.4", "GET", "/x", 200)
    assert record.getMessage() == '1.2.3.4 - "GET /x" 200'

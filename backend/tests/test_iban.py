import pytest

from app.pipeline.checks.iban import InvalidIban, bank_code, validate_iban

# Exemplo de IBAN angolano do registo oficial de IBAN da SWIFT.
REGISTRY_EXAMPLE = "AO06004400006729503010102"


def test_valid_iban():
    assert validate_iban(REGISTRY_EXAMPLE) == REGISTRY_EXAMPLE


def test_normalizes_spaces_and_case():
    assert validate_iban("ao06 0044 0000 6729 5030 1010 2") == REGISTRY_EXAMPLE


def test_bank_code_is_bban_prefix():
    assert bank_code(REGISTRY_EXAMPLE) == "0044"


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("PT50000201231234567890154", "angolano"),
        ("AO0600440000672950301010", "25 caracteres"),
        ("AO060044000067295030101023", "25 caracteres"),
        ("AO06004400006729503010A02", "só pode ter dígitos"),
        ("AO06004400006729503010103", "dígitos de controlo"),
        ("AO07004400006729503010102", "dígitos de controlo"),
        ("AO06004000001234567890123", "dígitos de controlo"),
        ("", "angolano"),
    ],
)
def test_invalid_iban(raw, message):
    with pytest.raises(InvalidIban, match=message):
        validate_iban(raw)

import io
from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import signers

from app.pipeline.checks.pdf_signature import check_pdf_signature
from scripts.make_samples import ReceiptData, add_incremental_update, make_pdf


def make_certificate(tmp_path, name: str):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    key_path, cert_path = tmp_path / f"{name}.key", tmp_path / f"{name}.pem"
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return key_path, cert_path


def sign(pdf: bytes, key_path, cert_path) -> bytes:
    signer = signers.SimpleSigner.load(str(key_path), str(cert_path))
    output = io.BytesIO()
    signers.sign_pdf(
        IncrementalPdfFileWriter(io.BytesIO(pdf)),
        signers.PdfSignatureMetadata(field_name="Assinatura"),
        signer=signer,
        output=output,
    )
    return output.getvalue()


@pytest.fixture
def bank(tmp_path):
    trust = tmp_path / "trust"
    trust.mkdir()
    key_path, cert_path = make_certificate(tmp_path, "banco")
    (trust / "9999.pem").write_bytes(cert_path.read_bytes())
    return trust, key_path, cert_path


def codes(result):
    signals, proof = result
    return [s.code for s in signals], proof


def test_unsigned_pdf_gives_no_signal(rules, bank):
    trust, *_ = bank
    assert codes(check_pdf_signature(rules, make_pdf(ReceiptData()), "9999", trust)) == ([], False)


def test_valid_signature_from_trusted_bank_is_proof(rules, bank):
    trust, key_path, cert_path = bank
    signed = sign(make_pdf(ReceiptData()), key_path, cert_path)
    assert codes(check_pdf_signature(rules, signed, "9999", trust)) == (
        ["PDF_SIGNATURE_VALID"],
        True,
    )


def test_signature_from_unknown_entity_is_not_proof(rules, bank, tmp_path):
    trust, *_ = bank
    key_path, cert_path = make_certificate(tmp_path, "desconhecido")
    signed = sign(make_pdf(ReceiptData()), key_path, cert_path)
    assert codes(check_pdf_signature(rules, signed, "9999", trust)) == (
        ["PDF_SIGNATURE_UNTRUSTED"],
        False,
    )
    # Banco sem certificados na trust store: também não é prova.
    assert codes(check_pdf_signature(rules, signed, "1234", trust))[1] is False


def test_changes_after_signing_invalidate(rules, bank):
    trust, key_path, cert_path = bank
    signed = sign(make_pdf(ReceiptData()), key_path, cert_path)
    edited = add_incremental_update(signed, producer="iLovePDF")
    assert codes(check_pdf_signature(rules, edited, "9999", trust)) == (
        ["PDF_SIGNATURE_INVALID"],
        False,
    )


def test_corrupted_signed_bytes_are_invalid(rules, bank):
    trust, key_path, cert_path = bank
    signed = bytearray(sign(make_pdf(ReceiptData()), key_path, cert_path))
    position = signed.index(b"Valor:")
    signed[position + 7 : position + 8] = b"9"
    assert codes(check_pdf_signature(rules, bytes(signed), "9999", trust)) == (
        ["PDF_SIGNATURE_INVALID"],
        False,
    )

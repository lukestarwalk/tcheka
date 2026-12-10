"""Gera uma chave Ed25519 de teste e QR TCK1 assinados, para simular um banco.

Uso: python -m scripts.make_qr_keys <pasta>
Escreve private.pem, public.pem e um exemplo de QR. Nunca usar estas chaves em produção.
"""

import base64
import json
import sys
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def new_key() -> ed25519.Ed25519PrivateKey:
    return ed25519.Ed25519PrivateKey.generate()


def public_pem(key: ed25519.Ed25519PrivateKey) -> str:
    return (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )


def sign_tck1(key: ed25519.Ed25519PrivateKey, payload: dict[str, Any]) -> str:
    body = canonical(payload)
    return f"TCK1.{b64url(body)}.{b64url(key.sign(body))}"


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    key = new_key()
    (folder / "private.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    (folder / "public.pem").write_text(public_pem(key), encoding="utf-8")
    example = {
        "v": 1,
        "bank": "9999",
        "ref": "TST0000012345",
        "amt": 12_550_000,
        "cur": "AOA",
        "ts": "2026-11-30T14:22:00+01:00",
        "dst": "0000",
        "kid": "teste-1",
    }
    (folder / "exemplo-qr.txt").write_text(sign_tck1(key, example), encoding="utf-8")
    print(f"chaves e exemplo escritos em {folder}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    main(Path(sys.argv[1]))

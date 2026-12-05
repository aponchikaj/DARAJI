"""ES256 გასაღებები: user, agent, merchant_a, merchant_b, payments.

პირველ გაშვებაზე იქმნება KEY_DIR-ში (.gitignore-შია). ყველა პროცესი ერთსა და იმავე
საქაღალდეს კითხულობს, ამიტომ მაღაზიის საჯარო გასაღები orchestrator-საც აქვს.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from daraji_backend.config import settings

KEY_NAMES = ("user", "agent", "merchant_a", "merchant_b", "payments")


def _path(name: str) -> Path:
    return Path(settings.KEY_DIR) / f"{name}.pem"


def ensure_key(name: str) -> None:
    path = _path(name)
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(pem)
    os.replace(tmp, path)


def ensure_all() -> None:
    for name in KEY_NAMES:
        ensure_key(name)


@lru_cache
def private_key(name: str) -> ec.EllipticCurvePrivateKey:
    ensure_key(name)
    return serialization.load_pem_private_key(_path(name).read_bytes(), password=None)


@lru_cache
def public_key(name: str) -> ec.EllipticCurvePublicKey:
    return private_key(name).public_key()


def public_pem(name: str) -> str:
    return public_key(name).public_bytes(serialization.Encoding.PEM,
                                         serialization.PublicFormat.SubjectPublicKeyInfo).decode()

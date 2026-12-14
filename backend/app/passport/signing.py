"""Integrity of passport documents: SHA-256 of the canonical JSON snapshot, signed with HMAC-SHA256.

The signature proves that a snapshot (and the PDF rendered from it) has not been changed since DAFTER generated
it. It does NOT prove that the underlying self-reported figures are accurate."""

import hashlib
import hmac
import json
from functools import lru_cache

from app.core.config import get_settings


def canonical(snapshot: dict) -> bytes:
    return json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@lru_cache
def _key() -> bytes:
    s = get_settings()
    if s.passport_signing_key is not None:
        return s.passport_signing_key.get_secret_value().encode()
    return hmac.new(s.jwt_secret.get_secret_value().encode(), b"dafter-passport-signing-v1", hashlib.sha256).digest()


def sign(snapshot: dict) -> tuple[str, str]:
    """(sha256 of the canonical snapshot, HMAC signature) as hex."""
    c = canonical(snapshot)
    return sha256_hex(c), hmac.new(_key(), c, hashlib.sha256).hexdigest()


def verify(snapshot: dict, sha: str, signature: str) -> bool:
    s2, sig2 = sign(snapshot)
    return hmac.compare_digest(s2, sha) and hmac.compare_digest(sig2, signature)


def code_of(sha: str) -> str:
    """Human-readable verification code printed on documents: the first 64 bits of the snapshot hash."""
    h = sha[:16].upper()
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


def sha_prefix_from_code(code: str) -> str | None:
    h = "".join(ch for ch in code.lower() if ch in "0123456789abcdef")
    return h if len(h) == 16 else None

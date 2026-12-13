"""Password hashing (Argon2id), JWT access tokens, opaque refresh tokens, CSRF tokens."""

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

# OWASP-recommended Argon2id parameters (64 MiB, t=3, p=2)
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2, hash_len=32, salt_len=16)
# Used to spend equal time when the account does not exist (user enumeration resistance)
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

COMMON_PASSWORDS = {
    "password", "password1", "password123", "1234567890", "12345678910", "qwertyuiop", "123456789a",
    "iloveyou12", "oman123456", "muscat1234", "omanoman12", "abcdefghij", "0123456789", "1111111111",
    "qwerty1234", "admin12345", "welcome123", "dafter1234", "letmein123", "aaaaaaaaaa",
}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problems(password: str, *, email: str | None = None, name: str | None = None) -> list[str]:
    problems = []
    if len(password) < 10:
        problems.append("too_short")
    if len(password) > 128:
        problems.append("too_long")
    low = password.lower()
    if low in COMMON_PASSWORDS or len(set(low)) <= 2:
        problems.append("too_common")
    if email and low == email.lower():
        problems.append("same_as_email")
    if name and low.replace(" ", "") == name.lower().replace(" ", ""):
        problems.append("same_as_name")
    return problems


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hash_ip(ip: str | None) -> str | None:
    if not ip:
        return None
    key = get_settings().jwt_secret.get_secret_value().encode()
    return hmac.new(key, ip.encode(), hashlib.sha256).hexdigest()


def create_access_token(user_id: uuid.UUID, role: str) -> tuple[str, datetime]:
    s = get_settings()
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=s.access_token_minutes)
    payload = {"sub": str(user_id), "role": role, "iat": now, "nbf": now, "exp": exp,
               "iss": s.jwt_issuer, "aud": s.jwt_audience, "jti": uuid.uuid4().hex, "typ": "access"}
    return jwt.encode(payload, s.jwt_secret.get_secret_value(), algorithm="HS256"), exp


def decode_access_token(token: str) -> dict:
    s = get_settings()
    data = jwt.decode(token, s.jwt_secret.get_secret_value(), algorithms=["HS256"],
                      audience=s.jwt_audience, issuer=s.jwt_issuer,
                      options={"require": ["exp", "iat", "sub", "aud", "iss", "jti"]})
    if data.get("typ") != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return data


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)  # 256 bits


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())

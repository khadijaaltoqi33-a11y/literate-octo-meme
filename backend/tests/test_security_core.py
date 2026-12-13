import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import create_access_token, decode_access_token, hash_password, password_problems, verify_password


def test_argon2id_hash():
    h = hash_password("Nakhal-Sunset-2026")
    assert h.startswith("$argon2id$v=19$m=65536,t=3,p=2$")
    assert "Nakhal" not in h
    assert hash_password("Nakhal-Sunset-2026") != h  # unique salt
    assert verify_password(h, "Nakhal-Sunset-2026")
    assert not verify_password(h, "nakhal-sunset-2026")
    assert not verify_password(None, "anything")
    assert not verify_password("not-a-hash", "x")


@pytest.mark.parametrize("pw,problem", [("short1", "too_short"), ("password123", "too_common"),
                                        ("aaaaaaaaaaaa", "too_common"), ("x" * 129, "too_long")])
def test_password_policy(pw, problem):
    assert problem in password_problems(pw)


def test_password_same_as_email():
    assert "same_as_email" in password_problems("me@example.com", email="me@example.com")
    assert password_problems("Nakhal-Sunset-2026") == []


def test_jwt_roundtrip_and_tamper():
    uid = uuid.uuid4()
    tok, _ = create_access_token(uid, "owner")
    assert decode_access_token(tok)["sub"] == str(uid)
    head, body, sig = tok.split(".")
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(f"{head}.{body}.{sig[:-2]}AA")
    forged = jwt.encode({"sub": str(uid), "role": "admin", "typ": "access"}, "wrong-secret-wrong-secret-wrong-secret",
                        algorithm="HS256")
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(forged)
    none_alg = jwt.encode({"sub": str(uid)}, key=None, algorithm="none")
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(none_alg)


def test_jwt_expired():
    s = get_settings()
    past = datetime.now(UTC) - timedelta(hours=1)
    tok = jwt.encode({"sub": str(uuid.uuid4()), "role": "owner", "iat": past, "exp": past + timedelta(minutes=1),
                      "iss": s.jwt_issuer, "aud": s.jwt_audience, "jti": "x", "typ": "access"},
                     s.jwt_secret.get_secret_value(), algorithm="HS256")
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(tok)

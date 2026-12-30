"""Password hashing (Argon2id) and login tokens (JWT)."""

from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

from app.core.config import Settings

# argon2-cffi's defaults follow the OWASP recommendation (argon2id, 64 MiB, 3 passes, 4 lanes).
hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """True only when the password matches. Any failure is a rejection, never an exception."""
    try:
        return hasher.verify(password_hash, password)
    except (Argon2Error, InvalidHashError):
        return False


def create_access_token(user_id: int, settings: Settings) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    secret = settings.jwt_secret.get_secret_value()
    return jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings) -> int:
    """Return the user id held by a valid, unexpired access token.

    Anything else (bad signature, expired, wrong shape) raises jwt.InvalidTokenError.
    """
    secret = settings.jwt_secret.get_secret_value()
    payload = jwt.decode(
        token,
        secret,
        algorithms=[settings.jwt_algorithm],  # pinned: a token may not choose its own algorithm
        options={"require": ["exp", "iat", "sub"]},
    )
    subject = payload["sub"]
    if payload.get("type") != "access" or not isinstance(subject, str) or not subject.isdigit():
        raise jwt.InvalidTokenError("not an access token")
    return int(subject)

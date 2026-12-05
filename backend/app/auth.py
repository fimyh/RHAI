"""Password hashing and stateless JWT session tokens.

There is no session table: the token carries the username, and `app.main`'s middleware
verifies it on every request. Revoking a token early means rotating `AUTH_SECRET`.
"""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import HTTPException, Request, status

from app import config

COOKIE_NAME = "rhai_session"
ALGORITHM = "HS256"
ROLES = ("admin", "recruiter", "guest")
DEFAULT_ROLE = "recruiter"
_ITERATIONS = 600_000
# A real hash so a missing user costs the same time as a wrong password (no username probing).
DUMMY_HASH = (
    "pbkdf2_sha256$600000$00000000000000000000000000000000$"
    "0000000000000000000000000000000000000000000000000000000000000000"
)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, expected = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), int(iterations)
        )
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(digest.hex(), expected)


def create_token(username: str, role: str = DEFAULT_ROLE) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": username,
            "role": role,
            "iat": now,
            "exp": now + timedelta(minutes=config.AUTH_TOKEN_TTL_MINUTES),
        },
        config.AUTH_SECRET,
        algorithm=ALGORITHM,
    )


def decode_token(token: str) -> tuple[str, str] | None:
    """Return `(username, role)`; a token minted before roles counts as a recruiter."""
    try:
        payload = jwt.decode(token, config.AUTH_SECRET, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        return None
    role = payload.get("role")
    return subject, role if isinstance(role, str) and role else DEFAULT_ROLE


def require_roles(*roles: str):
    """Dependency factory: 403 unless the authenticated user has one of these roles."""

    async def dependency(request: Request) -> str:
        role = getattr(request.state, "role", DEFAULT_ROLE)
        if role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed for this role")
        return role

    return dependency


def token_from_request(request: Request) -> str | None:
    cookie = request.cookies.get(COOKIE_NAME)
    if cookie:
        return cookie
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" and token else None

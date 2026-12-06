"""Password hashing and stateless JWT session tokens.

There is no session table: the token carries the username, and `app.main`'s middleware
verifies it on every request. The token also carries a per-user `ver` that the middleware compares
with `users.token_version`; bumping it (role edit, permission edit, password change) forces a
re-login on the next request.
"""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import HTTPException, Request, status

from app import config
from app.rbac import DEFAULT_ROLE_PERMISSIONS

COOKIE_NAME = "rhai_session"
ALGORITHM = "HS256"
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


def create_token(
    username: str,
    role: str = DEFAULT_ROLE,
    permissions: list[str] | None = None,
    version: int = 0,
) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": username,
            "role": role,
            "permissions": list(
                permissions if permissions is not None else DEFAULT_ROLE_PERMISSIONS.get(role, [])
            ),
            "ver": version,
            "iat": now,
            "exp": now + timedelta(minutes=config.AUTH_TOKEN_TTL_MINUTES),
        },
        config.AUTH_SECRET,
        algorithm=ALGORITHM,
    )


def decode_token(token: str) -> tuple[str, str, list[str], int] | None:
    """Return `(username, role, permissions, token_version)`; old tokens fall back to defaults."""
    try:
        payload = jwt.decode(token, config.AUTH_SECRET, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        return None
    role = payload.get("role")
    role = role if isinstance(role, str) and role else DEFAULT_ROLE
    raw = payload.get("permissions")
    if isinstance(raw, list):
        permissions = [value for value in raw if isinstance(value, str)]
    else:
        # Tokens minted before permissions existed fall back to the built-in role defaults.
        permissions = list(DEFAULT_ROLE_PERMISSIONS.get(role, []))
    raw_version = payload.get("ver")
    version = raw_version if isinstance(raw_version, int) else 0
    return subject, role, permissions, version


def require_permissions(*needed: str):
    """Dependency factory: 403 unless the authenticated role holds every permission."""

    async def dependency(request: Request) -> set[str]:
        held = set(getattr(request.state, "permissions", ()))
        if not set(needed) <= held:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed for this role")
        return held

    return dependency


def token_from_request(request: Request) -> str | None:
    cookie = request.cookies.get(COOKIE_NAME)
    if cookie:
        return cookie
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" and token else None

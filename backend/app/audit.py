"""Append-only audit trail: who did what, when. The auth middleware calls `record` for every
authenticated request; the login route logs both outcomes so failed attempts are visible.

Three reads stay out because they would bury real actions: the session probe (`/auth/me`) that runs
on every navigation, the upload page's `GET /documents/{id}` poll, and the audit page's own read.
"""

import re
from datetime import UTC, datetime

from fastapi import Request

_SKIP_PATHS = {"/auth/me", "/audit/logs"}
_POLL_PATH = re.compile(r"^/documents/[^/]+$")


def should_record(method: str, path: str) -> bool:
    if method in ("HEAD", "OPTIONS") or path in _SKIP_PATHS:
        return False
    # The upload page polls the status endpoint until the worker finishes.
    return not (method == "GET" and _POLL_PATH.match(path))


async def record(
    db,
    request: Request,
    *,
    username: str,
    role: str | None,
    status: int,
) -> None:
    """Insert one row; a Mongo hiccup must never break the request it describes."""
    try:
        await db.audit_logs.insert_one(
            {
                "at": datetime.now(UTC),
                "username": username,
                "role": role,
                "method": request.method,
                "path": request.url.path,
                "status": status,
                # No query string (filters can carry email/phone) and no body (CV text).
                "ip": request.client.host if request.client else None,
            }
        )
    except Exception:  # pragma: no cover - the action itself must still succeed
        pass

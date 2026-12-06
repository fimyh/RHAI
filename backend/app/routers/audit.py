"""Read-only view over `audit_logs`, the who-did-what trail written by `app.main`."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.auth import require_permissions
from app.db import get_db

# Audit reading shares `manage_users`: whoever can change access must be able to audit it.
router = APIRouter(prefix="/audit", tags=["audit"])


def _to_entry(doc: dict) -> dict:
    at = doc.get("at")
    if isinstance(at, datetime) and at.tzinfo is None:
        # Mongo hands back naive UTC; keep the JSON timestamp absolute for the browser.
        at = at.replace(tzinfo=UTC)
    return {
        "at": at,
        "username": doc.get("username"),
        "role": doc.get("role"),
        "method": doc.get("method"),
        "path": doc.get("path"),
        "status": doc.get("status"),
        "ip": doc.get("ip"),
    }


@router.get("/logs", dependencies=[Depends(require_permissions("manage_users"))])
async def list_logs(username: str | None = None, limit: int = 100) -> list[dict]:
    query = {"username": username} if username else {}
    limit = max(1, min(limit, 500))
    docs = await (
        get_db().audit_logs.find(query).sort("at", -1).limit(limit).to_list(length=limit)
    )
    return [_to_entry(doc) for doc in docs]

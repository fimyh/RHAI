"""Admin-managed roles: each role is a named set of permissions.

Permissions travel in the JWT, so an edit bumps `token_version` on every user holding the role and
their existing sessions get a 401 until they sign in again. The three built-in roles are seeded at
startup but always answer from `DEFAULT_ROLE_PERMISSIONS`, which keeps the API usable without Mongo
(tests, a fresh database).
"""

import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from app.auth import require_permissions
from app.db import get_db
from app.rbac import (
    DEFAULT_ROLE_PERMISSIONS,
    PERMISSIONS,
    PROTECTED_ROLE,
    clean_permissions,
)

router = APIRouter(
    prefix="/roles", tags=["roles"], dependencies=[Depends(require_permissions("manage_users"))]
)

_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


class _RolePermissions(BaseModel):
    permissions: list[str] = Field(default_factory=list)

    @field_validator("permissions")
    @classmethod
    def _known(cls, values: list[str]) -> list[str]:
        unknown = sorted(set(values) - set(PERMISSIONS))
        if unknown:
            raise ValueError(f"unknown permissions: {', '.join(unknown)}")
        return clean_permissions(values)


class RoleCreate(_RolePermissions):
    name: str

    @field_validator("name")
    @classmethod
    def _slug(cls, value: str) -> str:
        value = value.strip().lower()
        if not _NAME.match(value):
            raise ValueError("role name: 1-32 chars, lowercase letters, digits, '-' or '_'")
        return value


class RoleUpdate(_RolePermissions):
    pass


def _to_role(name: str, permissions, builtin: bool) -> dict:
    return {"name": name, "permissions": clean_permissions(permissions), "builtin": builtin}


@router.get("")
async def list_roles() -> list[dict]:
    stored = {doc["name"]: doc for doc in await get_db().roles.find({}).to_list(length=None)}
    names = list(DEFAULT_ROLE_PERMISSIONS) + sorted(
        set(stored) - set(DEFAULT_ROLE_PERMISSIONS)
    )
    return [
        _to_role(
            name,
            stored[name].get("permissions")
            if name in stored
            else DEFAULT_ROLE_PERMISSIONS[name],
            name in DEFAULT_ROLE_PERMISSIONS,
        )
        for name in names
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_role(payload: RoleCreate) -> dict:
    db = get_db()
    if payload.name in DEFAULT_ROLE_PERMISSIONS or await db.roles.find_one(
        {"name": payload.name}
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "role already exists")
    now = datetime.now(UTC)
    doc = {
        "name": payload.name,
        "permissions": payload.permissions,
        "builtin": False,
        "created_at": now,
        "updated_at": now,
    }
    await db.roles.insert_one(doc)
    return _to_role(doc["name"], doc["permissions"], False)


@router.patch("/{name}")
async def update_role(name: str, payload: RoleUpdate) -> dict:
    db = get_db()
    existing = await db.roles.find_one({"name": name})
    if existing is None and name not in DEFAULT_ROLE_PERMISSIONS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "role not found")
    if name == PROTECTED_ROLE and "manage_users" not in payload.permissions:
        # Without it nobody could open this page again to fix the mistake.
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"{PROTECTED_ROLE} must keep the manage_users permission"
        )
    now = datetime.now(UTC)
    if existing is None:
        await db.roles.insert_one(
            {
                "name": name,
                "permissions": payload.permissions,
                "builtin": True,
                "created_at": now,
                "updated_at": now,
            }
        )
    else:
        await db.roles.update_one(
            {"name": name}, {"$set": {"permissions": payload.permissions, "updated_at": now}}
        )
    current = clean_permissions(
        existing.get("permissions") if existing else DEFAULT_ROLE_PERMISSIONS[name]
    )
    if current != payload.permissions:
        await db.users.update_many({"role": name}, {"$inc": {"token_version": 1}})
    return _to_role(name, payload.permissions, name in DEFAULT_ROLE_PERMISSIONS)


@router.delete("/{name}")
async def delete_role(name: str) -> dict[str, bool]:
    db = get_db()
    if name in DEFAULT_ROLE_PERMISSIONS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "built-in roles cannot be deleted")
    if await db.users.find_one({"role": name}) is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "role is still assigned to a user")
    result = await db.roles.delete_one({"name": name})
    if not result.deleted_count:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "role not found")
    return {"deleted": True}

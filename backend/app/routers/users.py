"""User management over the `users` collection the JWT login reads.

Creating a user here is the HTTP twin of `scripts/create_user.py`; a role or password change bumps
`token_version`, so the user's existing session gets a 401 and must sign in again.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator

from app.auth import DEFAULT_ROLE, hash_password, require_permissions
from app.db import get_db
from app.rbac import permissions_for_role, role_exists

router = APIRouter(
    prefix="/users", tags=["users"], dependencies=[Depends(require_permissions("manage_users"))]
)


class _UserChange(BaseModel):
    role: str | None = None
    password: str | None = None

    @field_validator("password")
    @classmethod
    def _long_enough(cls, value: str | None) -> str | None:
        if value is not None and len(value) < 8:
            raise ValueError("password must be at least 8 characters")
        return value


class UserCreate(_UserChange):
    username: str = Field(min_length=1, max_length=64)
    password: str
    role: str = DEFAULT_ROLE

    @field_validator("username")
    @classmethod
    def _clean_username(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("username is required")
        return value


class UserUpdate(_UserChange):
    pass


def _to_user(doc: dict) -> dict:
    # The password hash never leaves the API.
    return {
        "username": doc["username"],
        "role": doc.get("role", DEFAULT_ROLE),
        "created_at": doc.get("created_at"),
        "updated_at": doc.get("updated_at"),
    }


@router.get("")
async def list_users() -> list[dict]:
    docs = await get_db().users.find({}).sort("username", 1).to_list(length=None)
    return [_to_user(doc) for doc in docs]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_user(payload: UserCreate) -> dict:
    db = get_db()
    if not await role_exists(db, payload.role):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"unknown role: {payload.role}")
    if await db.users.find_one({"username": payload.username}) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "user already exists")
    now = datetime.now(UTC)
    doc = {
        "username": payload.username,
        "password_hash": hash_password(payload.password),
        "role": payload.role,
        "created_at": now,
        "updated_at": now,
    }
    await db.users.insert_one(doc)
    return _to_user(doc)


@router.patch("/{username}")
async def update_user(username: str, payload: UserUpdate, request: Request) -> dict:
    db = get_db()
    existing = await db.users.find_one({"username": username})
    if existing is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found")
    if payload.role is not None:
        if not await role_exists(db, payload.role):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"unknown role: {payload.role}"
            )
        if username == request.state.user and "manage_users" not in await permissions_for_role(
            db, payload.role
        ):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "changing your own role would remove manage_users",
            )
    changes: dict = {"updated_at": datetime.now(UTC)}
    if payload.role is not None:
        changes["role"] = payload.role
    if payload.password is not None:
        changes["password_hash"] = hash_password(payload.password)
    if len(changes) == 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "nothing to update")
    await db.users.update_one(
        {"username": username}, {"$set": changes, "$inc": {"token_version": 1}}
    )
    return _to_user({**existing, **changes})


@router.delete("/{username}")
async def delete_user(username: str, request: Request) -> dict[str, bool]:
    if username == request.state.user:
        # Deleting the account you are signed in with is an easy way to lock yourself out.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "cannot delete your own account")
    result = await get_db().users.delete_one({"username": username})
    if not result.deleted_count:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found")
    return {"deleted": True}

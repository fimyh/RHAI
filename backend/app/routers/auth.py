"""Login/logout for the JWT cookie; every other route is gated by the middleware in `app.main`."""

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app import audit, config
from app.auth import COOKIE_NAME, DUMMY_HASH, create_token, verify_password
from app.db import get_db
from app.rbac import permissions_for_role

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str


@router.post("/login")
async def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, str]:
    db = get_db()
    user = await db.users.find_one({"username": payload.username})
    stored = user["password_hash"] if user else DUMMY_HASH
    if not verify_password(payload.password, stored) or user is None:
        await audit.record(db, request, username=payload.username, role=None, status=401)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    role = user.get("role", "recruiter")
    permissions = await permissions_for_role(db, role)
    response.set_cookie(
        COOKIE_NAME,
        create_token(payload.username, role, permissions, user.get("token_version", 0)),
        max_age=config.AUTH_TOKEN_TTL_MINUTES * 60,
        httponly=True,
        samesite="lax",
        # shortcut: no Secure flag because the dev stack is plain HTTP on localhost.
        # Set it to True (or a config flag) when the API is served over TLS.
        secure=False,
        path="/",
    )
    await audit.record(db, request, username=payload.username, role=role, status=200)
    return {"username": payload.username, "role": role}


@router.get("/me")
async def me(request: Request) -> dict[str, object]:
    return {
        "username": request.state.user,
        "role": request.state.role,
        "permissions": list(request.state.permissions),
    }


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}

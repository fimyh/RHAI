"""Login/logout for the JWT cookie; every other route is gated by the middleware in `app.main`."""

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel

from app import config
from app.auth import COOKIE_NAME, DUMMY_HASH, create_token, verify_password
from app.db import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login")
async def login(payload: LoginRequest, response: Response) -> dict[str, str]:
    user = await get_db().users.find_one({"username": payload.username})
    stored = user["password_hash"] if user else DUMMY_HASH
    if not verify_password(payload.password, stored) or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    response.set_cookie(
        COOKIE_NAME,
        create_token(payload.username, user.get("role", "recruiter")),
        max_age=config.AUTH_TOKEN_TTL_MINUTES * 60,
        httponly=True,
        samesite="lax",
        # shortcut: no Secure flag because the dev stack is plain HTTP on localhost.
        # Set it to True (or a config flag) when the API is served over TLS.
        secure=False,
        path="/",
    )
    return {"username": payload.username, "role": user.get("role", "recruiter")}


@router.get("/me")
async def me(request: Request) -> dict[str, str]:
    return {"username": request.state.user, "role": request.state.role}


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}

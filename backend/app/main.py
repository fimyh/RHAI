from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import audit
from app.auth import decode_token, token_from_request
from app.db import close, ensure_indexes, get_db
from app.routers import audit as audit_router
from app.routers import auth, candidates, documents, roles, users, workflow

# Swagger UI and the health probe stay open; `/auth/me` and `/auth/logout` do not.
PUBLIC_PATHS = {"/health", "/auth/login"}
PUBLIC_PREFIXES = ("/docs", "/redoc", "/openapi.json")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ensure_indexes()
    yield
    await close()


app = FastAPI(title="RHAI backend", version="0.1.0", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(candidates.router)
app.include_router(workflow.router)
app.include_router(users.router)
app.include_router(roles.router)
app.include_router(audit_router.router)


@app.middleware("http")
async def require_auth(request: Request, call_next):
    path = request.url.path
    if path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES):
        return await call_next(request)
    token = token_from_request(request)
    identity = decode_token(token) if token else None
    if identity is None:
        return JSONResponse({"detail": "Not authenticated"}, status_code=401)
    username, role, permissions, version = identity
    # One indexed lookup per request: a role/permission edit or password change bumps
    # `token_version`, which revokes the old token even though JWTs are self-contained.
    user = await get_db().users.find_one({"username": username})
    if user is None or user.get("token_version", 0) != version:
        return JSONResponse({"detail": "Session expired, sign in again"}, status_code=401)
    role = user.get("role", role)
    request.state.user, request.state.role, request.state.permissions = (
        username,
        role,
        permissions,
    )
    try:
        response = await call_next(request)
    except Exception:
        await audit.record(get_db(), request, username=username, role=role, status=500)
        raise
    if audit.should_record(request.method, path):
        await audit.record(
            get_db(), request, username=username, role=role, status=response.status_code
        )
    return response


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}

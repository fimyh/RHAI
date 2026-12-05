from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.auth import decode_token, token_from_request
from app.db import close, ensure_indexes
from app.routers import auth, candidates, documents, workflow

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


@app.middleware("http")
async def require_auth(request: Request, call_next):
    path = request.url.path
    if path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES):
        return await call_next(request)
    token = token_from_request(request)
    identity = decode_token(token) if token else None
    if identity is None:
        return JSONResponse({"detail": "Not authenticated"}, status_code=401)
    request.state.user, request.state.role = identity
    return await call_next(request)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}

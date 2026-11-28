from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.db import close, ensure_indexes
from app.routers import candidates, documents


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ensure_indexes()
    yield
    await close()


app = FastAPI(title="RHAI backend", version="0.1.0", lifespan=lifespan)
app.include_router(documents.router)
app.include_router(candidates.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}

import os
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = BACKEND_ROOT / ".env"


def _load_env(path: Path) -> None:
    """Load KEY=VALUE pairs from .env; real shell variables take precedence."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        raw_value = value
        value = value.strip()
        if value[:1] in {'"', "'"}:
            quote = value[0]
            end = value.find(quote, 1)
            value = value[1:end] if end != -1 else value[1:]
        else:
            for index, char in enumerate(raw_value):
                if char == "#" and (index == 0 or raw_value[index - 1].isspace()):
                    raw_value = raw_value[:index]
                    break
            value = raw_value.strip()
        os.environ.setdefault(key, value)


_load_env(ENV_FILE)

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "rhai")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "data/uploads"))
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))

MD_BACKUP_DIR = BACKEND_ROOT / os.getenv("MD_BACKUP_DIR", "extracted_md")
ARCHIVE_DIR = BACKEND_ROOT / os.getenv("ARCHIVE_DIR", "archive")
# 730 days ≈ 24 months; a plain day count keeps the arithmetic exact (no month-end surprises).
RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", "730"))

# OCR fallback for scanned PDFs (uv sync --extra ocr). Off by default: `needs_ocr` stays terminal.
OCR_ENABLED = os.getenv("OCR_ENABLED", "false").lower() in {"1", "true", "yes", "on"}
OCR_DPI = int(os.getenv("OCR_DPI", "200"))

LLM_ENABLED = os.getenv("LLM_ENABLED", "false").lower() in {"1", "true", "yes", "on"}
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").lower()
LLM_MODEL = os.getenv("LLM_MODEL", "llama3.1")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OPENROUTER_URL = os.getenv("OPENROUTER_URL", "https://openrouter.ai/api/v1")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "60"))
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "4096"))
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0"))
PROMPT_VERSION = os.getenv("LLM_PROMPT_VERSION", "cv-json-v5")

# Auth: sign JWTs with this secret. The default is for local dev only -- set AUTH_SECRET in
# backend/.env before the app leaves localhost; changing it invalidates every session.
AUTH_SECRET = os.getenv("AUTH_SECRET", "dev-insecure-secret-change-me-please")
AUTH_TOKEN_TTL_MINUTES = int(os.getenv("AUTH_TOKEN_TTL_MINUTES", "480"))

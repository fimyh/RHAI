from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.config import MONGO_DB, MONGO_URL
from app.rbac import DEFAULT_ROLE_PERMISSIONS

_client: AsyncMongoClient | None = None


def get_client() -> AsyncMongoClient:
    global _client
    if _client is None:
        # PyMongo async API. Motor is deprecated (EOL 2026) -- do not add it.
        _client = AsyncMongoClient(MONGO_URL, serverSelectionTimeoutMS=5000)
    return _client


def get_db() -> AsyncDatabase:
    return get_client()[MONGO_DB]


async def ensure_indexes() -> None:
    db = get_db()
    await db.documents.create_index("sha256", unique=True)
    await db.documents.create_index([("status", 1), ("created_at", 1)])
    await db.candidates.create_index("document_id", unique=True)
    await db.candidates.create_index("email")
    await db.candidates.create_index("skills")
    await db.candidates.create_index("dedupe_key")
    await db.candidate_profiles.create_index("document_id", unique=True)
    await db.candidate_profiles.create_index("contact.email")
    await db.candidate_profiles.create_index("skills")
    await db.candidate_profiles.create_index("work_experience.company")
    await db.workflow_logs.create_index(
        [("document_id", 1), ("pipeline", 1), ("step", 1), ("at", 1)], unique=True
    )
    await db.workflow_logs.create_index([("step", 1), ("status", 1), ("at", -1)])
    await db.users.create_index("username", unique=True)
    await db.roles.create_index("name", unique=True)
    await db.audit_logs.create_index([("at", -1)])
    # Built-in roles stay editable: only insert when missing, never overwrite an admin's changes.
    for name, permissions in DEFAULT_ROLE_PERMISSIONS.items():
        await db.roles.update_one(
            {"name": name},
            {"$setOnInsert": {"name": name, "permissions": permissions, "builtin": True}},
            upsert=True,
        )


async def close() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None

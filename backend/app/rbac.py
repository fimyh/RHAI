"""Roles and their permissions.

Permissions are coarse — one per kind of route — and travel in the JWT, so a role or permission
edit bumps the affected users' `token_version` and forces them to sign in again. The three built-in
roles are seeded into `roles` at startup but stay readable (and editable) without that seed, which
keeps tests Mongo-free.
"""

PERMISSIONS = (
    "view",
    "view_pii",
    "edit",
    "upload",
    "erase",
    "view_archived",
    "view_workflow",
    "ai_search",
    "manage_users",
)

# The anchor role: it may not lose `manage_users`, or no one could edit roles again.
PROTECTED_ROLE = "admin"

DEFAULT_ROLE_PERMISSIONS: dict[str, list[str]] = {
    "admin": list(PERMISSIONS),
    "recruiter": ["view", "view_pii", "edit", "upload", "ai_search"],
    "guest": ["view"],
}


def clean_permissions(values) -> list[str]:
    """Keep known permissions, in the canonical order, once each."""
    held = {value for value in values or () if isinstance(value, str)}
    return [permission for permission in PERMISSIONS if permission in held]


async def permissions_for_role(db, role: str) -> list[str]:
    doc = await db.roles.find_one({"name": role})
    if doc is not None:
        return clean_permissions(doc.get("permissions"))
    return list(DEFAULT_ROLE_PERMISSIONS.get(role, []))


async def role_exists(db, role: str) -> bool:
    if role in DEFAULT_ROLE_PERMISSIONS:
        return True
    return await db.roles.find_one({"name": role}) is not None

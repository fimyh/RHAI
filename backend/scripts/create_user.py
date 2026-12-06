"""Create or reset an RHAI login.

    uv run python -m scripts.create_user <username> <password> [--role admin|recruiter|guest]

Re-running with the same username rotates the password (and updates the role). Needs MongoDB.
"""

import argparse
import asyncio
from datetime import UTC, datetime

from app.auth import hash_password
from app.db import close, ensure_indexes, get_db
from app.rbac import role_exists


async def main() -> None:
    parser = argparse.ArgumentParser(description="Create or reset an RHAI login.")
    parser.add_argument("username")
    parser.add_argument("password")
    parser.add_argument("--role", default="recruiter", help="admin, recruiter, guest or a custom role")
    args = parser.parse_args()

    await ensure_indexes()
    if not await role_exists(get_db(), args.role):
        parser.error(f"unknown role: {args.role} (create it on the /users page first)")
    now = datetime.now(UTC)
    result = await get_db().users.update_one(
        {"username": args.username},
        {
            "$set": {
                "password_hash": hash_password(args.password),
                "role": args.role,
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
            "$inc": {"token_version": 1},
        },
        upsert=True,
    )
    print(
        f"{'updated' if result.matched_count else 'created'} user "
        f"{args.username!r} ({args.role})"
    )
    await close()


if __name__ == "__main__":
    asyncio.run(main())

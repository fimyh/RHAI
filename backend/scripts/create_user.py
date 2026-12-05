"""Create or reset an RHAI login.

    uv run python -m scripts.create_user <username> <password> [--role admin|recruiter|guest]

Re-running with the same username rotates the password (and updates the role). Needs MongoDB.
"""

import argparse
import asyncio
from datetime import UTC, datetime

from app.auth import hash_password
from app.db import close, ensure_indexes, get_db


async def main() -> None:
    parser = argparse.ArgumentParser(description="Create or reset an RHAI login.")
    parser.add_argument("username")
    parser.add_argument("password")
    parser.add_argument("--role", choices=("admin", "recruiter", "guest"), default="recruiter")
    args = parser.parse_args()

    await ensure_indexes()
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

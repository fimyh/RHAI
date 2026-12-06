"""Wipe every candidate, document and their files.

    uv run python -m scripts.clean_all --yes

Deletes all rows from `documents`, `candidates`, `candidate_profiles`,
`workflow_logs` and `audit_logs` (archived records included), then removes every
`.pdf` and `.md` file from `data/uploads/`, `extracted_md/`, `data/markdown/` and
`archive/`. Irreversible — `--yes` is required.
"""

import argparse
import asyncio
from pathlib import Path

from app import config
from app.db import close, get_db


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--yes",
        action="store_true",
        help="confirm the destructive wipe",
    )
    args = parser.parse_args()
    if not args.yes:
        parser.error("pass --yes to confirm the destructive wipe")

    db = get_db()

    deleted = {
        "documents": (await db.documents.delete_many({})).deleted_count,
        "candidates": (await db.candidates.delete_many({})).deleted_count,
        "candidate_profiles": (await db.candidate_profiles.delete_many({})).deleted_count,
        "workflow_logs": (await db.workflow_logs.delete_many({})).deleted_count,
        "audit_logs": (await db.audit_logs.delete_many({})).deleted_count,
    }

    # Every file copy that can exist for any document.
    file_globs = [
        (config.UPLOAD_DIR, "*.pdf"),
        (config.ARCHIVE_DIR, "*.pdf"),
        (config.ARCHIVE_DIR, "*.md"),
        (config.MD_BACKUP_DIR, "*.md"),
        (config.UPLOAD_DIR.parent / "markdown", "*.md"),
    ]
    removed_files = 0
    for directory, pattern in file_globs:
        if not directory.exists():
            continue
        for path in directory.glob(pattern):
            path.unlink()
            removed_files += 1

    print(
        f"deleted {deleted['documents']} documents, "
        f"{deleted['candidates']} candidates, "
        f"{deleted['candidate_profiles']} profiles, "
        f"{deleted['workflow_logs']} workflow logs, "
        f"{deleted['audit_logs']} audit logs, "
        f"removed {removed_files} files"
    )
    await close()


if __name__ == "__main__":
    asyncio.run(main())

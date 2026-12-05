"""Read-only extraction quality gate. No LLM, no writes -- run it after a prompt/model change.

    uv run python -m scripts.check_extraction

Exits 1 when a `done` document produced an unusable candidate, 0 otherwise. The corpus is real CV
text, so the expectations live in the database, never in a committed fixture.
"""

import argparse
import asyncio
import sys

from app.db import get_db, close

from app.models import DocumentStatus


def _flat(doc: dict) -> dict:
    return doc.get("contact") or {}


async def _report(fail_under: int) -> int:
    db = get_db()
    docs = [d async for d in db.documents.find(
        {"status": DocumentStatus.done, "archived": {"$ne": True}},
        {"sha256": 1, "original_filename": 1},
    ).sort("created_at", 1)]
    failures: list[str] = []
    models: dict[str, int] = {}
    no_quality = 0

    for doc in docs:
        candidate = await db.candidates.find_one({"document_id": doc["_id"], "archived": {"$ne": True}})
        name = doc.get("original_filename")
        if candidate is None:
            failures.append(f"{name}: no candidate row")
            continue
        model = candidate.get("extraction_model") or "?"
        models[model] = models.get(model, 0) + 1
        skills = len(candidate.get("skills") or [])
        experiences = len(candidate.get("experiences") or [])
        quality = candidate.get("quality")
        no_quality += quality is None
        print(
            f"  {name:<42} name={'y' if candidate.get('full_name') else 'N'} "
            f"email={'y' if candidate.get('email') else 'N'} "
            f"skills={skills:<3} exp={experiences:<3} "
            f"quality={quality['score'] if quality else '-'} {model}"
        )
        if not candidate.get("full_name"):
            failures.append(f"{name}: no full_name")
        if not candidate.get("email"):
            failures.append(f"{name}: no email")
        if skills < fail_under:
            failures.append(f"{name}: {skills} skills (< {fail_under})")
        if experiences < fail_under:
            failures.append(f"{name}: {experiences} experiences (< {fail_under})")

    print(f"\n{len(docs)} done document(s), models {models}, {no_quality} without an AI quality read")
    if failures:
        print("\nFAIL")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("OK")
    return 0


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fail-under", type=int, default=1, help="min skills and experiences per candidate")
    args = parser.parse_args()
    try:
        return await _report(args.fail_under)
    finally:
        await close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

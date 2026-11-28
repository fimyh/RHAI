"""Atomic .md backup of the text layer, independent of extraction success."""

from pathlib import Path

from app import config


def save_markdown_backup(doc: dict, markdown: str) -> Path:
    directory = Path(config.MD_BACKUP_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{doc['sha256']}.md"
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(markdown, encoding="utf-8")
    tmp.replace(path)
    return path

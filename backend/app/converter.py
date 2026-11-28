from pathlib import Path
from typing import Protocol

from markitdown import MarkItDown

MIN_USEFUL_CHARS = 200


class DocumentConverter(Protocol):
    """Seam: markitdown today, PyMuPDF/Azure Document Intelligence when PDF quality demands it."""

    def to_markdown(self, path: Path) -> str: ...


class MarkItDownConverter:
    """Sync and CPU-bound -- call it from a worker thread, never from a request handler."""

    def __init__(self) -> None:
        self._md = MarkItDown(enable_plugins=False)

    def to_markdown(self, path: Path) -> str:
        return self._md.convert(str(path)).markdown


def looks_scanned(markdown: str) -> bool:
    """markitdown does not OCR: an image-only PDF yields near-empty text.

    Heuristic -- calibrate the threshold against the client's real corpus before trusting it.
    """
    return len(markdown.strip()) < MIN_USEFUL_CHARS

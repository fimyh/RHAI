"""Text recovery for scanned PDFs: pypdfium2 renders pages, RapidOCR (ONNX, local) reads them.

OCR only recovers text. The output goes through the same `clean_profile` / extractor as a
markitdown result, so this is never a second extraction path.
"""

import logging
from pathlib import Path
from typing import Protocol

from app import config

log = logging.getLogger("ocr")


class OcrEngine(Protocol):
    """Seam: RapidOCR today, any local/remote OCR behind the same one-method interface."""

    def to_markdown(self, path: Path) -> str: ...


def reading_order(boxes, texts) -> str:
    """Rebuild text lines from OCR boxes: rows top-to-bottom, boxes in a row left-to-right."""
    lines = [
        (
            sum(float(p[1]) for p in box) / len(box),
            min(float(p[0]) for p in box),
            max(float(p[1]) for p in box) - min(float(p[1]) for p in box),
            text.strip(),
        )
        for box, text in zip(boxes, texts)
        if text and text.strip()
    ]
    if not lines:
        return ""
    lines.sort()
    heights = sorted(line[2] for line in lines)
    # Boxes on one visual row differ by a few pixels; consecutive lines differ by ~one height.
    row_gap = max(heights[len(heights) // 2], 1.0) * 0.6
    rows: list[list[tuple[float, str]]] = []
    row_y = 0.0
    for y, x, _, text in lines:
        if rows and y - row_y <= row_gap:
            rows[-1].append((x, text))
        else:
            rows.append([(x, text)])
            row_y = y
    return "\n".join(" ".join(text for _, text in sorted(row)) for row in rows)


class RapidOcrEngine:
    """Sync and CPU-bound -- call it from a worker thread, never from a request handler."""

    def __init__(self, dpi: int | None = None) -> None:
        from rapidocr import RapidOCR

        self._engine = RapidOCR()
        self._scale = (dpi or config.OCR_DPI) / 72

    def to_markdown(self, path: Path) -> str:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(path))
        pages = []
        try:
            for page in pdf:
                bitmap = page.render(scale=self._scale)
                try:
                    result = self._engine(bitmap.to_pil())
                finally:
                    bitmap.close()
                text = reading_order(
                    result.boxes if result.boxes is not None else [],
                    result.txts if result.txts is not None else [],
                )
                if text:
                    pages.append(text)
        finally:
            pdf.close()
        return "\n\n".join(pages)


def build_ocr() -> OcrEngine | None:
    """None unless OCR_ENABLED -- `needs_ocr` stays terminal when the extra is not installed."""
    if not config.OCR_ENABLED:
        return None
    try:
        return RapidOcrEngine()
    except ImportError:
        log.warning("OCR_ENABLED is set but the ocr extra is missing: uv sync --extra ocr")
        return None

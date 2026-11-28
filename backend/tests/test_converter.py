from pathlib import Path

from app.converter import MarkItDownConverter

SAMPLE = Path(__file__).parent / "fixtures" / "sample.pdf"


def test_markitdown_reads_pdf_text():
    """Guards the PDF dependency chain (markitdown -> pdfminer/pdfium) against upgrades.

    Asserts on content, not exact output: pdfminer whitespace shifts between versions.
    """
    markdown = MarkItDownConverter().to_markdown(SAMPLE)
    assert "john.doe@example.com" in markdown
    assert "Python" in markdown

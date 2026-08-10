"""General, language-agnostic PDF reader.

Reads a PDF into a :class:`DocumentRepresentation` (text + per-word coordinates).
This reader contains **no** document-specific or language-specific logic — that lives
in document profiles and the extraction engine. Empty pages and pages where
``extract_text()`` returns ``None`` are handled safely.
"""

from __future__ import annotations

import pdfplumber

from .models import DocumentPage, DocumentRepresentation, DocumentWord


def read_document(file_path: str) -> DocumentRepresentation:
    """Read a PDF file into a :class:`DocumentRepresentation`."""
    pages: list[DocumentPage] = []
    with pdfplumber.open(file_path) as pdf:
        for index, page in enumerate(pdf.pages, start=1):
            pages.append(_build_page(page, index))
    full_text = "\n".join(page.text for page in pages if page.text)
    return DocumentRepresentation(full_text=full_text, pages=pages)


def extract_full_text(file_path: str) -> str:
    """Compatibility helper for callers that only need plain text."""
    return read_document(file_path).full_text


def _build_page(page, page_number: int) -> DocumentPage:
    text = page.extract_text() or ""
    words: list[DocumentWord] = []
    for word in page.extract_words() or []:
        words.append(
            DocumentWord(
                text=word["text"],
                page_number=page_number,
                x0=float(word["x0"]),
                x1=float(word["x1"]),
                top=float(word["top"]),
                bottom=float(word["bottom"]),
            )
        )
    return DocumentPage(
        page_number=page_number,
        width=float(page.width),
        height=float(page.height),
        text=text,
        words=words,
    )

"""Helpers to build DocumentRepresentation objects for tests.

``doc_from_text`` is enough for anything that only reads ``full_text`` (e.g. the
resolver). ``doc_from_words`` builds a coordinate-bearing representation for the
coordinate-aware extractors.
"""

from __future__ import annotations

from pathlib import Path

from app.document_reader import DocumentPage, DocumentRepresentation, DocumentWord

FIXTURE_ROOT = (
    Path(__file__).parent
    / "fixtures"
    / "purchase_orders"
    / "business_central"
    / "mcr"
)


def doc_from_text(text: str) -> DocumentRepresentation:
    page = DocumentPage(
        page_number=1, width=612.0, height=792.0, text=text, words=[]
    )
    return DocumentRepresentation(full_text=text, pages=[page])


def doc_from_words(
    words: list[DocumentWord],
    *,
    page_number: int = 1,
    width: float = 612.0,
    height: float = 792.0,
    text: str | None = None,
) -> DocumentRepresentation:
    if text is None:
        text = " ".join(w.text for w in words)
    page = DocumentPage(
        page_number=page_number, width=width, height=height, text=text, words=words
    )
    return DocumentRepresentation(full_text=text, pages=[page])


def load_source_text(lang: str) -> str:
    return (FIXTURE_ROOT / lang / "source_text.txt").read_text(encoding="utf-8")

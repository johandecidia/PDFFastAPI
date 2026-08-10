"""Rich, language-agnostic document representation.

These models carry the raw text *and* per-word coordinates from the PDF so that
downstream, profile-driven extraction can reason about the visual layout (column
bands, header grids) instead of relying on a single linearized text stream.
"""

from __future__ import annotations

from pydantic import BaseModel


class DocumentWord(BaseModel):
    """A single positioned token as reported by ``pdfplumber.extract_words()``."""

    text: str
    page_number: int
    x0: float
    x1: float
    top: float
    bottom: float

    @property
    def x_center(self) -> float:
        return (self.x0 + self.x1) / 2


class DocumentPage(BaseModel):
    page_number: int
    width: float
    height: float
    text: str
    words: list[DocumentWord]


class DocumentRepresentation(BaseModel):
    """Full document: linearized ``full_text`` plus per-page words with coordinates."""

    full_text: str
    pages: list[DocumentPage]

    @property
    def all_words(self) -> list[DocumentWord]:
        return [word for page in self.pages for word in page.words]

    def page(self, page_number: int) -> DocumentPage | None:
        for page in self.pages:
            if page.page_number == page_number:
                return page
        return None

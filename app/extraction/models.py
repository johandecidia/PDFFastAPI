"""Internal extraction result models.

``ExtractedValue`` carries not just the value but the strategy that produced it, a
confidence, the source page, and any warning codes — valuable for tests and logging.
This metadata is internal; the API exposes only the resolved values.
"""

from __future__ import annotations

from pydantic import BaseModel


class ExtractedValue(BaseModel):
    value: str | None
    strategy: str
    confidence: float = 1.0
    page_number: int | None = None
    warning_codes: list[str] = []


class ExtractionResult(BaseModel):
    # canonical field name -> extracted value
    fields: dict[str, ExtractedValue] = {}
    warning_codes: list[str] = []

    def get(self, name: str) -> ExtractedValue | None:
        return self.fields.get(name)

    def value(self, name: str) -> str | None:
        found = self.fields.get(name)
        return found.value if found else None

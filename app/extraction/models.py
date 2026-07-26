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


class PartyValue(BaseModel):
    company: str | None = None
    contact: str | None = None
    address: str | None = None
    postal_code: str | None = None
    city: str | None = None
    country: str | None = None
    vat_registration_no: str | None = None
    strategy: str = "block_between_anchors"
    page_number: int | None = None

    def is_empty(self) -> bool:
        return not any(
            [
                self.company,
                self.contact,
                self.address,
                self.postal_code,
                self.city,
                self.vat_registration_no,
            ]
        )


class LineItemValue(BaseModel):
    item_no: str | None = None
    description: str | None = None
    quantity: str | None = None          # normalized decimal string
    unit_of_measure: str | None = None
    unit_price: str | None = None        # normalized decimal string
    amount: str | None = None            # normalized decimal string
    strategy: str = "coordinate_table"
    warning_codes: list[str] = []


class ExtractionResult(BaseModel):
    # canonical field name -> extracted value
    fields: dict[str, ExtractedValue] = {}
    vendor: PartyValue | None = None
    ship_to: PartyValue | None = None
    line_items: list[LineItemValue] = []
    warning_codes: list[str] = []

    def get(self, name: str) -> ExtractedValue | None:
        return self.fields.get(name)

    def value(self, name: str) -> str | None:
        found = self.fields.get(name)
        return found.value if found else None

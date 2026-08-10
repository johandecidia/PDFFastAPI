from decimal import Decimal
from typing import Optional
from pydantic import BaseModel


class LineItem(BaseModel):
    item_no: str
    description: str
    quantity: Decimal
    unit_of_measure: str
    unit_price: Decimal
    amount: Decimal


class Party(BaseModel):
    company: Optional[str] = None
    contact: Optional[str] = None
    vat_registration_no: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None


class PurchaseOrder(BaseModel):
    document_type: str = "purchase_order"
    purchase_order_number: str
    vendor_number: Optional[str] = None
    order_date: Optional[str] = None
    # Mapped from the document's "Shipment Date" / "Leveransdatum" field — not
    # necessarily a universal Business Central definition.
    expected_receipt_date: Optional[str] = None
    payment_terms: Optional[str] = None
    shipment_method: Optional[str] = None
    note_of_goods: Optional[str] = None
    currency: Optional[str] = "EUR"
    vendor: Optional[Party] = None
    ship_to: Optional[Party] = None
    purchaser: Optional[str] = None
    line_items: list[LineItem]
    amount_excl_vat: Decimal


class ExtractionResponse(BaseModel):
    status: str
    confidence: float
    requires_review: bool
    warnings: list[str]
    # Additive metadata (does not break existing clients).
    warning_codes: list[str] = []
    detected_language: Optional[str] = None
    profile_key: Optional[str] = None
    profile_version: Optional[int] = None
    data: Optional[PurchaseOrder] = None

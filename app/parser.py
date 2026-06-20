import re
from decimal import Decimal, InvalidOperation
from typing import Optional

from app.schemas import ExtractionResponse, LineItem, Party, PurchaseOrder


def parse_decimal(value: str) -> Decimal:
    cleaned = value.strip().replace(" ", "").replace(",", ".")
    return Decimal(cleaned)


def find(pattern: str, text: str, default=None) -> Optional[str]:
    match = re.search(pattern, text, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return default


def parse_mcr_purchase_order(text: str) -> ExtractionResponse:
    warnings: list[str] = []

    po_number = find(r"Purchase Order\s+(?:No\.?|Number)?\s*[:\-]?\s*(\S+)", text)
    if not po_number:
        po_number = find(r"Order No\.?\s*[:\-]?\s*(\S+)", text)
    if not po_number:
        po_number = find(r"PO\s*(?:No\.?|#|Number)?\s*[:\-]?\s*(\S+)", text)

    if not po_number:
        warnings.append("Purchase order number not found")
        po_number = "UNKNOWN"

    vendor_number = find(r"Vendor\s+(?:No\.?|Number|Code)\s*[:\-]?\s*(\S+)", text)
    order_date = find(r"(?:Order\s+)?Date\s*[:\-]?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{2,4})", text)
    payment_terms = find(r"Payment\s+Terms?\s*[:\-]?\s*(.+?)(?:\n|$)", text)
    note_of_goods = find(r"Note\s+of\s+Goods?\s*[:\-]?\s*(.+?)(?:\n|$)", text)
    vat_no = find(r"VAT\s+(?:Registration\s+)?(?:No\.?|Number)\s*[:\-]?\s*(\S+)", text)
    currency = find(r"\b(EUR|USD|SEK|GBP|NOK|DKK)\b", text) or "EUR"

    # Parse line items: e.g. "ART10247 Vändskiva (komplett) 1 Pieces 5,00 5,00"
    line_items: list[LineItem] = []
    line_pattern = re.compile(
        r"(\w+)\s+(.+?)\s+(\d+(?:[.,]\d+)?)\s+(Pieces|Pcs|EA|PCS|KG|M|Stk|st)\s+([\d\s.,]+)\s+([\d\s.,]+)",
        re.IGNORECASE,
    )
    for match in line_pattern.finditer(text):
        try:
            item_no = match.group(1)
            description = match.group(2).strip()
            quantity = parse_decimal(match.group(3))
            uom = match.group(4)
            unit_price = parse_decimal(match.group(5))
            amount = parse_decimal(match.group(6))
            line_items.append(
                LineItem(
                    item_no=item_no,
                    description=description,
                    quantity=quantity,
                    unit_of_measure=uom,
                    unit_price=unit_price,
                    amount=amount,
                )
            )
        except (InvalidOperation, ValueError):
            warnings.append(f"Could not parse line item: {match.group(0)}")

    if not line_items:
        warnings.append("No line items found")

    # Parse total from e.g. "EUR 5,00" or "Total EUR 5,00"
    total_match = re.search(
        r"(?:Total\s+)?(?:EUR|USD|SEK|GBP|NOK|DKK)\s+([\d\s.,]+)", text, re.IGNORECASE
    )
    amount_excl_vat = Decimal("0")
    if total_match:
        try:
            amount_excl_vat = parse_decimal(total_match.group(1))
        except InvalidOperation:
            warnings.append("Could not parse total amount")
    else:
        warnings.append("Total amount not found")

    # Validate line item sum matches total
    if line_items and amount_excl_vat > 0:
        calculated = sum(item.amount for item in line_items)
        if calculated != amount_excl_vat:
            warnings.append(
                f"Line items sum ({calculated}) does not match total ({amount_excl_vat})"
            )

    vendor = Party(vat_registration_no=vat_no) if vat_no else None

    po = PurchaseOrder(
        purchase_order_number=po_number,
        vendor_number=vendor_number,
        order_date=order_date,
        payment_terms=payment_terms,
        note_of_goods=note_of_goods,
        currency=currency,
        vendor=vendor,
        line_items=line_items,
        amount_excl_vat=amount_excl_vat,
    )

    has_issues = bool(warnings)
    return ExtractionResponse(
        status="needs_review" if has_issues else "completed",
        confidence=0.70 if has_issues else 0.95,
        requires_review=has_issues,
        warnings=warnings,
        data=po,
    )

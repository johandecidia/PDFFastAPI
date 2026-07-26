import re
from decimal import Decimal, InvalidOperation
from typing import Optional

from app.schemas import ExtractionResponse, LineItem, Party, PurchaseOrder


def parse_decimal(value: str) -> Decimal:
    cleaned = value.strip().replace(" ", "").replace(",", ".")
    return Decimal(cleaned)


def find(pattern: str, text: str, default=None, flags=re.IGNORECASE) -> Optional[str]:
    match = re.search(pattern, text, flags)
    if match:
        return match.group(1).strip()
    return default


def normalize_date(date_str: str) -> str:
    """Normalize YY-MM-DD or YY.MM.DD to YYYY-MM-DD."""
    normalized = date_str.replace(".", "-").replace("/", "-")
    parts = normalized.split("-")
    if len(parts) == 3 and len(parts[0]) == 2:
        parts[0] = "20" + parts[0]
    return "-".join(parts)


def _parse_party_lines(lines: list[str]) -> dict:
    """Parse ordered address lines into Party field dict.

    Expected order: company, contact, [address lines...], postal+city, [country]

    Country detection: last line is treated as country only when it contains
    no digits AND there are at least 4 lines total (so it can't be the
    postal+city line that happens to be all-alpha, e.g. a city-only line).
    """
    result: dict = dict(company=None, contact=None, address=None,
                        postal_code=None, city=None, country=None)
    if not lines:
        return result
    result["company"] = lines[0]
    if len(lines) < 2:
        return result
    result["contact"] = lines[1]
    if len(lines) < 3:
        return result

    if len(lines) >= 4 and re.match(r'^[A-Za-z\s]+$', lines[-1]):
        result["country"] = lines[-1]
        postal_city_line = lines[-2]
        address_lines = lines[2:-2]
    else:
        postal_city_line = lines[-1]
        address_lines = lines[2:-1]

    result["address"] = ", ".join(address_lines) if address_lines else None

    # Split "638 56 Bessenbach" → postal="638 56", city="Bessenbach"
    # Split "637044 Singapore"  → postal="637044", city="Singapore"
    # Split "Nantong"           → postal=None,     city="Nantong"
    parts = postal_city_line.split()
    digit_parts: list[str] = []
    city_parts: list[str] = []
    switched = False
    for part in parts:
        if not switched and re.match(r'^\d+$', part):
            digit_parts.append(part)
        else:
            switched = True
            city_parts.append(part)
    result["postal_code"] = " ".join(digit_parts) or None
    result["city"] = " ".join(city_parts) or None
    return result


def parse_mcr_purchase_order(text: str) -> ExtractionResponse:
    warnings: list[str] = []

    # PO number and vendor number.
    # pdfplumber linearizes the BC three-column header (No. / Vendor No. / Page)
    # so that each *value* lands on the line directly ABOVE its label, e.g.:
    #     100000            <- No. value
    #     No.
    #     L00141            <- Vendor No. value
    #     Vendor No. Page
    # Try that value-before-label layout first, then fall back to the older
    # single-line "No. Vendor No. Page 100000 L00141 1" form and generic patterns.
    po_number = find(r"^(\d+)\s*\nNo\.\s*$", text, flags=re.IGNORECASE | re.MULTILINE)
    if not po_number:
        po_number = find(r"No\.\s+Vendor No\.\s+Page\s+(\d+)", text, flags=re.IGNORECASE | re.DOTALL)
    if not po_number:
        po_number = find(r"Order No\.?\s*[:\-]?\s*(\S+)", text)
    if not po_number:
        po_number = find(r"PO\s*(?:No\.?|#|Number)?\s*[:\-]?\s*(\S+)", text)
    if not po_number:
        warnings.append("Purchase order number not found")
        po_number = "UNKNOWN"

    vendor_number = find(r"^(\w+)\s*\nVendor No\.", text, flags=re.IGNORECASE | re.MULTILINE)
    if not vendor_number:
        vendor_number = find(r"No\.\s+Vendor No\.\s+Page\s+\d+\s+(\w+)", text, flags=re.IGNORECASE | re.DOTALL)
    if not vendor_number:
        vendor_number = find(r"Vendor\s+(?:No\.?|Number|Code)\s*[:\-]?\s*(\S+)", text)

    # Order date: "Order Date 24-08-16" → normalize to "2024-08-16"
    raw_date = find(r"Order Date\s+(\d{2}[-./]\d{2}[-./]\d{2})", text)
    if not raw_date:
        raw_date = find(r"(?:Order\s+)?Date\s*[:\-]?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{2,4})", text)
    order_date = normalize_date(raw_date) if raw_date else None

    # Payment terms: "Payment Terms 30 dagar netto" — stop before "VAT Registration" if on same line
    payment_terms = find(
        r"Payment Terms[ \t]+(.+?)(?=[ \t]+VAT Registration|$)",
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    )

    # Note of goods — use [ \t] to avoid crossing newline when field is empty
    note_of_goods = find(r"Note of Goods[ \t]+([A-Z0-9]+)", text)

    # Vendor contact: "Buy-from Contact Karin Schaefer"
    vendor_contact = find(r"Buy-from Contact\s+(.+)$", text, flags=re.IGNORECASE | re.MULTILINE)

    # Purchaser: "Purchaser Per Järhult" — use [ \t] so a standalone "Purchaser" line returns null
    purchaser = find(r"Purchaser[ \t]+(.+)$", text, flags=re.IGNORECASE | re.MULTILINE)

    # -----------------------------------------------------------------------
    # Address block parsing
    #
    # pdf_reader.py handles two-column pages by extracting each column
    # separately, so the parser always sees clean single-column blocks.
    # PDF 1/2: only "Buy-from Address" block present.
    # PDF 3:   "Ship-to Address" block + "Buy-from Address" block (separate).
    # -----------------------------------------------------------------------
    ship_to_data: dict = {}
    ship_to_block = re.search(
        r"Ship-to Address\s*\n(.*?)(?=Buy-from Address|Order Date|Shipment Date)",
        text, re.DOTALL | re.IGNORECASE,
    )
    if ship_to_block:
        lines = [l.strip() for l in ship_to_block.group(1).split("\n") if l.strip()]
        ship_to_data = _parse_party_lines(lines)

    vendor_data: dict = {}
    buy_from_block = re.search(
        r"Buy-from Address\s*\n(.*?)(?=Order Date|Shipment Date|Payment Terms)",
        text, re.DOTALL,
    )
    if buy_from_block:
        lines = [l.strip() for l in buy_from_block.group(1).split("\n") if l.strip()]
        vendor_data = _parse_party_lines(lines)

    # Vendor VAT — require country-code prefix + digits to avoid matching "SWIFT" from MCR footer
    vat_no = find(r"VAT Registration No\.\s+([A-Z]{2}\d\w*)", text)

    currency = find(r"\b(EUR|USD|SEK|GBP|NOK|DKK)\b", text) or "EUR"

    # Line items: "ART10247 Vändskiva (komplett) 1Pieces 5,00 5,00"
    line_items: list[LineItem] = []
    line_pattern = re.compile(
        r"(ART\d+)\s+(.+?)\s+(\d+(?:[.,]\d+)?)\s*(Pieces|Pcs|Each|EA|Stk|st)\s+([\d\s]+,\d{2})\s+([\d\s]+,\d{2})",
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

    # Total: "EUR 5,00" or "USD 3 415,00"
    total_match = re.search(
        r"(?:Total\s+)?(?:EUR|USD|SEK|GBP|NOK|DKK)\s+([\d\s,]+,\d{2})", text, re.IGNORECASE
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

    vendor = Party(
        company=vendor_data.get("company"),
        contact=vendor_contact or vendor_data.get("contact"),
        vat_registration_no=vat_no,
        address=vendor_data.get("address"),
        postal_code=vendor_data.get("postal_code"),
        city=vendor_data.get("city"),
        country=vendor_data.get("country"),
    ) if any([vendor_data.get("company"), vendor_contact, vat_no]) else None

    ship_to = Party(
        company=ship_to_data.get("company"),
        contact=ship_to_data.get("contact"),
        address=ship_to_data.get("address"),
        postal_code=ship_to_data.get("postal_code"),
        city=ship_to_data.get("city"),
        country=ship_to_data.get("country"),
    ) if ship_to_data.get("company") else None

    po = PurchaseOrder(
        purchase_order_number=po_number,
        vendor_number=vendor_number,
        order_date=order_date,
        payment_terms=payment_terms,
        note_of_goods=note_of_goods,
        currency=currency,
        vendor=vendor,
        ship_to=ship_to,
        purchaser=purchaser,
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

"""Purchase order validation: structured warnings, line/total checks, status.

Turns the resolver + extraction results into deterministic, de-duplicated warnings, a
confidence score and a status. Row math and totals are checked with a named ``Decimal``
tolerance. A result carrying ``UNKNOWN`` or a critical error can never be ``completed``.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel

from app.extraction.models import ExtractionResult
from app.profiles.resolver import ResolvedProfile

from .confidence import ConfidenceInputs, compute_confidence, decide_status

# Named tolerances (never a magic number sprinkled through the code).
LINE_AMOUNT_TOLERANCE = Decimal("0.02")
TOTAL_TOLERANCE = Decimal("0.02")

UNKNOWN = "UNKNOWN"

Severity = Literal["info", "warning", "error"]

# code -> (human message, severity). Order defines the deterministic warning order.
WARNING_CATALOG: dict[str, tuple[str, Severity]] = {
    "unknown_document_profile": ("No matching document profile was found", "error"),
    "ambiguous_document_profile": ("Multiple document profiles matched too closely", "error"),
    "purchase_order_number_not_found": ("Purchase order number not found", "error"),
    "vendor_number_not_found": ("Vendor number not found", "warning"),
    "order_date_not_found": ("Order date not found", "warning"),
    "currency_not_found": ("Currency could not be determined", "warning"),
    "no_line_items": ("No line items found", "error"),
    "line_item_parse_failed": ("A line item could not be parsed", "warning"),
    "line_amount_mismatch": ("A line amount does not equal quantity x unit price", "warning"),
    "line_items_total_mismatch": ("Line items sum does not match the total", "warning"),
    "total_amount_not_found": ("Total amount (excl. VAT) not found", "warning"),
    "unsupported_number_format": ("A number could not be parsed", "warning"),
    "unsupported_date_format": ("A date could not be parsed", "warning"),
    "legacy_line_parser_used": ("Line items were parsed with the legacy parser", "info"),
    "legacy_parser_fallback_used": ("Extraction fell back to the legacy parser", "warning"),
}

_CRITICAL_CODES = {
    "unknown_document_profile",
    "ambiguous_document_profile",
    "purchase_order_number_not_found",
    "no_line_items",
}


class WarningItem(BaseModel):
    code: str
    message: str
    severity: Severity
    field: str | None = None


class ValidationOutcome(BaseModel):
    status: str
    requires_review: bool
    confidence: float
    warnings: list[WarningItem]
    warning_codes: list[str]


def make_warning(code: str, field: str | None = None) -> WarningItem:
    message, severity = WARNING_CATALOG.get(code, (code, "warning"))
    return WarningItem(code=code, message=message, severity=severity, field=field)


def _to_decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


def _dedup_ordered(codes: list[str]) -> list[str]:
    known = list(WARNING_CATALOG.keys())
    present = set(codes)
    ordered = [c for c in known if c in present]
    # Preserve any non-catalog codes (should not happen) after the known ones.
    ordered.extend(c for c in codes if c not in WARNING_CATALOG and c not in ordered)
    return ordered


def validate(resolved: ResolvedProfile, extraction: ExtractionResult) -> ValidationOutcome:
    codes: list[str] = list(resolved.warning_codes) + list(extraction.warning_codes)

    po_number = extraction.value("purchase_order_number")
    if not po_number or po_number == UNKNOWN:
        codes.append("purchase_order_number_not_found")
    if not extraction.value("vendor_number"):
        codes.append("vendor_number_not_found")
    if not extraction.value("order_date"):
        codes.append("order_date_not_found")
    if not extraction.value("currency"):
        codes.append("currency_not_found")

    amount_excl_vat = _to_decimal(extraction.value("amount_excl_vat"))
    if amount_excl_vat is None:
        codes.append("total_amount_not_found")

    if not extraction.line_items:
        codes.append("no_line_items")

    line_math_errors = _check_line_math(extraction, codes)
    total_mismatch = _check_total(extraction, amount_excl_vat, codes)

    codes = _dedup_ordered(codes)
    critical = bool(_CRITICAL_CODES & set(codes))

    confidence = compute_confidence(
        ConfidenceInputs(
            weak_profile=resolved.status_hint == "needs_review",
            po_missing="purchase_order_number_not_found" in codes,
            vendor_missing="vendor_number_not_found" in codes,
            order_date_missing="order_date_not_found" in codes,
            no_line_items="no_line_items" in codes,
            line_math_errors=line_math_errors,
            total_mismatch=total_mismatch,
            total_missing="total_amount_not_found" in codes,
            legacy_fallback="legacy_line_parser_used" in codes
            or "legacy_parser_fallback_used" in codes,
        )
    )
    status, requires_review = decide_status(confidence, critical)

    return ValidationOutcome(
        status=status,
        requires_review=requires_review,
        confidence=confidence,
        warnings=[make_warning(c) for c in codes],
        warning_codes=codes,
    )


def _check_line_math(extraction: ExtractionResult, codes: list[str]) -> int:
    errors = 0
    for item in extraction.line_items:
        quantity = _to_decimal(item.quantity)
        unit_price = _to_decimal(item.unit_price)
        amount = _to_decimal(item.amount)
        if quantity is None or unit_price is None or amount is None:
            continue
        if abs(quantity * unit_price - amount) > LINE_AMOUNT_TOLERANCE:
            codes.append("line_amount_mismatch")
            errors += 1
    return errors


def _check_total(
    extraction: ExtractionResult, amount_excl_vat: Decimal | None, codes: list[str]
) -> bool:
    if not extraction.line_items or amount_excl_vat is None:
        return False
    total = sum(
        (_to_decimal(item.amount) or Decimal(0) for item in extraction.line_items),
        Decimal(0),
    )
    if abs(total - amount_excl_vat) > TOTAL_TOLERANCE:
        codes.append("line_items_total_mismatch")
        return True
    return False

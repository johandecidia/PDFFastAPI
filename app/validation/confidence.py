"""Confidence scoring and status decision.

Deductions and the review threshold live here as named constants (never magic numbers
scattered across the code) so they can be tuned and tested in one place.
"""

from __future__ import annotations

from dataclasses import dataclass

# Confidence deductions.
WEAK_PROFILE_MATCH = 0.15
PO_NUMBER_MISSING = 0.40
VENDOR_NUMBER_MISSING = 0.15
ORDER_DATE_MISSING = 0.10
NO_LINE_ITEMS = 0.50
LINE_MATH_ERROR_EACH = 0.10
LINE_MATH_ERROR_CAP = 0.30
TOTAL_MISMATCH = 0.15
TOTAL_MISSING = 0.15
LEGACY_FALLBACK = 0.05

# Below this, a result requires human review.
CONFIDENCE_THRESHOLD = 0.85


@dataclass
class ConfidenceInputs:
    weak_profile: bool = False
    po_missing: bool = False
    vendor_missing: bool = False
    order_date_missing: bool = False
    no_line_items: bool = False
    line_math_errors: int = 0
    total_mismatch: bool = False
    total_missing: bool = False
    legacy_fallback: bool = False


def compute_confidence(inputs: ConfidenceInputs) -> float:
    confidence = 1.0
    if inputs.weak_profile:
        confidence -= WEAK_PROFILE_MATCH
    if inputs.po_missing:
        confidence -= PO_NUMBER_MISSING
    if inputs.vendor_missing:
        confidence -= VENDOR_NUMBER_MISSING
    if inputs.order_date_missing:
        confidence -= ORDER_DATE_MISSING
    if inputs.no_line_items:
        confidence -= NO_LINE_ITEMS
    confidence -= min(inputs.line_math_errors * LINE_MATH_ERROR_EACH, LINE_MATH_ERROR_CAP)
    if inputs.total_mismatch:
        confidence -= TOTAL_MISMATCH
    if inputs.total_missing:
        confidence -= TOTAL_MISSING
    if inputs.legacy_fallback:
        confidence -= LEGACY_FALLBACK
    return max(0.0, min(1.0, round(confidence, 4)))


def decide_status(confidence: float, critical_error: bool) -> tuple[str, bool]:
    """Return (status, requires_review)."""
    if critical_error or confidence < CONFIDENCE_THRESHOLD:
        return "needs_review", True
    return "completed", False

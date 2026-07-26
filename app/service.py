"""Extraction pipeline orchestration.

Ties the pieces together:

    document -> resolve profile -> extract -> validate -> response

English documents are protected by a legacy fallback: if the new engine hits a critical
error, the legacy regex parser runs and, if it produces a usable result, its output is
returned with a ``legacy_parser_fallback_used`` flag. Swedish documents use the new
engine only. All values that matter for money are ``Decimal``.
"""

from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation

from app.document_reader import DocumentRepresentation
from app.extraction import (
    ExtractionResult,
    PurchaseOrderExtractionEngine,
    PartyValue,
)
from app.legacy import parse_mcr_purchase_order
from app.profiles import ProfileRepository, resolve_profile
from app.profiles.resolver import ResolvedProfile
from app.schemas import ExtractionResponse, LineItem, Party, PurchaseOrder
from app.validation import CRITICAL_CODES, ValidationOutcome, validate

logger = logging.getLogger("pdf_extractor")

UNKNOWN = "UNKNOWN"


def extract_purchase_order(
    document: DocumentRepresentation,
    repository: ProfileRepository,
    engine: PurchaseOrderExtractionEngine,
    *,
    language: str | None = None,
    profile_key: str | None = None,
) -> ExtractionResponse:
    resolved = resolve_profile(
        document, repository, language_hint=language, profile_key=profile_key
    )

    if resolved.profile is None:
        # Unknown or ambiguous document — never fabricate a result.
        outcome = validate(resolved, ExtractionResult())
        return _build_response(resolved, None, outcome)

    extraction = engine.extract(document, resolved.profile)
    outcome = validate(resolved, extraction)

    if resolved.profile.language == "en" and _has_critical(outcome):
        fallback = _legacy_fallback(document, resolved)
        if fallback is not None:
            return fallback

    return _build_response(resolved, _assemble(extraction, resolved), outcome)


def textless_response() -> ExtractionResponse:
    return ExtractionResponse(
        status="needs_review",
        confidence=0.0,
        requires_review=True,
        warnings=["No text could be extracted from the document"],
        warning_codes=[],
        data=None,
    )


# --------------------------------------------------------------------------- #
def _has_critical(outcome: ValidationOutcome) -> bool:
    return bool(CRITICAL_CODES & set(outcome.warning_codes))


def _legacy_fallback(
    document: DocumentRepresentation, resolved: ResolvedProfile
) -> ExtractionResponse | None:
    try:
        legacy = parse_mcr_purchase_order(document.full_text)
    except Exception:  # never leak a parser error to the client
        logger.exception("Legacy fallback parser raised")
        return None

    if (
        legacy.data is None
        or legacy.data.purchase_order_number == UNKNOWN
        or not legacy.data.line_items
    ):
        return None

    warnings = [*legacy.warnings, "Extraction fell back to the legacy parser"]
    return ExtractionResponse(
        status=legacy.status,
        confidence=legacy.confidence,
        requires_review=legacy.requires_review,
        warnings=warnings,
        warning_codes=["legacy_parser_fallback_used"],
        detected_language=resolved.detected_language,
        profile_key=resolved.profile.profile_key if resolved.profile else None,
        profile_version=resolved.profile.version if resolved.profile else None,
        data=legacy.data,
    )


def _to_decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


def _party(value: PartyValue | None) -> Party | None:
    if value is None or value.is_empty():
        return None
    return Party(
        company=value.company,
        contact=value.contact,
        vat_registration_no=value.vat_registration_no,
        address=value.address,
        postal_code=value.postal_code,
        city=value.city,
        country=value.country,
    )


def _assemble(extraction: ExtractionResult, resolved: ResolvedProfile) -> PurchaseOrder:
    items: list[LineItem] = []
    for value in extraction.line_items:
        if None in (value.item_no, value.quantity, value.unit_price, value.amount):
            continue  # incomplete row (already flagged via warnings)
        items.append(
            LineItem(
                item_no=value.item_no,
                description=value.description or "",
                quantity=Decimal(value.quantity),
                unit_of_measure=value.unit_of_measure or "",
                unit_price=Decimal(value.unit_price),
                amount=Decimal(value.amount),
            )
        )

    return PurchaseOrder(
        purchase_order_number=extraction.value("purchase_order_number") or UNKNOWN,
        vendor_number=extraction.value("vendor_number"),
        order_date=extraction.value("order_date"),
        expected_receipt_date=extraction.value("expected_receipt_date"),
        payment_terms=extraction.value("payment_terms"),
        shipment_method=extraction.value("shipment_method"),
        note_of_goods=extraction.value("note_of_goods"),
        currency=extraction.value("currency"),
        vendor=_party(extraction.vendor),
        ship_to=_party(extraction.ship_to),
        purchaser=extraction.value("purchaser"),
        line_items=items,
        amount_excl_vat=_to_decimal(extraction.value("amount_excl_vat")) or Decimal("0"),
    )


def _build_response(
    resolved: ResolvedProfile,
    purchase_order: PurchaseOrder | None,
    outcome: ValidationOutcome,
) -> ExtractionResponse:
    profile = resolved.profile
    return ExtractionResponse(
        status=outcome.status,
        confidence=outcome.confidence,
        requires_review=outcome.requires_review,
        warnings=[w.message for w in outcome.warnings],
        warning_codes=outcome.warning_codes,
        detected_language=resolved.detected_language,
        profile_key=profile.profile_key if profile else None,
        profile_version=profile.version if profile else None,
        data=purchase_order,
    )

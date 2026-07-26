"""Profile-driven Purchase Order extraction engine (header fields).

Coordinate strategies are tried first (header grid); text strategies act as a robust
fallback for the linearized ``full_text`` (and for documents read without coordinates).
Line-item extraction is added in a later step.
"""

from __future__ import annotations

from app.document_reader import DocumentRepresentation
from app.normalization import NormalizationError, normalize_date, parse_decimal
from app.profiles.models import DocumentProfile

from . import field_extractor as fx
from .line_item_extractor import parse_line_items
from .party_extractor import extract_parties
from .models import ExtractedValue, ExtractionResult, PartyValue

_NONE = "none"

# Fields extracted by "<label> <value>" on one line.
LABEL_FIELDS = [
    "order_date",
    "expected_receipt_date",
    "payment_terms",
    "shipment_method",
    "note_of_goods",
    "purchaser",
    "vat_registration_number",
    "vendor_contact",
]
DATE_FIELDS = {"order_date", "expected_receipt_date"}


def _dedup(codes: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for code in codes:
        if code not in seen:
            seen.add(code)
            ordered.append(code)
    return ordered


class PurchaseOrderExtractionEngine:
    def extract(
        self, document: DocumentRepresentation, profile: DocumentProfile
    ) -> ExtractionResult:
        lines = fx.text_lines(document)
        fields: dict[str, ExtractedValue] = {}

        fields["purchase_order_number"] = self._po_number(document, profile, lines)
        fields["vendor_number"] = self._vendor_number(document, profile, lines)

        for field in LABEL_FIELDS:
            fields[field] = self._label_field(field, profile, lines)

        fields["currency"] = fx.detect_currency(document)
        fields["amount_excl_vat"] = self._amount_excl_vat(profile, lines)

        parties = extract_parties(document, profile)
        vendor = parties.get("vendor")
        ship_to = parties.get("ship_to")

        # The VAT number and buy-from contact are separate header lines; fold them into
        # the vendor party (creating a minimal one if there was no address block).
        vat = fields["vat_registration_number"].value
        contact = fields["vendor_contact"].value if "vendor_contact" in fields else None
        if vendor is not None:
            if vat:
                vendor.vat_registration_no = vat
            if contact:
                vendor.contact = contact
        elif vat or contact:
            vendor = PartyValue(
                contact=contact, vat_registration_no=vat, strategy="header_fields"
            )

        line_items, line_warnings = parse_line_items(document, profile)

        warning_codes: list[str] = []
        for value in fields.values():
            warning_codes.extend(value.warning_codes)
        warning_codes.extend(line_warnings)
        for item in line_items:
            warning_codes.extend(item.warning_codes)

        return ExtractionResult(
            fields=fields,
            vendor=vendor,
            ship_to=ship_to,
            line_items=line_items,
            warning_codes=_dedup(warning_codes),
        )

    # ------------------------------------------------------------------ #
    def _po_number(self, document, profile, lines) -> ExtractedValue:
        vendor_labels = profile.labels.get("vendor_number") or []
        left_of = vendor_labels[0] if vendor_labels else None
        found = fx.header_grid(
            document, profile, "purchase_order_number", left_of=left_of
        )
        if found is None or not found.value:
            # Exact label-line match so the item column "No."/"Nr" is never picked.
            found = fx.value_before_label(
                lines, profile.labels.get("purchase_order_number", []), exact=True
            )
        return found or ExtractedValue(value=None, strategy=_NONE)

    def _vendor_number(self, document, profile, lines) -> ExtractedValue:
        found = fx.header_grid(document, profile, "vendor_number")
        if found is None or not found.value:
            found = fx.value_before_label(
                lines, profile.labels.get("vendor_number", []), exact=False
            )
        return found or ExtractedValue(value=None, strategy=_NONE)

    def _label_field(self, field, profile, lines) -> ExtractedValue:
        found = fx.value_after_label(lines, profile.labels.get(field, []))
        if found is None or not found.value:
            return ExtractedValue(value=None, strategy=_NONE)
        if field in DATE_FIELDS:
            try:
                iso = normalize_date(found.value, profile.locale.date_formats)
            except NormalizationError as exc:
                return ExtractedValue(
                    value=None, strategy=found.strategy, warning_codes=[exc.code]
                )
            return ExtractedValue(value=iso, strategy=found.strategy)
        return found

    def _amount_excl_vat(self, profile, lines) -> ExtractedValue:
        found = fx.amount_after_or_before_label(
            lines, profile.labels.get("amount_excl_vat", [])
        )
        if found is None:
            return ExtractedValue(value=None, strategy=_NONE)
        raw, strategy = found
        try:
            amount = parse_decimal(
                raw,
                profile.locale.decimal_separator,
                profile.locale.thousands_separators,
            )
        except NormalizationError as exc:
            return ExtractedValue(value=None, strategy=strategy, warning_codes=[exc.code])
        return ExtractedValue(value=str(amount), strategy=strategy)

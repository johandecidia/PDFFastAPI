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


def _stop_labels(profile: DocumentProfile) -> list[str]:
    """Every label that can terminate another field's value on a shared row.

    BC prints two label/value pairs per header row and a row of bare footer labels
    ("Momsreg.nr SWIFT"), so a value ends at the next label. Sourced from the profile's
    labels plus each section's ``value_stop_labels``. Longest first, so "Er kontakt"
    wins over a shorter label that prefixes it.
    """
    labels = [label for group in profile.labels.values() for label in group]
    for section in profile.sections.values():
        labels.extend(section.value_stop_labels)
    return sorted(set(labels), key=len, reverse=True)


def _excluded_from(profile: DocumentProfile, field: str, party: str) -> bool:
    """True when the profile scopes ``field`` to a section fenced off from ``party``.

    ``vat_registration_number`` lives in the issuer footer (MCR's own Momsreg.nr), so
    it must never be folded into the vendor.
    """
    rule = profile.fields.get(field)
    if rule is None or rule.section is None:
        return False
    section = profile.sections.get(rule.section)
    return section is not None and party in section.excluded_from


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
        stop_labels = _stop_labels(profile)
        fields: dict[str, ExtractedValue] = {}

        fields["purchase_order_number"] = self._po_number(document, profile, lines)
        fields["vendor_number"] = self._vendor_number(document, profile, lines)

        for field in LABEL_FIELDS:
            fields[field] = self._label_field(field, profile, lines, stop_labels)

        fields["currency"] = fx.detect_currency(document)
        fields["amount_excl_vat"] = self._amount_excl_vat(profile, lines)

        parties = extract_parties(document, profile)
        vendor = parties.get("vendor")
        ship_to = parties.get("ship_to")

        # The VAT number and buy-from contact are separate header lines; fold them into
        # the vendor party (creating a minimal one if there was no address block).
        vat = fields["vat_registration_number"].value
        if _excluded_from(profile, "vat_registration_number", "vendor"):
            vat = None  # issuer footer value — not the vendor's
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

    def _label_field(self, field, profile, lines, stop_labels) -> ExtractedValue:
        own = set(profile.labels.get(field, []))
        stops = [label for label in stop_labels if label not in own]
        found = fx.value_after_label(lines, profile.labels.get(field, []), stops)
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
        rule = profile.fields.get("amount_excl_vat")
        found = fx.amount_after_or_before_label(
            lines,
            profile.labels.get("amount_excl_vat", []),
            prefer_below=bool(rule and rule.value_position == "below"),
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

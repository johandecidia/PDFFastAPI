"""Party (vendor / ship-to) address extraction.

Profile-driven, so the address anchors ("Buy-from Address" / "Ship-to Address",
"Leverantörsadress" / "Leveransadress") live in the profile — not hard-coded in the PDF
reader. Two strategies:

* coordinate two-column split — when both address labels share a row, words are split
  into left/right columns by x and read down to the next anchor;
* text block-between-anchors — the linearized fallback, collecting the lines after an
  address label until the next known anchor.

Address blocks vary in length (optional contact, multi-line street, optional country),
so line counts are never assumed fixed.
"""

from __future__ import annotations

import re

from app.document_reader import DocumentRepresentation
from app.profiles.models import DocumentProfile

from .layout import group_rows
from .models import PartyValue

# Fields whose labels can terminate an address block.
_BOUNDARY_FIELDS = [
    "vendor_address",
    "ship_to_address",
    "order_date",
    "expected_receipt_date",
    "payment_terms",
    "shipment_method",
    "note_of_goods",
    "vendor_contact",
    "purchaser",
    "vat_registration_number",
    "amount_excl_vat",
]

_COUNTRY_RE = re.compile(r"^[^\d]+$")


def extract_parties(
    document: DocumentRepresentation, profile: DocumentProfile
) -> dict[str, PartyValue | None]:
    coordinate = _coordinate_two_column(document, profile)
    if coordinate is not None:
        return coordinate

    lines = [ln.strip() for ln in document.full_text.splitlines()]
    vendor = _text_party(lines, profile, "vendor_address")
    ship_to = _text_party(lines, profile, "ship_to_address")
    return {"vendor": vendor, "ship_to": ship_to}


# --------------------------------------------------------------------------- #
# Party line parsing (shared)
# --------------------------------------------------------------------------- #
def parse_party_lines(lines: list[str]) -> PartyValue:
    """Parse ordered address lines into a party.

    Layout: ``company`` / [optional ``contact``] / [optional street lines] /
    ``postal + city`` / [optional ``country``]. The contact is optional: a second line
    that looks like a street/postal line (contains a digit) is treated as address, not
    a person. Country is only taken when the last line is all non-digits and the line
    before it carries digits (i.e. a real postal line precedes it).
    """
    party = PartyValue()
    lines = [ln for ln in (l.strip() for l in lines) if ln]
    if not lines:
        return party

    party.company = lines[0]
    body = lines[1:]
    if not body:
        return party

    if len(body) >= 2 and _COUNTRY_RE.match(body[-1]) and _has_digit(body[-2]):
        party.country = body[-1]
        body = body[:-1]

    postal_city_line = body[-1] if body else None
    middle = body[:-1]

    address_lines: list[str] = []
    if middle:
        if _has_digit(middle[0]):
            address_lines = middle          # no contact; first middle line is a street
        else:
            party.contact = middle[0]
            address_lines = middle[1:]
    party.address = ", ".join(address_lines) if address_lines else None

    if postal_city_line:
        digits: list[str] = []
        city: list[str] = []
        switched = False
        for part in postal_city_line.split():
            if not switched and part.isdigit():
                digits.append(part)
            else:
                switched = True
                city.append(part)
        party.postal_code = " ".join(digits) or None
        party.city = " ".join(city) or None
    return party


def _has_digit(text: str) -> bool:
    return any(ch.isdigit() for ch in text)


# --------------------------------------------------------------------------- #
# Text strategy
# --------------------------------------------------------------------------- #
def _boundary_labels(profile: DocumentProfile, exclude_field: str) -> list[str]:
    labels: list[str] = []
    for field in _BOUNDARY_FIELDS:
        if field == exclude_field:
            continue
        labels.extend(profile.labels.get(field, []))
    for header_labels in profile.line_table.headers.values():
        labels.extend(header_labels)
    labels.extend(profile.line_table.stop_anchors)
    return labels


def _is_boundary(line: str, labels: list[str]) -> bool:
    low = line.lower()
    return any(low == b.lower() or low.startswith(b.lower() + " ") for b in labels)


def _text_party(
    lines: list[str], profile: DocumentProfile, field: str
) -> PartyValue | None:
    start_labels = profile.labels.get(field, [])
    boundaries = _boundary_labels(profile, exclude_field=field)

    block: list[str] = []
    started = False
    for line in lines:
        if not started:
            if any(
                line.lower() == s.lower() or line.lower().startswith(s.lower())
                for s in start_labels
            ):
                started = True
            continue
        if not line:
            continue
        if _is_boundary(line, boundaries):
            break
        block.append(line)

    if not started or not block:
        return None
    party = parse_party_lines(block)
    return None if party.is_empty() else party


# --------------------------------------------------------------------------- #
# Coordinate two-column strategy
# --------------------------------------------------------------------------- #
def _first_token(label: str) -> str:
    return label.split()[0]


def _coordinate_two_column(
    document: DocumentRepresentation, profile: DocumentProfile
) -> dict[str, PartyValue | None] | None:
    ship_labels = profile.labels.get("ship_to_address", [])
    vendor_labels = profile.labels.get("vendor_address", [])
    if not ship_labels or not vendor_labels:
        return None
    ship_token = _first_token(ship_labels[0])
    vendor_token = _first_token(vendor_labels[0])

    for page in document.pages:
        if not page.words:
            continue
        for row in group_rows(page.words):
            ship_word = next((w for w in row if w.text == ship_token), None)
            vendor_word = next((w for w in row if w.text == vendor_token), None)
            if ship_word is None or vendor_word is None:
                continue
            if vendor_word.x0 <= ship_word.x0:
                continue

            split_x = vendor_word.x0
            label_bottom = max(w.bottom for w in row)
            block_bottom = _block_bottom(page, profile, label_bottom, field="vendor_address")

            body = [
                w
                for w in page.words
                if label_bottom < w.top < block_bottom
            ]
            left = [w for w in body if w.x_center < split_x]
            right = [w for w in body if w.x_center >= split_x]

            ship = parse_party_lines(_rows_to_lines(left))
            vendor = parse_party_lines(_rows_to_lines(right))
            for party in (ship, vendor):
                party.strategy = "coordinate_two_column"
                party.page_number = page.page_number
            return {
                "vendor": None if vendor.is_empty() else vendor,
                "ship_to": None if ship.is_empty() else ship,
            }
    return None


def _rows_to_lines(words) -> list[str]:
    return [" ".join(w.text for w in row) for row in group_rows(words)]


def _block_bottom(page, profile: DocumentProfile, label_bottom: float, field: str) -> float:
    """Bottom (top-y) of the address block: the next boundary anchor below the labels."""
    boundaries = _boundary_labels(profile, exclude_field=field)
    candidate_tops: list[float] = []
    for row in group_rows(page.words):
        top = min(w.top for w in row)
        if top <= label_bottom:
            continue
        text = " ".join(w.text for w in row)
        if _is_boundary(text, boundaries):
            candidate_tops.append(top)
    return min(candidate_tops) if candidate_tops else page.height

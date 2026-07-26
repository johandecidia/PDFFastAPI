"""Line-item table extraction.

Primary strategy is coordinate-based: locate the table header, take each column's
horizontal span from its header word(s), then assign every data word to the column it
most overlaps (falling back to the nearest column centre when a word sits in a gap).
This handles mixed alignment — left-aligned item numbers/descriptions and right-aligned
numbers — in one pass. Numeric columns are joined before parsing so space/NBSP thousands
separators (which pdfplumber splits into separate words) are recombined. Descriptions may
continue on the next visual row. Parsing stops at the profile's stop anchors and repeats
per page (so repeated headers on later pages are handled).

If the coordinate parser finds nothing (e.g. a document read without coordinates), a
legacy regex fallback runs on the linearized text and flags ``legacy_line_parser_used``.
"""

from __future__ import annotations

import re
from collections import defaultdict

from app.document_reader import DocumentPage, DocumentRepresentation, DocumentWord
from app.normalization import NormalizationError, normalize_unit, parse_decimal
from app.profiles.models import DocumentProfile

from .layout import group_rows
from .models import LineItemValue

_NUMERIC_COLUMNS = ("quantity", "unit_price", "amount")

# Legacy fallback: an item line on one text row. Extended from the original parser regex
# to also accept "Styck" and Unicode thousands separators (NBSP, narrow, figure spaces).
_LEGACY_LINE_RE = re.compile(
    r"(ART\w+)\s+(.+?)\s+(\d+(?:[.,]\d+)?)\s*"
    r"(Pieces|Pcs|Each|EA|Stk|st|Styck)\s+"
    r"([\d\u00a0\u202f\u2007 ]+,\d{2})\s+([\d\u00a0\u202f\u2007 ]+,\d{2})",
    re.IGNORECASE,
)

# A column's horizontal span: (canonical_name, x0, x1).
Column = tuple[str, float, float]


def parse_line_items(
    document: DocumentRepresentation, profile: DocumentProfile
) -> tuple[list[LineItemValue], list[str]]:
    """Return (line_items, warning_codes)."""
    items, warnings = _coordinate_parse(document, profile)
    if items:
        return items, warnings

    legacy_items, legacy_warnings = _legacy_parse(document.full_text, profile)
    if legacy_items:
        return legacy_items, ["legacy_line_parser_used", *legacy_warnings]
    return [], warnings


# --------------------------------------------------------------------------- #
# Coordinate strategy
# --------------------------------------------------------------------------- #
def _coordinate_parse(
    document: DocumentRepresentation, profile: DocumentProfile
) -> tuple[list[LineItemValue], list[str]]:
    items: list[LineItemValue] = []
    warnings: list[str] = []
    for page in document.pages:
        header_row = _header_on_page(page, profile)
        if header_row is None:
            continue
        columns = _column_layout(header_row, profile)
        if not columns:
            continue
        header_bottom = max(w.bottom for w in header_row)
        stop_top = _stop_top(page, profile, header_bottom)
        data_words = [w for w in page.words if header_bottom < w.top < stop_top]
        _rows_to_items(group_rows(data_words), columns, profile, items, warnings)
    return items, warnings


def _header_on_page(page: DocumentPage, profile: DocumentProfile) -> list[DocumentWord] | None:
    headers = profile.line_table.headers
    description_labels = set(headers.get("description", []))
    all_labels = {label for labels in headers.values() for label in labels}
    for row in group_rows(page.words):
        texts = [w.text for w in row]
        if description_labels.intersection(texts) and sum(
            1 for t in texts if t in all_labels
        ) >= 2:
            return row
    return None


def _column_layout(header_row: list[DocumentWord], profile: DocumentProfile) -> list[Column]:
    words = sorted(header_row, key=lambda w: w.x0)
    spans: dict[str, tuple[float, float]] = {}
    for canonical, labels in profile.line_table.headers.items():
        for label in labels:
            span = _sequence_span(words, label.split())
            if span is not None:
                spans[canonical] = span
                break
    return sorted(
        ((name, x0, x1) for name, (x0, x1) in spans.items()), key=lambda c: c[1]
    )


def _sequence_span(words: list[DocumentWord], tokens: list[str]) -> tuple[float, float] | None:
    n = len(tokens)
    for i in range(len(words) - n + 1):
        if all(words[i + j].text == tokens[j] for j in range(n)):
            return words[i].x0, words[i + n - 1].x1
    return None


def _assign_column(word: DocumentWord, columns: list[Column]) -> str:
    best: tuple[float, str] | None = None
    for name, x0, x1 in columns:
        overlap = min(word.x1, x1) - max(word.x0, x0)
        if overlap > 0 and (best is None or overlap > best[0]):
            best = (overlap, name)
    if best is not None:
        return best[1]
    center = word.x_center
    return min(columns, key=lambda c: abs((c[1] + c[2]) / 2 - center))[0]


def _stop_top(page: DocumentPage, profile: DocumentProfile, after: float) -> float:
    stops = [s.lower() for s in profile.line_table.stop_anchors]
    for row in group_rows(page.words):
        top = min(w.top for w in row)
        if top <= after:
            continue
        text = " ".join(w.text for w in row).lower()
        if any(stop in text for stop in stops):
            return top
    return page.height


def _rows_to_items(
    rows: list[list[DocumentWord]],
    columns: list[Column],
    profile: DocumentProfile,
    items: list[LineItemValue],
    warnings: list[str],
) -> None:
    unit_mapping = profile.value_mappings.get("unit_of_measure")
    for row in rows:
        cells: dict[str, list[DocumentWord]] = defaultdict(list)
        for word in row:
            cells[_assign_column(word, columns)].append(word)

        text = {
            col: " ".join(w.text for w in sorted(ws, key=lambda w: w.x0))
            for col, ws in cells.items()
        }
        item_no = text.get("item_no") or None
        description = text.get("description") or None
        quantity = text.get("quantity") or None
        amount = text.get("amount") or None

        # A row with only a description continues the previous item's description.
        if not item_no and not quantity and not amount and description:
            if items and items[-1].description:
                items[-1].description = f"{items[-1].description} {description}"
            continue

        if amount is None or (item_no is None and quantity is None):
            continue  # not an item row (blank, sub-total, etc.)

        item = LineItemValue(
            item_no=item_no,
            description=description,
            unit_of_measure=normalize_unit(text.get("unit_of_measure"), unit_mapping),
            strategy="coordinate_table",
        )
        failed = _normalize_numbers(item, text, profile)
        if "amount" in failed:
            warnings.append("line_item_parse_failed")
            continue
        item.warning_codes = [f"line_item_{col}_unparsed" for col in failed]
        items.append(item)


def _normalize_numbers(
    item: LineItemValue, text: dict[str, str], profile: DocumentProfile
) -> list[str]:
    failed: list[str] = []
    locale = profile.locale
    for column in _NUMERIC_COLUMNS:
        raw = text.get(column)
        if not raw:
            continue
        try:
            value = parse_decimal(
                raw, locale.decimal_separator, locale.thousands_separators
            )
        except NormalizationError:
            failed.append(column)
            continue
        setattr(item, column, str(value))
    return failed


# --------------------------------------------------------------------------- #
# Legacy fallback
# --------------------------------------------------------------------------- #
def _legacy_parse(
    text: str, profile: DocumentProfile
) -> tuple[list[LineItemValue], list[str]]:
    items: list[LineItemValue] = []
    warnings: list[str] = []
    unit_mapping = profile.value_mappings.get("unit_of_measure")
    locale = profile.locale
    for match in _LEGACY_LINE_RE.finditer(text):
        try:
            quantity = parse_decimal(
                match.group(3), locale.decimal_separator, locale.thousands_separators
            )
            unit_price = parse_decimal(
                match.group(5), locale.decimal_separator, locale.thousands_separators
            )
            amount = parse_decimal(
                match.group(6), locale.decimal_separator, locale.thousands_separators
            )
        except NormalizationError:
            warnings.append("line_item_parse_failed")
            continue
        items.append(
            LineItemValue(
                item_no=match.group(1),
                description=match.group(2).strip(),
                quantity=str(quantity),
                unit_of_measure=normalize_unit(match.group(4), unit_mapping),
                unit_price=str(unit_price),
                amount=str(amount),
                strategy="legacy_line_parser",
            )
        )
    return items, warnings

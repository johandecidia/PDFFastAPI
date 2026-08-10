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

# Adjacent narrow columns are emitted glued by pdfplumber when the PDF leaves no space
# between them ("AntalEnhet" in the header, "3Styck" in the data).
_GLUED_QTY_UNIT_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*([^\d\s].*)$")

_HEADER_BOUNDARIES = "header_boundaries"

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


def _uses_header_boundaries(profile: DocumentProfile) -> bool:
    return profile.line_table.column_strategy == _HEADER_BOUNDARIES


def _column_layout(header_row: list[DocumentWord], profile: DocumentProfile) -> list[Column]:
    words = sorted(header_row, key=lambda w: w.x0)
    spans: dict[str, tuple[float, float]] = {}
    for canonical, labels in profile.line_table.headers.items():
        for label in labels:
            span = _sequence_span(words, label.split())
            if span is None and _uses_header_boundaries(profile):
                span = _glued_span(words, label)
            if span is not None:
                spans[canonical] = span
                break
    return sorted(
        ((name, x0, x1) for name, (x0, x1) in spans.items()), key=lambda c: c[1]
    )


def _glued_span(words: list[DocumentWord], label: str) -> tuple[float, float] | None:
    """Span of ``label`` inside a header word that glues two labels together.

    "AntalEnhet" carries both the Antal and Enhet columns; the sub-span is interpolated
    from the character offset, which is accurate enough for a monospaced-ish header.
    """
    needle = label.lower()
    for word in words:
        text = word.text
        if text == label or needle not in text.lower():
            continue
        index = text.lower().index(needle)
        per_char = (word.x1 - word.x0) / len(text)
        return word.x0 + index * per_char, word.x0 + (index + len(label)) * per_char
    return None


def _sequence_span(words: list[DocumentWord], tokens: list[str]) -> tuple[float, float] | None:
    n = len(tokens)
    for i in range(len(words) - n + 1):
        if all(words[i + j].text == tokens[j] for j in range(n)):
            return words[i].x0, words[i + n - 1].x1
    return None


def _assign_column(
    word: DocumentWord, columns: list[Column], *, flow_from_left: bool = False
) -> str:
    best: tuple[float, str] | None = None
    for name, x0, x1 in columns:
        overlap = min(word.x1, x1) - max(word.x0, x0)
        if overlap > 0 and (best is None or overlap > best[0]):
            best = (overlap, name)
    if best is not None:
        return best[1]
    if flow_from_left:
        # Header-boundary semantics: a cell owns everything from its header's left edge
        # up to the next column, so wrapped description text stays in the description
        # even when it runs far past the header word.
        started = [c for c in columns if c[1] <= word.x0]
        return max(started, key=lambda c: c[1])[0] if started else columns[0][0]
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
    flow = _uses_header_boundaries(profile)
    for row in rows:
        cells: dict[str, list[DocumentWord]] = defaultdict(list)
        for word in row:
            cells[_assign_column(word, columns, flow_from_left=flow)].append(word)

        text = {
            col: " ".join(w.text for w in sorted(ws, key=lambda w: w.x0))
            for col, ws in cells.items()
        }
        if flow:
            _split_glued_quantity_unit(text)
        item_no = text.get("item_no") or None
        description = text.get("description") or None
        quantity = text.get("quantity") or None
        amount = text.get("amount") or None

        # A row carrying no figures continues the previous item (wrapped description
        # and/or wrapped item number).
        if not quantity and not amount and (description or item_no):
            _continue_previous(items, profile, item_no, description)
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
        item.warning_codes = ["unsupported_number_format" for _ in failed]
        items.append(item)


def _split_glued_quantity_unit(text: dict[str, str]) -> None:
    """Split a "3Styck" cell into quantity and unit when only one of them was filled."""
    quantity = text.get("quantity") or ""
    unit = text.get("unit_of_measure") or ""
    if quantity and unit:
        return
    glued = quantity or unit
    match = _GLUED_QTY_UNIT_RE.match(glued) if glued else None
    if match is None:
        return
    text["quantity"], text["unit_of_measure"] = match.group(1), match.group(2)


def _continue_previous(
    items: list[LineItemValue],
    profile: DocumentProfile,
    item_no: str | None,
    description: str | None,
) -> None:
    """Fold a continuation row into the previous item, per the profile's v2 rules."""
    if not items:
        return
    previous = items[-1]
    continuation = profile.line_table.continuation_rows
    wrapping = profile.line_table.item_no_wrapping

    if item_no:
        # Without an item-number wrapping rule a row with its own item number is not a
        # continuation — leave it alone rather than corrupting the previous item.
        if not (wrapping and wrapping.enabled and previous.item_no):
            return
        suffixes = tuple(wrapping.continues_when_ends_with)
        if not suffixes or not previous.item_no.endswith(suffixes):
            return
        joiner = "" if wrapping.join_without_space else " "
        previous.item_no = f"{previous.item_no}{joiner}{item_no}"

    if not description:
        return
    if continuation is not None and not (
        continuation.enabled and continuation.merge_description
    ):
        return
    join = continuation.description_join if continuation else " "
    previous.description = (
        f"{previous.description}{join}{description}"
        if previous.description
        else description
    )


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

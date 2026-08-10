"""Header-field extraction strategies.

A small, fixed set of approved strategies — no executable DSL:

* ``value_after_label``      – label and value share a line ("Order Date 24-08-16")
* ``value_before_label``     – value sits on the line above its label (BC linearized
                               header, e.g. "L00141\\nVendor No. Page")
* ``header_grid``            – coordinate lookup of a value in the same column as its
                               header label, restricted to the header region above the
                               line table (so a Purchase Order number is never read from
                               the item column "No."/"Nr")

Each returns an :class:`ExtractedValue` or ``None``.
"""

from __future__ import annotations

import re

from app.document_reader import DocumentRepresentation, DocumentWord
from app.profiles.models import DocumentProfile

from .layout import find_table_header, x_overlap
from .models import ExtractedValue

# A number possibly containing thousands separators (space/NBSP/narrow/figure) and a
# decimal separator; used to pull the numeric token out of an amount line.
_NUMBER_RE = re.compile(r"[-−]?\d[\d    .,]*\d|\d")

CURRENCY_TOKENS = ["EUR", "USD", "SEK", "GBP", "NOK", "DKK"]


def text_lines(document: DocumentRepresentation) -> list[str]:
    return [line for line in document.full_text.splitlines()]


# --------------------------------------------------------------------------- #
# Text strategies
# --------------------------------------------------------------------------- #
def _label_at(line_low: str, needle: str) -> int | None:
    """Index of ``needle`` in ``line_low`` as a standalone label, else ``None``.

    The label must start the line or follow whitespace (so "nr" never matches inside
    "Momsreg.nr") and must be followed by whitespace, a separator or end of line.
    """
    start = 0
    while True:
        index = line_low.find(needle, start)
        if index < 0:
            return None
        end = index + len(needle)
        before_ok = index == 0 or line_low[index - 1].isspace()
        after_ok = end == len(line_low) or line_low[end].isspace() or line_low[end] in ":"
        if before_ok and after_ok:
            return index
        start = index + 1


def _cut_at_next_label(rest: str, stop_labels: list[str]) -> str:
    """Truncate ``rest`` at the first standalone stop label.

    BC prints two label/value pairs per header row ("Orderdatum 26-08-03 Godsmärke
    IF117064"), so a value ends where the next column's label begins.
    """
    low = rest.lower()
    cut = len(rest)
    for label in stop_labels:
        index = _label_at(low, label.lower())
        if index is not None and index < cut:
            cut = index
    return rest[:cut]


def value_after_label(
    lines: list[str], labels: list[str], stop_labels: list[str] | None = None
) -> ExtractedValue | None:
    for label in labels:
        needle = label.lower()
        for line in lines:
            stripped = line.strip()
            index = _label_at(stripped.lower(), needle)
            if index is None:
                continue
            rest = stripped[index + len(label):]
            if stop_labels:
                rest = _cut_at_next_label(rest, stop_labels)
            value = rest.strip(" :\t-")
            if value:
                return ExtractedValue(value=value, strategy="value_after_label")
    return None


def value_before_label(
    lines: list[str], labels: list[str], *, exact: bool
) -> ExtractedValue | None:
    """The value is the nearest non-empty line ABOVE a line that is (exact) or starts
    with (prefix) the label. Used for the BC linearized header layout."""
    stripped = [ln.strip() for ln in lines]
    for i, line in enumerate(stripped):
        low = line.lower()
        for label in labels:
            hit = (low == label.lower()) if exact else low.startswith(label.lower())
            if not hit:
                continue
            j = i - 1
            while j >= 0 and not stripped[j]:
                j -= 1
            if j >= 0:
                return ExtractedValue(value=stripped[j], strategy="value_before_label")
    return None


# --------------------------------------------------------------------------- #
# Coordinate strategy: header grid
# --------------------------------------------------------------------------- #
def _header_region_words(
    document: DocumentRepresentation, profile: DocumentProfile
) -> tuple[list[DocumentWord], float | None]:
    header = find_table_header(document, profile)
    if not document.pages:
        return [], None
    page = document.pages[0]
    if header is None:
        return list(page.words), None
    header_page, table_top, _row = header
    if header_page != page.page_number:
        return list(page.words), None
    return [w for w in page.words if w.top < table_top], table_top


def _value_in_column(
    label_word: DocumentWord, candidates: list[DocumentWord]
) -> DocumentWord | None:
    """The vertically nearest word in a different row whose x-range overlaps the label."""
    best: tuple[float, DocumentWord] | None = None
    for word in candidates:
        if word is label_word:
            continue
        if abs(word.top - label_word.top) < 1.0:  # same row
            continue
        if x_overlap(label_word, word) <= 0:
            continue
        distance = abs(word.top - label_word.top)
        if best is None or distance < best[0]:
            best = (distance, word)
    return best[1] if best else None


def header_grid(
    document: DocumentRepresentation,
    profile: DocumentProfile,
    field: str,
    *,
    left_of: str | None = None,
) -> ExtractedValue | None:
    """Read ``field``'s value from the header grid by column alignment.

    ``left_of`` (a label whose first token anchors another column, e.g. the vendor
    label) disambiguates a shared label token — the English header has two "No."
    tokens, so the Purchase Order "No." is the one to the left of "Vendor".
    """
    labels = profile.labels.get(field, [])
    if not labels:
        return None

    words, _table_top = _header_region_words(document, profile)
    if not words:
        return None

    anchor_x: float | None = None
    if left_of:
        anchor_token = left_of.split()[0]
        anchor_words = [w for w in words if w.text == anchor_token]
        if anchor_words:
            anchor_x = min(w.x0 for w in anchor_words)

    first_tokens = {label.split()[0] for label in labels}
    label_candidates = [w for w in words if w.text in first_tokens]
    if anchor_x is not None:
        label_candidates = [w for w in label_candidates if w.x0 < anchor_x]
    if not label_candidates:
        return None

    # Leftmost matching label token is the target column.
    label_word = min(label_candidates, key=lambda w: w.x0)
    value_word = _value_in_column(label_word, words)
    if value_word is None:
        return None
    return ExtractedValue(
        value=value_word.text,
        strategy="header_grid",
        page_number=value_word.page_number,
    )


# --------------------------------------------------------------------------- #
# Currency + amount
# --------------------------------------------------------------------------- #
def detect_currency(document: DocumentRepresentation) -> ExtractedValue:
    counts = {
        token: len(re.findall(rf"\b{token}\b", document.full_text))
        for token in CURRENCY_TOKENS
    }
    present = {t: c for t, c in counts.items() if c > 0}
    if not present:
        return ExtractedValue(
            value=None, strategy="currency_token", warning_codes=["currency_not_found"]
        )
    best = max(present, key=present.get)
    return ExtractedValue(value=best, strategy="currency_token")


def number_tokens(text: str) -> list[str]:
    return [m.group(0) for m in _NUMBER_RE.finditer(text)]


def _neighbour_line(stripped: list[str], index: int, step: int) -> str | None:
    """Nearest non-empty line above (``step`` -1) or below (``step`` +1) ``index``."""
    j = index + step
    while 0 <= j < len(stripped) and not stripped[j]:
        j += step
    return stripped[j] if 0 <= j < len(stripped) else None


def amount_after_or_before_label(
    lines: list[str], labels: list[str], *, prefer_below: bool = False
) -> tuple[str, str] | None:
    """Return (raw_number, strategy) for the amount associated with ``labels``.

    Prefers a number on the same line after the label. ``prefer_below`` (set from the
    profile's ``value_position: "below"``) then looks at the nearest non-empty line
    below, which in the Swedish layout carries "USD 7 520,00" under "Belopp exkl.
    moms". Finally falls back to the line above (the English layout's "EUR 30,00").
    """
    match: tuple[str, str] | None = None
    stripped = [ln.strip() for ln in lines]
    for i, line in enumerate(stripped):
        low = line.lower()
        for label in labels:
            if label.lower() not in low:
                continue
            after = line[low.index(label.lower()) + len(label):]
            tokens = number_tokens(after)
            if tokens:
                match = (tokens[-1], "value_after_label")
                continue
            if prefer_below:
                below = _neighbour_line(stripped, i, 1)
                below_tokens = number_tokens(below) if below else []
                if below_tokens:
                    match = (below_tokens[-1], "value_below_label")
                    continue
            above = _neighbour_line(stripped, i, -1)
            above_tokens = number_tokens(above) if above else []
            if above_tokens:
                match = (above_tokens[-1], "value_before_label")
    return match

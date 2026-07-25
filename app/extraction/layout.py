"""Coordinate/layout helpers shared by the extractors.

Pure functions over :class:`DocumentWord` lists — grouping words into visual rows,
measuring horizontal overlap, and locating the line-item table header (used both to
bound the header region and, later, to parse the line table).
"""

from __future__ import annotations

from app.document_reader import DocumentRepresentation, DocumentWord

ROW_TOLERANCE = 3.0


def group_rows(words: list[DocumentWord], tolerance: float = ROW_TOLERANCE) -> list[list[DocumentWord]]:
    """Group words into visual rows (by ``top``), each row sorted left-to-right."""
    buckets: dict[int, list[DocumentWord]] = {}
    for word in words:
        key = round(word.top / tolerance)
        buckets.setdefault(key, []).append(word)
    return [sorted(bucket, key=lambda w: w.x0) for _, bucket in sorted(buckets.items())]


def x_overlap(a: DocumentWord, b: DocumentWord) -> float:
    """Horizontal overlap of two words' x-ranges (negative if disjoint)."""
    return min(a.x1, b.x1) - max(a.x0, b.x0)


def row_text(row: list[DocumentWord]) -> str:
    return " ".join(w.text for w in row)


def find_table_header(
    document: DocumentRepresentation, profile
) -> tuple[int, float, list[DocumentWord]] | None:
    """Locate the line-item table header row.

    Anchors on the (unambiguous) description column label appearing in a row that also
    contains at least one more table-header label. Returns ``(page_number, top,
    header_row_words)`` for the first match, or ``None``.
    """
    headers = profile.line_table.headers
    description_labels = set(headers.get("description", []))
    all_header_labels = {label for labels in headers.values() for label in labels}

    for page in document.pages:
        for row in group_rows(page.words):
            texts = [w.text for w in row]
            if not description_labels.intersection(texts):
                continue
            if sum(1 for t in texts if t in all_header_labels) >= 2:
                return page.page_number, min(w.top for w in row), row
    return None

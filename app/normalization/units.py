"""Unit-of-measure normalization.

Whitespace and casing are normalized before lookup, but the returned value is the
user-friendly form the API expects. Unknown units are returned trimmed rather than
dropped, so no information is lost.
"""

from __future__ import annotations

# Shared, controlled default mapping. Profiles may override via
# ``value_mappings["unit_of_measure"]``.
DEFAULT_UNIT_MAPPING: dict[str, str] = {
    "Styck": "Styck",
    "Stk": "Styck",
    "st": "Styck",
    "Pieces": "Pieces",
    "Pcs": "Pieces",
    "Each": "Each",
    "EA": "EA",
}


def normalize_unit(value: str | None, mapping: dict[str, str] | None = None) -> str | None:
    if value is None:
        return None

    cleaned = " ".join(value.split())
    if not cleaned:
        return cleaned

    table = mapping if mapping else DEFAULT_UNIT_MAPPING

    if cleaned in table:
        return table[cleaned]

    lowered = cleaned.lower()
    for raw, normalized in table.items():
        if raw.lower() == lowered:
            return normalized

    return cleaned

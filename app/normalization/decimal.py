"""Locale-aware decimal parsing.

Always returns :class:`decimal.Decimal` — never ``float`` — for monetary/quantity
values, and never silently coerces an invalid value to zero. Ambiguous or malformed
input raises :class:`NormalizationError` with code ``unsupported_number_format``.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from collections.abc import Iterable

from .errors import NormalizationError

# A fully normalized number: optional sign, digits, optional single fractional part.
_NUMERIC_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")

# Unicode minus sign -> ASCII hyphen-minus.
_UNICODE_MINUS = "−"


def parse_decimal(
    value: str,
    decimal_separator: str = ".",
    thousands_separators: Iterable[str] | None = None,
) -> Decimal:
    if value is None:
        raise NormalizationError("unsupported_number_format", "missing numeric value")

    text = str(value).strip().replace(_UNICODE_MINUS, "-")
    if not text:
        raise NormalizationError("unsupported_number_format", "empty numeric value")

    for separator in thousands_separators or ():
        if separator:
            text = text.replace(separator, "")

    if decimal_separator and decimal_separator != ".":
        text = text.replace(decimal_separator, ".")

    # Reject anything that is not a plain decimal (guards NaN/Infinity/1e5/1.2.3/etc.).
    if not _NUMERIC_RE.match(text):
        raise NormalizationError(
            "unsupported_number_format", f"cannot parse number {value!r}"
        )

    try:
        return Decimal(text)
    except InvalidOperation as exc:  # pragma: no cover - regex already guards this
        raise NormalizationError(
            "unsupported_number_format", f"cannot parse number {value!r}"
        ) from exc

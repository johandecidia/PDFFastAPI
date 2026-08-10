"""Locale-aware date parsing.

Uses explicit ``datetime.strptime`` against the profile's declared formats — it never
guesses a format. Output is ISO ``YYYY-MM-DD``. Unparseable input raises
:class:`NormalizationError` with code ``unsupported_date_format``.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from .errors import NormalizationError

ISO_DATE = "%Y-%m-%d"


def normalize_date(value: str, date_formats: Iterable[str]) -> str:
    if value is None:
        raise NormalizationError("unsupported_date_format", "missing date value")

    text = str(value).strip()
    formats = list(date_formats)
    for fmt in formats:
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return parsed.strftime(ISO_DATE)

    raise NormalizationError(
        "unsupported_date_format",
        f"cannot parse date {value!r} with formats {formats}",
    )

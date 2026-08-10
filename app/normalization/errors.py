"""Structured normalization errors carrying a stable warning ``code``."""

from __future__ import annotations


class NormalizationError(ValueError):
    """Raised when a value cannot be normalized.

    ``code`` is one of the canonical warning codes (e.g. ``unsupported_number_format``,
    ``unsupported_date_format``) so callers can attach a structured warning instead of
    silently coercing bad input.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code

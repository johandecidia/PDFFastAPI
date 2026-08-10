"""Backward-compatibility shim.

The legacy regex parser moved to :mod:`app.legacy.parser`. This re-export keeps existing
imports (``from app.parser import ...``) working.
"""

from app.legacy.parser import (
    find,
    normalize_date,
    parse_decimal,
    parse_mcr_purchase_order,
)

__all__ = ["find", "normalize_date", "parse_decimal", "parse_mcr_purchase_order"]

"""Legacy regex-based extraction, retained as a safety fallback during migration.

The profile-based engine (``app.extraction``) is the primary path. These modules are
kept unchanged in behavior so English documents remain protected until the new engine
is fully proven.
"""

from .parser import parse_mcr_purchase_order
from .pdf_reader import extract_text_from_pdf

__all__ = ["parse_mcr_purchase_order", "extract_text_from_pdf"]

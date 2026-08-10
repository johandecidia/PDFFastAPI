"""Backward-compatibility shim.

The legacy two-column reader moved to :mod:`app.legacy.pdf_reader`. The general,
language-agnostic reader now lives in :mod:`app.document_reader`.
"""

from app.legacy.pdf_reader import extract_text_from_pdf

__all__ = ["extract_text_from_pdf"]

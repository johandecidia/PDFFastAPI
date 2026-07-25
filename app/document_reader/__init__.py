"""Language-agnostic document reading into a rich representation."""

from .models import DocumentPage, DocumentRepresentation, DocumentWord
from .pdf_reader import extract_full_text, read_document

__all__ = [
    "DocumentWord",
    "DocumentPage",
    "DocumentRepresentation",
    "read_document",
    "extract_full_text",
]

"""Minimal, dependency-free PDF generator for tests.

There is no PDF-writing library available in the environment, so this builds tiny
valid PDFs by hand. Text is placed at explicit coordinates so tests can exercise the
coordinate-aware reader/extractors against *real* ``pdfplumber`` output rather than
hand-mocked word lists.

Placement coordinates are in PDF user space (origin bottom-left, y grows upward).
``pdfplumber`` reports ``top`` measured from the top of the page, so a token placed
at ``y`` appears at roughly ``page_height - y`` from the top.
"""

from __future__ import annotations

import io
from pathlib import Path

# (text, x, y) — x from left, y from bottom, in points.
Placement = tuple[str, float, float]

PAGE_WIDTH = 612
PAGE_HEIGHT = 792


def make_pdf_bytes(pages: list[list[Placement]]) -> bytes:
    """Build a multi-page PDF from per-page token placements."""
    catalog_num, pages_num, font_num = 1, 2, 3
    next_num = 4
    kids: list[int] = []
    page_defs: list[tuple[int, int, bytes]] = []

    for placements in pages:
        page_num = next_num
        content_num = next_num + 1
        next_num += 2
        kids.append(page_num)
        parts = ["BT", "/F1 10 Tf"]
        for text, x, y in placements:
            esc = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
            parts.append(f"1 0 0 1 {x} {y} Tm ({esc}) Tj")
        parts.append("ET")
        stream = "\n".join(parts).encode("latin-1")
        page_defs.append((page_num, content_num, stream))

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}

    def write_obj(num: int, body: bytes) -> None:
        offsets[num] = out.tell()
        out.write(f"{num} 0 obj\n".encode())
        out.write(body)
        out.write(b"\nendobj\n")

    write_obj(catalog_num, f"<< /Type /Catalog /Pages {pages_num} 0 R >>".encode())
    kids_str = " ".join(f"{k} 0 R" for k in kids)
    write_obj(pages_num, f"<< /Type /Pages /Kids [{kids_str}] /Count {len(kids)} >>".encode())
    # WinAnsiEncoding so Latin-1 bytes (å ä ö ü etc.) map to the right glyphs.
    write_obj(
        font_num,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>",
    )
    for page_num, content_num, stream in page_defs:
        page_body = (
            f"<< /Type /Page /Parent {pages_num} 0 R "
            f"/MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 {font_num} 0 R >> >> "
            f"/Contents {content_num} 0 R >>"
        ).encode()
        write_obj(page_num, page_body)
        write_obj(
            content_num,
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
        )

    xref_pos = out.tell()
    total = next_num
    out.write(f"xref\n0 {total}\n".encode())
    out.write(b"0000000000 65535 f \n")
    for num in range(1, total):
        out.write(f"{offsets[num]:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {total} /Root {catalog_num} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF".encode()
    )
    return out.getvalue()


def write_pdf(path: Path, pages: list[list[Placement]]) -> str:
    """Write a PDF to ``path`` and return its string path."""
    path.write_bytes(make_pdf_bytes(pages))
    return str(path)

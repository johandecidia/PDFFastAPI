import re

import pdfplumber


def extract_text_from_pdf(file_path: str) -> str:
    pages = []
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            pages.append(_extract_page_text(page))
    return "\n".join(pages)


def _extract_page_text(page) -> str:
    """
    For pages with a two-column Ship-to / Buy-from address block, extract
    each column separately so the parser sees clean single-column blocks.
    Falls back to plain extract_text() for single-column pages.
    """
    info = _two_col_address_info(page)
    if info is None:
        return page.extract_text() or ""

    buy_x, block_top, block_bottom = info
    W, H = page.width, page.height

    above = page.within_bbox((0,     0,            W,     block_top   )).extract_text() or ""
    left  = page.within_bbox((0,     block_top,    buy_x, block_bottom)).extract_text() or ""
    right = page.within_bbox((buy_x, block_top,    W,     block_bottom)).extract_text() or ""
    below = page.within_bbox((0,     block_bottom, W,     H           )).extract_text() or ""

    return "\n".join(p for p in [above, left, right, below] if p.strip())


def _two_col_address_info(page) -> tuple | None:
    """
    Detect a 'Ship-to Address ... Buy-from Address' two-column header.
    Returns (buy_from_x, block_top_y, block_bottom_y) or None.
    """
    words = page.extract_words()
    if not words:
        return None

    # Group words by approximate y-row (5 pt tolerance)
    rows: dict[int, list] = {}
    for w in words:
        key = round(w["top"] / 5) * 5
        rows.setdefault(key, []).append(w)

    header_top = header_bottom = buy_x = None

    for _y, row in sorted(rows.items()):
        row_text = " ".join(w["text"] for w in row)
        if re.search(r"Ship.{0,1}to", row_text, re.IGNORECASE) and \
                re.search(r"Buy.{0,1}from", row_text, re.IGNORECASE):
            header_top    = min(w["top"]    for w in row)
            header_bottom = max(w["bottom"] for w in row)

            ship_x = min(
                (w["x0"] for w in row if re.search(r"^Ship", w["text"], re.IGNORECASE)),
                default=0,
            )
            # x0 of the Buy-from word, which must be clearly to the right of Ship-to
            for w in sorted(row, key=lambda w: w["x0"]):
                if re.search(r"^Buy", w["text"], re.IGNORECASE) and w["x0"] > ship_x + 30:
                    buy_x = w["x0"]
                    break
            break

    if header_top is None or buy_x is None:
        return None

    # Block ends at the first "Order Date" row below the header
    block_bottom = header_top + 200  # fallback
    for w in sorted(words, key=lambda w: w["top"]):
        if w["top"] <= header_bottom:
            continue
        if re.match(r"^Order$", w["text"], re.IGNORECASE):
            same_row = [lw for lw in words if abs(lw["top"] - w["top"]) < 5]
            if any(re.match(r"^Date$", lw["text"], re.IGNORECASE) for lw in same_row):
                block_bottom = w["top"]
                break

    return buy_x, header_top, block_bottom

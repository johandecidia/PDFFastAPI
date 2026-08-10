"""Header-field extraction: coordinate header-grid + text fallback."""

from app.document_reader import read_document
from app.extraction import PurchaseOrderExtractionEngine
from app.profiles import FileProfileRepository
from tests.doc_factory import doc_from_text, load_source_text
from tests.pdf_factory import write_pdf

EN_KEY = "mcr_bc_purchase_order_en_v1"
SV_KEY = "mcr_bc_purchase_order_sv_v1"


def _engine():
    return PurchaseOrderExtractionEngine()


def _profile(key):
    return FileProfileRepository().get_by_key(key)


# --------------------------------------------------------------------------- #
# Coordinate header grid — the PO number must come from the header band, never
# from the item column "No."/"Nr" that also appears in the line table.
# --------------------------------------------------------------------------- #
EN_GRID_PAGE = [
    # header label row + value row (top of page)
    ("No.", 380, 700), ("Vendor", 430, 700), ("No.", 472, 700), ("Page", 545, 700),
    ("100000", 380, 685), ("L00141", 430, 685), ("1", 545, 685),
    # line-item table further down: header row then an item row (its own "No." column)
    ("No.", 70, 500), ("Description", 110, 500), ("Quantity", 250, 500),
    ("Unit", 320, 500), ("of", 345, 500), ("Measure", 362, 500),
    ("Unit", 430, 500), ("Price", 458, 500), ("Amount", 530, 500),
    ("ART10247", 70, 485), ("Widget", 130, 485), ("5", 250, 485),
    ("Pieces", 320, 485), ("5,00", 430, 485), ("5,00", 530, 485),
]

SV_GRID_PAGE = [
    ("Nr", 380, 700), ("Leverantörsnr", 430, 700), ("Sida", 545, 700),
    ("100004", 380, 685), ("L00186", 430, 685), ("1", 545, 685),
    ("Nr", 70, 500), ("Beskrivning", 110, 500), ("Antal", 250, 500),
    ("Enhet", 320, 500), ("A-pris", 400, 500), ("Belopp", 500, 500),
    ("ART25304", 70, 485), ("Boom", 130, 485), ("20", 250, 485),
    ("Styck", 320, 485), ("2091,68", 400, 485), ("41833,60", 500, 485),
]


def test_english_po_number_from_header_grid_not_item_column(tmp_path):
    doc = read_document(write_pdf(tmp_path / "en_grid.pdf", [EN_GRID_PAGE]))
    result = _engine().extract(doc, _profile(EN_KEY))

    po = result.get("purchase_order_number")
    assert po.value == "100000"
    assert po.strategy == "header_grid"
    assert result.value("vendor_number") == "L00141"


def test_swedish_po_number_from_header_grid_not_item_column(tmp_path):
    doc = read_document(write_pdf(tmp_path / "sv_grid.pdf", [SV_GRID_PAGE]))
    result = _engine().extract(doc, _profile(SV_KEY))

    po = result.get("purchase_order_number")
    assert po.value == "100004"
    assert po.strategy == "header_grid"
    assert result.value("vendor_number") == "L00186"


# --------------------------------------------------------------------------- #
# Text fallback on the linearized full_text (documents without coordinates).
# --------------------------------------------------------------------------- #
class TestEnglishTextFallback:
    def setup_method(self):
        self.result = _engine().extract(
            doc_from_text(load_source_text("en")), _profile(EN_KEY)
        )

    def test_core_header_fields(self):
        r = self.result
        assert r.value("purchase_order_number") == "100000"
        assert r.value("vendor_number") == "L00141"
        assert r.value("order_date") == "2024-08-16"
        assert r.value("expected_receipt_date") == "2024-08-20"  # from Shipment Date
        assert r.value("payment_terms") == "30 dagar netto"
        assert r.value("note_of_goods") == "MCR03"
        assert r.value("purchaser") == "Per Järhult"
        assert r.value("vat_registration_number") == "DE814860766"
        assert r.value("currency") == "EUR"
        assert r.value("amount_excl_vat") == "30.00"

    def test_po_number_uses_text_fallback(self):
        # doc_from_text carries no coordinates, so header_grid yields to the text path.
        assert self.result.get("purchase_order_number").strategy == "value_before_label"


class TestSwedishTextFallback:
    def setup_method(self):
        self.result = _engine().extract(
            doc_from_text(load_source_text("sv")), _profile(SV_KEY)
        )

    def test_core_header_fields(self):
        r = self.result
        assert r.value("purchase_order_number") == "100004"
        assert r.value("vendor_number") == "L00186"
        assert r.value("order_date") == "2026-06-23"
        assert r.value("expected_receipt_date") == "2026-06-30"  # from Leveransdatum
        assert r.value("payment_terms") == "30 dagar netto"
        assert r.value("shipment_method") == "Fritt vårt lager"
        assert r.value("note_of_goods") == "MCR03"
        assert r.value("purchaser") == "Per Järhult"
        assert r.value("vat_registration_number") == "SE556677889901"
        assert r.value("currency") == "SEK"
        assert r.value("amount_excl_vat") == "41833.60"


def test_missing_currency_warns():
    result = _engine().extract(
        doc_from_text("Inköpsorder\nNr\n100004\nLeverantörsnr\nL1\n"), _profile(SV_KEY)
    )
    assert result.value("currency") is None
    assert "currency_not_found" in result.get("currency").warning_codes


def test_unparseable_date_warns():
    text = "Orderdatum 2026/06/23\nInköpsorder\n"
    result = _engine().extract(doc_from_text(text), _profile(SV_KEY))
    order_date = result.get("order_date")
    assert order_date.value is None
    assert "unsupported_date_format" in order_date.warning_codes


# --------------------------------------------------------------------------- #
# Real MCR Swedish BC layout: two label/value pairs per header row, a bare row of
# footer labels, and the total printed on the line BELOW its label.
# --------------------------------------------------------------------------- #
SV_REAL_HEADER_TEXT = """Inköpsorder
Nr Leverantörsnr Sida
100006 1203 1
Orderdatum 26-08-03 Godsmärke IF117064
Leveransdatum Er kontakt
Betalningsvillkor 1 dag netto
Leveransvillkor
Inköpare
Belopp exkl. moms
USD 7 520,00
Momsreg.nr SWIFT
SE556236159101 SWEDSESS
"""


class TestSwedishSharedRowLabels:
    def _result(self):
        return _engine().extract(doc_from_text(SV_REAL_HEADER_TEXT), _profile(SV_KEY))

    def test_value_stops_at_the_next_label_on_the_row(self):
        result = self._result()
        # "Orderdatum 26-08-03 Godsmärke IF117064" carries two pairs on one row.
        assert result.value("order_date") == "2026-08-03"
        assert result.value("note_of_goods") == "IF117064"
        assert result.get("order_date").warning_codes == []

    def test_label_with_no_value_stays_empty(self):
        result = self._result()
        # "Leveransdatum Er kontakt" is two labels and no values.
        assert result.value("expected_receipt_date") is None
        assert result.get("expected_receipt_date").warning_codes == []
        assert result.value("shipment_method") is None
        assert result.value("purchaser") is None

    def test_issuer_footer_label_is_not_a_vendor_vat(self):
        result = self._result()
        # "Momsreg.nr SWIFT" is a row of MCR's own footer labels, not a VAT number.
        assert result.value("vat_registration_number") is None
        assert result.vendor is None or result.vendor.vat_registration_no is None

    def test_total_is_read_from_the_line_below_the_label(self):
        result = self._result()
        assert result.value("amount_excl_vat") == "7520.00"
        assert result.value("currency") == "USD"

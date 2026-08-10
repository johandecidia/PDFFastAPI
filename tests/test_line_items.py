from app.document_reader import read_document
from app.extraction import PurchaseOrderExtractionEngine, parse_line_items
from app.extraction.line_item_extractor import _legacy_parse
from app.profiles import FileProfileRepository
from tests.doc_factory import doc_from_text, load_source_text
from tests.pdf_factory import write_pdf

EN_KEY = "mcr_bc_purchase_order_en_v1"
SV_KEY = "mcr_bc_purchase_order_sv_v1"


def _profile(key):
    return FileProfileRepository().get_by_key(key)


def _engine():
    return PurchaseOrderExtractionEngine()


EN_HEADER = [
    ("No.", 60, 600), ("Description", 140, 600), ("Quantity", 320, 600),
    ("Unit", 375, 600), ("of", 403, 600), ("Measure", 417, 600),
    ("Unit", 480, 600), ("Price", 508, 600), ("Amount", 565, 600),
]
SV_HEADER = [
    ("Nr", 70, 600), ("Beskrivning", 150, 600), ("Antal", 340, 600),
    ("Enhet", 400, 600), ("A-pris", 460, 600), ("Belopp", 540, 600),
]


def _read(tmp_path, name, pages):
    return read_document(write_pdf(tmp_path / name, pages))


class TestEnglishCoordinateTable:
    def test_two_rows(self, tmp_path):
        page = EN_HEADER + [
            ("ART10247", 60, 585), ("Widget", 140, 585), ("1", 322, 585),
            ("Pieces", 378, 585), ("5,00", 482, 585), ("5,00", 567, 585),
            ("ART10248", 60, 570), ("Bolt", 140, 570), ("M12", 168, 570),
            ("10", 322, 570), ("Pieces", 378, 570), ("2,50", 482, 570),
            ("25,00", 560, 570),
        ]
        doc = _read(tmp_path, "en.pdf", [page])
        items, warnings = parse_line_items(doc, _profile(EN_KEY))

        assert "legacy_line_parser_used" not in warnings
        assert [i.item_no for i in items] == ["ART10247", "ART10248"]
        assert items[0].description == "Widget"
        assert items[0].unit_of_measure == "Pieces"
        assert items[0].unit_price == "5.00"
        assert items[1].description == "Bolt M12"
        assert items[1].amount == "25.00"


class TestSwedishCoordinateTable:
    def test_golden_row(self, tmp_path):
        page = SV_HEADER + [
            ("ART25304", 70, 585), ("Boom", 150, 585), ("5", 190, 585),
            ("-", 202, 585), ("Klass", 214, 585), ("5", 246, 585),
            ("20", 342, 585), ("Styck", 400, 585),
            ("2", 460, 585), ("091,68", 472, 585),   # right-aligned "2 091,68"
            ("41", 542, 585), ("833,60", 557, 585),   # right-aligned "41 833,60"
            ("Belopp", 70, 560), ("exkl.", 112, 560), ("moms", 140, 560),
            ("41", 542, 560), ("833,60", 557, 560),
        ]
        doc = _read(tmp_path, "sv.pdf", [page])
        items, _ = parse_line_items(doc, _profile(SV_KEY))

        assert len(items) == 1
        item = items[0]
        assert item.item_no == "ART25304"
        assert item.description == "Boom 5 - Klass 5"
        assert item.quantity == "20"
        assert item.unit_of_measure == "Styck"
        assert item.unit_price == "2091.68"      # space thousands recombined
        assert item.amount == "41833.60"

    def test_multi_line_description(self, tmp_path):
        page = SV_HEADER + [
            ("ART1", 70, 585), ("First", 150, 585), ("part", 178, 585),
            ("20", 342, 585), ("Styck", 400, 585), ("10,00", 460, 585),
            ("200,00", 540, 585),
            ("continued", 150, 570), ("here", 210, 570),  # description continuation row
        ]
        doc = _read(tmp_path, "ml.pdf", [page])
        items, _ = parse_line_items(doc, _profile(SV_KEY))
        assert len(items) == 1
        assert items[0].description == "First part continued here"

    def test_stop_anchor_halts_parsing(self, tmp_path):
        page = SV_HEADER + [
            ("ART1", 70, 585), ("Widget", 150, 585), ("1", 342, 585),
            ("Styck", 400, 585), ("5,00", 460, 585), ("5,00", 540, 585),
            ("Belopp", 70, 560), ("exkl.", 112, 560), ("moms", 140, 560),
            ("5,00", 540, 560),
            # a row that looks like an item but sits BELOW the stop anchor
            ("ART2", 70, 540), ("Ghost", 150, 540), ("9", 342, 540),
            ("Styck", 400, 540), ("9,00", 460, 540), ("9,00", 540, 540),
        ]
        doc = _read(tmp_path, "stop.pdf", [page])
        items, _ = parse_line_items(doc, _profile(SV_KEY))
        assert [i.item_no for i in items] == ["ART1"]

    def test_repeated_header_on_second_page(self, tmp_path):
        page1 = SV_HEADER + [
            ("ART1", 70, 585), ("A", 150, 585), ("1", 342, 585),
            ("Styck", 400, 585), ("5,00", 460, 585), ("5,00", 540, 585),
        ]
        page2 = SV_HEADER + [
            ("ART2", 70, 585), ("B", 150, 585), ("2", 342, 585),
            ("Styck", 400, 585), ("6,00", 460, 585), ("12,00", 540, 585),
        ]
        doc = _read(tmp_path, "multi.pdf", [page1, page2])
        items, _ = parse_line_items(doc, _profile(SV_KEY))
        assert [i.item_no for i in items] == ["ART1", "ART2"]

    def test_invalid_row_warns_instead_of_crashing(self, tmp_path):
        page = SV_HEADER + [
            ("ART1", 70, 585), ("Widget", 150, 585), ("1", 342, 585),
            ("Styck", 400, 585), ("5,00", 460, 585), ("bogus", 540, 585),
        ]
        doc = _read(tmp_path, "bad.pdf", [page])
        items, warnings = parse_line_items(doc, _profile(SV_KEY))
        assert items == []
        assert "line_item_parse_failed" in warnings


class TestLegacyFallback:
    def test_fallback_used_on_linearized_text(self):
        # A coordinate-less document (linearized text only) uses the legacy line parser.
        result = _engine().extract(doc_from_text(load_source_text("sv")), _profile(SV_KEY))
        assert "legacy_line_parser_used" in result.warning_codes
        assert result.line_items[0].item_no == "ART25304"
        assert result.line_items[0].amount == "41833.60"

    def test_legacy_handles_styck_and_nbsp(self):
        # NBSP thousands separators + Styck must parse.
        line = "ART25304 Boom 5 - Klass 5 20 Styck 2 091,68 41 833,60\n"
        items, warnings = _legacy_parse(line, _profile(SV_KEY))
        assert warnings == []
        assert items[0].unit_price == "2091.68"
        assert items[0].amount == "41833.60"
        assert items[0].unit_of_measure == "Styck"

    def test_legacy_invalid_amount_warns(self):
        # A malformed amount is skipped with a warning, not a crash.
        items, warnings = _legacy_parse(
            "ART1 Widget 1 Styck 5,00 5,00\nART2 Broken 1 Styck 5,00 x,yz\n",
            _profile(SV_KEY),
        )
        assert [i.item_no for i in items] == ["ART1"]


# --------------------------------------------------------------------------- #
# Real MCR Swedish BC table: pdfplumber glues adjacent narrow columns
# ("AntalEnhet" in the header, "3Styck" in the data), descriptions wrap onto the
# next row, and a long item number wraps ("CON22G1-" + "WW").
# --------------------------------------------------------------------------- #
SV_REAL_TABLE = [
    ("Nr", 60, 490), ("Beskrivning", 120, 490), ("AntalEnhet", 340, 490),
    ("A-pris", 440, 490), ("Belopp", 530, 490),
    # line 1 + its wrapped description row
    ("CON22G1", 60, 475), ("NY", 120, 475), ("20fots", 140, 475),
    ("DRY", 178, 475), ("VAN", 205, 475), ("container,", 232, 475),
    ("ventilerad", 285, 475), ("3Styck", 355, 475),
    ("1", 437, 475), ("880,00", 447, 475),
    ("5", 530, 475), ("640,00", 540, 475),
    ("(gatt", 120, 460), ("en", 150, 460), ("lastad", 168, 460), ("resa)", 205, 460),
    # line 2 + its wrapped item-number/description row
    ("CON22G1-", 60, 445), ("BEGAGNAD", 120, 445), ("20fots", 180, 445),
    ("container,", 215, 445), ("ventilerad,", 270, 445), ("1Styck", 355, 445),
    ("1", 437, 445), ("880,00", 447, 445),
    ("1", 530, 445), ("880,00", 540, 445),
    ("WW", 60, 430), ("WIND", 120, 430), ("&", 155, 430), ("WATERTIGHT", 172, 430),
    # totals row — a stop anchor, never an item
    ("Belopp", 480, 415), ("exkl.", 515, 415), ("moms", 545, 415),
    ("USD", 500, 400), ("7", 528, 400), ("520,00", 538, 400),
]


class TestSwedishRealLayout:
    def _items(self, tmp_path):
        doc = _read(tmp_path, "sv_real.pdf", [SV_REAL_TABLE])
        return parse_line_items(doc, _profile(SV_KEY))

    def test_glued_quantity_and_unit_column(self, tmp_path):
        items, warnings = self._items(tmp_path)
        assert warnings == []
        assert [i.quantity for i in items] == ["3", "1"]
        assert [i.unit_of_measure for i in items] == ["Styck", "Styck"]

    def test_wrapped_item_number_is_joined_without_space(self, tmp_path):
        items, _ = self._items(tmp_path)
        assert [i.item_no for i in items] == ["CON22G1", "CON22G1-WW"]

    def test_continuation_rows_extend_the_description(self, tmp_path):
        items, _ = self._items(tmp_path)
        assert items[0].description == (
            "NY 20fots DRY VAN container, ventilerad (gatt en lastad resa)"
        )
        assert items[1].description == (
            "BEGAGNAD 20fots container, ventilerad, WIND & WATERTIGHT"
        )

    def test_amounts_and_totals_row_excluded(self, tmp_path):
        items, _ = self._items(tmp_path)
        assert len(items) == 2
        assert [i.unit_price for i in items] == ["1880.00", "1880.00"]
        assert [i.amount for i in items] == ["5640.00", "1880.00"]

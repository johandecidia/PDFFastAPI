from app.document_reader import read_document
from app.extraction import PurchaseOrderExtractionEngine, extract_parties
from app.extraction.party_extractor import parse_party_lines
from app.profiles import FileProfileRepository
from tests.doc_factory import doc_from_text, load_source_text
from tests.pdf_factory import write_pdf

EN_KEY = "mcr_bc_purchase_order_en_v1"
SV_KEY = "mcr_bc_purchase_order_sv_v1"


def _profile(key):
    return FileProfileRepository().get_by_key(key)


class TestTextParties:
    def test_english_buy_from_and_ship_to(self):
        result = PurchaseOrderExtractionEngine().extract(
            doc_from_text(load_source_text("en")), _profile(EN_KEY)
        )
        assert result.vendor.company == "MCR GmbH"
        assert result.vendor.contact == "Karin Schaefer"
        assert result.vendor.city == "Bessenbach"
        assert result.vendor.country == "Germany"
        assert result.vendor.vat_registration_no == "DE814860766"
        assert result.ship_to.company == "MCR Mobile Container Repair AB"
        assert result.ship_to.city == "Malmö"

    def test_swedish_leverantors_and_leverans_address(self):
        result = PurchaseOrderExtractionEngine().extract(
            doc_from_text(load_source_text("sv")), _profile(SV_KEY)
        )
        assert result.vendor.company == "Containertjänst i Tyresö AB"
        assert result.vendor.contact == "Anna Svensson"
        assert result.vendor.city == "Tyresö"
        # "Momsreg.nr" on a Swedish MCR PO is MCR's own (issuer footer). The v2 profile
        # scopes it to the issuer section and fences it off from the vendor.
        assert result.vendor.vat_registration_no is None
        assert result.ship_to.company == "MCR Mobile Container Repair AB"
        assert result.ship_to.city == "Malmö"


TWO_COLUMN_PAGE = [
    ("Ship-to", 70, 700), ("Address", 118, 700),
    ("Buy-from", 330, 700), ("Address", 385, 700),
    ("Acme", 70, 685), ("AB", 100, 685),
    ("John", 70, 672), ("Doe", 95, 672),
    ("Storgatan", 70, 659), ("5", 118, 659),
    ("111", 70, 646), ("22", 90, 646), ("Town", 110, 646),
    ("Sweden", 70, 633),
    ("Beta", 330, 685), ("GmbH", 362, 685),
    ("Jane", 330, 672), ("Roe", 358, 672),
    ("Industrieweg", 330, 659), ("5", 405, 659),
    ("638", 330, 646), ("56", 352, 646), ("Bergstadt", 372, 646),
    ("Germany", 330, 633),
    ("Order", 70, 610), ("Date", 100, 610), ("24-08-16", 130, 610),
]


class TestCoordinateTwoColumn:
    def test_side_by_side_columns_split(self, tmp_path):
        doc = read_document(write_pdf(tmp_path / "two_col.pdf", [TWO_COLUMN_PAGE]))
        parties = extract_parties(doc, _profile(EN_KEY))

        ship = parties["ship_to"]
        vendor = parties["vendor"]
        assert ship.strategy == "coordinate_two_column"
        assert ship.company == "Acme AB"
        assert ship.contact == "John Doe"
        assert ship.city == "Town"
        assert ship.country == "Sweden"

        assert vendor.company == "Beta GmbH"
        assert vendor.contact == "Jane Roe"
        assert vendor.city == "Bergstadt"
        assert vendor.country == "Germany"


class TestParsePartyLines:
    def test_full_block(self):
        party = parse_party_lines(
            ["ACME AB", "Jane Doe", "Main Road 5", "111 22 Town", "Sweden"]
        )
        assert party.company == "ACME AB"
        assert party.contact == "Jane Doe"
        assert party.address == "Main Road 5"
        assert party.postal_code == "111 22"
        assert party.city == "Town"
        assert party.country == "Sweden"

    def test_missing_contact(self):
        # Second line is a street (has a digit) -> treated as address, contact stays None.
        party = parse_party_lines(["ACME AB", "Storgatan 5", "111 22 Town", "Sweden"])
        assert party.contact is None
        assert party.address == "Storgatan 5"
        assert party.city == "Town"
        assert party.country == "Sweden"

    def test_multi_line_address(self):
        party = parse_party_lines(
            ["ACME AB", "Jane Doe", "Building C", "Main Road 5", "111 22 Town", "Sweden"]
        )
        assert party.contact == "Jane Doe"
        assert party.address == "Building C, Main Road 5"
        assert party.city == "Town"

    def test_city_only_last_line(self):
        party = parse_party_lines(["ACME Ltd", "Nantong"])
        assert party.company == "ACME Ltd"
        assert party.postal_code is None
        assert party.city == "Nantong"
        assert party.country is None

    def test_empty(self):
        assert parse_party_lines([]).is_empty()

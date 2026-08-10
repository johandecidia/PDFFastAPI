"""Golden regression tests for the MCR Business Central Purchase Order layout.

These lock the business-critical extraction output structurally (Decimal compares for
numeric fields, not order-dependent JSON strings). See
``tests/fixtures/purchase_orders/business_central/mcr/README.md`` for how the fixtures
are laid out and how to activate real-PDF validation by dropping in a real PDF.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from app import service
from app.extraction import PurchaseOrderExtractionEngine
from app.parser import parse_mcr_purchase_order
from app.profiles import FileProfileRepository
from tests.doc_factory import doc_from_text

FIXTURE_ROOT = (
    Path(__file__).parent
    / "fixtures"
    / "purchase_orders"
    / "business_central"
    / "mcr"
)


def _lang_dir(lang: str) -> Path:
    return FIXTURE_ROOT / lang


def _load_expected(lang: str) -> dict:
    return json.loads((_lang_dir(lang) / "expected.json").read_text(encoding="utf-8"))


def _load_source_text(lang: str) -> str:
    return (_lang_dir(lang) / "source_text.txt").read_text(encoding="utf-8")


def _pdf_path(lang: str) -> Path:
    return _lang_dir(lang) / "purchase_order.pdf"


def assert_matches_expected(result, expected: dict) -> None:
    """Structurally assert an ExtractionResponse against a golden expected.json."""
    data = result.data
    assert data is not None

    assert result.status == expected["status"]
    assert result.requires_review == expected["requires_review"]
    assert data.purchase_order_number == expected["purchase_order_number"]
    assert data.vendor_number == expected["vendor_number"]
    assert data.order_date == expected["order_date"]
    assert data.currency == expected["currency"]
    assert data.amount_excl_vat == Decimal(expected["amount_excl_vat"])

    expected_vendor = expected.get("vendor")
    if expected_vendor is not None:
        assert data.vendor is not None
        for key, value in expected_vendor.items():
            assert getattr(data.vendor, key) == value, f"vendor.{key}"

    expected_ship_to = expected.get("ship_to")
    if expected_ship_to is not None:
        assert data.ship_to is not None
        for key, value in expected_ship_to.items():
            assert getattr(data.ship_to, key) == value, f"ship_to.{key}"

    expected_lines = expected["line_items"]
    assert len(data.line_items) == len(expected_lines)
    for got, exp in zip(data.line_items, expected_lines):
        assert got.item_no == exp["item_no"]
        assert got.description == exp["description"]
        assert got.unit_of_measure == exp["unit_of_measure"]
        assert got.quantity == Decimal(exp["quantity"])
        assert got.unit_price == Decimal(exp["unit_price"])
        assert got.amount == Decimal(exp["amount"])


class TestEnglishGolden:
    def test_english_extraction_matches_golden(self):
        result = parse_mcr_purchase_order(_load_source_text("en"))
        assert_matches_expected(result, _load_expected("en"))


def _run_pipeline(lang):
    """Run the full profile-based pipeline against a source-text fixture."""
    repo = FileProfileRepository()
    engine = PurchaseOrderExtractionEngine()
    document = doc_from_text(_load_source_text(lang))
    return service.extract_purchase_order(document, repo, engine)


class TestServicePipelineGolden:
    """End-to-end golden through resolver -> engine -> validation -> response."""

    def test_english_matches_golden(self):
        assert_matches_expected(_run_pipeline("en"), _load_expected("en"))

    def test_swedish_matches_golden(self):
        assert_matches_expected(_run_pipeline("sv"), _load_expected("sv"))


class TestSwedishGolden:
    def test_swedish_golden_fixture_is_wellformed(self):
        """Guard the staged Swedish golden values so they cannot silently rot."""
        expected = _load_expected("sv")
        assert expected["purchase_order_number"] == "100004"
        assert expected["vendor_number"] == "L00186"
        assert expected["order_date"] == "2026-06-23"
        assert expected["vendor"]["company"] == "Containertjänst i Tyresö AB"
        first = expected["line_items"][0]
        assert first["item_no"] == "ART25304"
        assert first["unit_of_measure"] == "Styck"
        assert Decimal(first["unit_price"]) == Decimal("2091.68")
        assert Decimal(first["amount"]) == Decimal("41833.60")


@pytest.mark.parametrize("lang", ["en", "sv"])
def test_real_pdf_if_present(lang):
    """Run the real PDF end-to-end when it exists; skip otherwise.

    Dropping ``purchase_order.pdf`` into the language fixture directory activates real
    end-to-end validation with zero code changes.
    """
    pdf = _pdf_path(lang)
    if not pdf.exists():
        pytest.skip(f"No real PDF at {pdf} — drop the real MCR BC PDF here to validate it")
    if lang == "sv":
        pytest.skip("Swedish real-PDF extraction is implemented in later steps")

    from app.pdf_reader import extract_text_from_pdf

    text = extract_text_from_pdf(str(pdf))
    result = parse_mcr_purchase_order(text)
    assert_matches_expected(result, _load_expected(lang))

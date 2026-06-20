from decimal import Decimal, InvalidOperation

import pytest

from app.parser import find, parse_decimal, parse_mcr_purchase_order


class TestParseDecimal:
    def test_dot_separator(self):
        assert parse_decimal("10.50") == Decimal("10.50")

    def test_comma_separator(self):
        assert parse_decimal("10,50") == Decimal("10.50")

    def test_with_spaces(self):
        assert parse_decimal("1 000,50") == Decimal("1000.50")

    def test_integer_string(self):
        assert parse_decimal("42") == Decimal("42")

    def test_invalid_raises(self):
        with pytest.raises(InvalidOperation):
            parse_decimal("not-a-number")


class TestFind:
    def test_match_returns_group1(self):
        assert find(r"Order No\.\s*(\S+)", "Order No. PO-123") == "PO-123"

    def test_no_match_returns_none(self):
        assert find(r"Order No\.\s*(\S+)", "Nothing here") is None

    def test_no_match_custom_default(self):
        assert find(r"X (\S+)", "nothing", default="fallback") == "fallback"

    def test_case_insensitive(self):
        assert find(r"order no\.\s*(\S+)", "ORDER No. PO-123") == "PO-123"

    def test_strips_whitespace_from_result(self):
        assert find(r"Key:\s+(\S+)", "Key:  VALUE") == "VALUE"


class TestParseMcrPurchaseOrder:
    def test_full_valid_po_status(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.status == "completed"
        assert result.requires_review is False
        assert result.warnings == []
        assert result.confidence == 0.95

    def test_po_number_extracted(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.data.purchase_order_number == "100000"

    def test_vendor_number_extracted(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.data.vendor_number == "L00141"

    def test_order_date_normalized(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.data.order_date == "2024-08-16"

    def test_payment_terms_extracted(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.data.payment_terms == "30 dagar netto"

    def test_note_of_goods_extracted(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.data.note_of_goods == "MCR03"

    def test_currency_extracted(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.data.currency == "EUR"

    def test_vendor_contact_extracted(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.data.vendor is not None
        assert result.data.vendor.contact == "Karin Schaefer"

    def test_vat_number_in_vendor(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.data.vendor is not None
        assert result.data.vendor.vat_registration_no == "DE814860766"

    def test_line_items_count(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert len(result.data.line_items) == 1

    def test_line_item_fields(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        first = result.data.line_items[0]
        assert first.item_no == "ART10247"
        assert first.description == "Vändskiva (komplett)"
        assert first.quantity == Decimal("1")
        assert first.unit_price == Decimal("5.00")
        assert first.amount == Decimal("5.00")

    def test_total_amount_extracted(self, sample_mcr_text):
        result = parse_mcr_purchase_order(sample_mcr_text)
        assert result.data.amount_excl_vat == Decimal("5.00")

    def test_missing_po_number_warns(self):
        text = "Date: 15.01.2024\nCustomer: Test Corp\nTotal EUR 0,00\n"
        result = parse_mcr_purchase_order(text)
        assert any("Purchase order number" in w for w in result.warnings)
        assert result.data.purchase_order_number == "UNKNOWN"

    def test_no_line_items_warns(self):
        text = "Purchase Order No. PO-001\nTotal EUR 0,00\n"
        result = parse_mcr_purchase_order(text)
        assert any("No line items" in w for w in result.warnings)

    def test_sum_mismatch_warns(self):
        text = (
            "Purchase Order No. PO-001\n"
            "ART001 Widget 1 Pieces 5,00 5,00\n"
            "Total EUR 9,99\n"
        )
        result = parse_mcr_purchase_order(text)
        assert any("does not match" in w for w in result.warnings)

    def test_needs_review_on_warnings(self):
        result = parse_mcr_purchase_order("No useful content here")
        assert result.status == "needs_review"
        assert result.confidence == 0.70
        assert result.requires_review is True

    def test_po_number_order_no_format(self):
        text = "Order No. ORD-999\nTotal EUR 0,00\n"
        result = parse_mcr_purchase_order(text)
        assert result.data.purchase_order_number == "ORD-999"

    def test_currency_usd_detected(self):
        text = "Purchase Order No. PO-001\nART001 Widget 1 Pieces 5,00 5,00\nTotal USD 5,00\n"
        result = parse_mcr_purchase_order(text)
        assert result.data.currency == "USD"

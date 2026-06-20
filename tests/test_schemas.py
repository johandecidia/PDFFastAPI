from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas import ExtractionResponse, LineItem, Party, PurchaseOrder


class TestLineItem:
    def test_valid_creation(self):
        item = LineItem(
            item_no="ART001",
            description="Test Item",
            quantity=Decimal("2"),
            unit_of_measure="Pieces",
            unit_price=Decimal("5.00"),
            amount=Decimal("10.00"),
        )
        assert item.item_no == "ART001"
        assert item.amount == Decimal("10.00")

    def test_requires_all_fields(self):
        with pytest.raises(ValidationError):
            LineItem(item_no="ART001")


class TestParty:
    def test_all_fields_optional(self):
        party = Party()
        assert party.company is None
        assert party.vat_registration_no is None

    def test_partial_creation(self):
        party = Party(company="ACME Corp", vat_registration_no="SE999")
        assert party.company == "ACME Corp"
        assert party.vat_registration_no == "SE999"


class TestPurchaseOrder:
    def test_default_document_type(self):
        po = PurchaseOrder(
            purchase_order_number="PO-001",
            line_items=[],
            amount_excl_vat=Decimal("0"),
        )
        assert po.document_type == "purchase_order"

    def test_default_currency(self):
        po = PurchaseOrder(
            purchase_order_number="PO-001",
            line_items=[],
            amount_excl_vat=Decimal("0"),
        )
        assert po.currency == "EUR"

    def test_requires_po_number(self):
        with pytest.raises(ValidationError):
            PurchaseOrder(line_items=[], amount_excl_vat=Decimal("0"))


class TestExtractionResponse:
    def test_completed_status(self):
        po = PurchaseOrder(
            purchase_order_number="PO-001",
            line_items=[],
            amount_excl_vat=Decimal("0"),
        )
        response = ExtractionResponse(
            status="completed",
            confidence=0.95,
            requires_review=False,
            warnings=[],
            data=po,
        )
        assert response.status == "completed"
        assert response.data is not None

    def test_data_field_optional(self):
        response = ExtractionResponse(
            status="needs_review",
            confidence=0.5,
            requires_review=True,
            warnings=["missing data"],
        )
        assert response.data is None

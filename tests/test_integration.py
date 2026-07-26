"""End-to-end endpoint integration matrix.

The PDF reader is patched to return a document built from fixture/sample text (no real
PDFs are available), exercising the full endpoint pipeline otherwise unchanged.
"""

from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.doc_factory import doc_from_text, load_source_text

# An English document whose header the new engine cannot read (no BC value-before-label
# layout, no coordinates) but the legacy parser can — used to exercise the EN fallback.
EN_FALLBACK_TEXT = """\
Purchase Order
Order No. PO-123
Vendor No. V001
Amount Excl. VAT
ART001 Widget 1 Pieces 5,00 5,00
EUR 5,00
"""


@pytest.fixture
def client():
    return TestClient(app)


def _post(client, text, **data):
    with patch("app.main.read_document", return_value=doc_from_text(text)):
        return client.post(
            "/v1/purchase-orders/extract",
            files={"file": ("order.pdf", b"%PDF-1.4", "application/pdf")},
            data=data,
        )


class TestLanguageDetection:
    def test_english_document(self, client):
        body = _post(client, load_source_text("en")).json()
        assert body["status"] == "completed"
        assert body["detected_language"] == "en"
        assert body["profile_key"] == "mcr_bc_purchase_order_en_v1"

    def test_swedish_document_known_values(self, client):
        body = _post(client, load_source_text("sv")).json()
        assert body["status"] == "completed"
        assert body["detected_language"] == "sv"
        assert body["profile_key"] == "mcr_bc_purchase_order_sv_v1"

        data = body["data"]
        assert data["purchase_order_number"] == "100004"
        assert data["vendor_number"] == "L00186"
        assert data["order_date"] == "2026-06-23"
        assert data["currency"] == "SEK"
        assert data["vendor"]["company"] == "Containertjänst i Tyresö AB"
        assert data["amount_excl_vat"] == "41833.60"

        line = data["line_items"][0]
        assert line["item_no"] == "ART25304"
        assert line["description"] == "Boom 5 - Klass 5"
        assert Decimal(line["quantity"]) == Decimal("20")
        assert line["unit_of_measure"] == "Styck"
        assert Decimal(line["unit_price"]) == Decimal("2091.68")
        assert Decimal(line["amount"]) == Decimal("41833.60")


class TestHints:
    def test_swedish_language_hint(self, client):
        body = _post(client, load_source_text("sv"), language="sv").json()
        assert body["profile_key"] == "mcr_bc_purchase_order_sv_v1"

    def test_english_explicit_profile(self, client):
        body = _post(
            client, load_source_text("en"), profile_key="mcr_bc_purchase_order_en_v1"
        ).json()
        assert body["status"] == "completed"
        assert body["profile_key"] == "mcr_bc_purchase_order_en_v1"

    def test_swedish_explicit_profile(self, client):
        body = _post(
            client, load_source_text("sv"), profile_key="mcr_bc_purchase_order_sv_v1"
        ).json()
        assert body["profile_key"] == "mcr_bc_purchase_order_sv_v1"
        assert body["data"]["purchase_order_number"] == "100004"


class TestControlledErrors:
    def test_unknown_document(self, client):
        body = _post(client, "totally unrelated text with no anchors").json()
        assert body["status"] == "needs_review"
        assert "unknown_document_profile" in body["warning_codes"]
        assert body["data"] is None

    def test_invalid_profile_key_is_4xx(self, client):
        response = _post(client, load_source_text("en"), profile_key="nope_v1")
        assert response.status_code == 422
        assert "nope_v1" in response.json()["detail"]

    def test_unsupported_language_is_4xx(self, client):
        response = _post(client, load_source_text("en"), language="de")
        assert response.status_code == 422

    def test_textless_pdf_needs_review(self, client):
        body = _post(client, "   ").json()
        assert body["status"] == "needs_review"
        assert body["data"] is None

    def test_malformed_pdf_is_422(self, client):
        with patch("app.main.read_document", side_effect=ValueError("broken pdf")):
            response = client.post(
                "/v1/purchase-orders/extract",
                files={"file": ("bad.pdf", b"not really a pdf", "application/pdf")},
            )
        assert response.status_code == 422
        # No stack trace leaks to the client.
        assert "Traceback" not in response.text


class TestLegacyFallback:
    def test_english_fallback_used(self, client):
        response = _post(client, EN_FALLBACK_TEXT)
        assert response.status_code == 200
        body = response.json()
        assert "legacy_parser_fallback_used" in body["warning_codes"]
        assert body["data"]["purchase_order_number"] == "PO-123"
        assert len(body["data"]["line_items"]) == 1

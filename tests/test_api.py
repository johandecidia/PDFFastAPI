from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.doc_factory import doc_from_text


@pytest.fixture
def client():
    return TestClient(app)


def _patch_reader(text):
    """Patch the endpoint's PDF reader to return a document built from ``text``."""
    return patch("app.main.read_document", return_value=doc_from_text(text))


class TestHealthEndpoints:
    def test_root_returns_ok(self, client):
        response = client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["service"] == "pdf-purchase-order-extractor"

    def test_health_returns_ok(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


class TestExtractEndpoint:
    def test_non_pdf_rejected(self, client):
        response = client.post(
            "/v1/purchase-orders/extract",
            files={"file": ("doc.txt", b"not a pdf", "text/plain")},
        )
        assert response.status_code == 422

    def test_missing_file_returns_422(self, client):
        response = client.post("/v1/purchase-orders/extract")
        assert response.status_code == 422

    def test_textless_pdf_needs_review(self, client):
        # A readable PDF with no extractable text is a controlled needs_review, not a 500.
        with _patch_reader("   "):
            response = client.post(
                "/v1/purchase-orders/extract",
                files={"file": ("test.pdf", b"%PDF-1.4", "application/pdf")},
            )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "needs_review"
        assert body["requires_review"] is True
        assert body["data"] is None

    def test_valid_pdf_returns_extraction(self, client, sample_mcr_text):
        with _patch_reader(sample_mcr_text):
            response = client.post(
                "/v1/purchase-orders/extract",
                files={"file": ("order.pdf", b"%PDF-1.4", "application/pdf")},
            )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "completed"
        assert body["data"]["purchase_order_number"] == "100000"
        assert len(body["data"]["line_items"]) == 1

    def test_valid_pdf_response_structure(self, client, sample_mcr_text):
        with _patch_reader(sample_mcr_text):
            response = client.post(
                "/v1/purchase-orders/extract",
                files={"file": ("order.pdf", b"%PDF-1.4", "application/pdf")},
            )
        body = response.json()
        # Original contract fields.
        for key in ("status", "confidence", "requires_review", "warnings", "data"):
            assert key in body
        # Additive metadata.
        for key in ("warning_codes", "detected_language", "profile_key", "profile_version"):
            assert key in body
        assert body["detected_language"] == "en"
        assert body["profile_key"] == "mcr_bc_purchase_order_en_v1"

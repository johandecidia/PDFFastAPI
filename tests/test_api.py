from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    return TestClient(app)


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

    def test_empty_pdf_returns_422(self, client):
        with patch("app.main.extract_text_from_pdf", return_value="   "):
            response = client.post(
                "/v1/purchase-orders/extract",
                files={"file": ("test.pdf", b"%PDF-1.4", "application/pdf")},
            )
        assert response.status_code == 422
        assert "No text" in response.json()["detail"]

    def test_valid_pdf_returns_extraction(self, client, sample_mcr_text):
        with patch("app.main.extract_text_from_pdf", return_value=sample_mcr_text):
            response = client.post(
                "/v1/purchase-orders/extract",
                files={"file": ("order.pdf", b"%PDF-1.4", "application/pdf")},
            )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "completed"
        assert body["data"]["purchase_order_number"] == "PO-2024-001"
        assert len(body["data"]["line_items"]) == 2

    def test_valid_pdf_response_structure(self, client, sample_mcr_text):
        with patch("app.main.extract_text_from_pdf", return_value=sample_mcr_text):
            response = client.post(
                "/v1/purchase-orders/extract",
                files={"file": ("order.pdf", b"%PDF-1.4", "application/pdf")},
            )
        body = response.json()
        assert "status" in body
        assert "confidence" in body
        assert "requires_review" in body
        assert "warnings" in body
        assert "data" in body

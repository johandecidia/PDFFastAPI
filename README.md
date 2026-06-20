# PDF Purchase Order Extractor

A lightweight FastAPI service that extracts structured data from MCR-style purchase order PDFs.

## What it does

- Accepts a PDF upload via HTTP
- Extracts text using `pdfplumber`
- Parses MCR-like purchase orders with regex
- Returns structured JSON (order number, vendor, line items, totals)

## Run locally with Docker Compose

```bash
docker compose up --build
```

The API will be available at http://localhost:8000.

- Swagger UI: http://localhost:8000/docs
- Health check: http://localhost:8000/health

## Test the endpoint

```bash
curl -X POST \
  -F "file=@inkopsorder.pdf" \
  http://localhost:8000/v1/purchase-orders/extract
```

Example response:

```json
{
  "status": "completed",
  "confidence": 0.95,
  "requires_review": false,
  "warnings": [],
  "data": {
    "document_type": "purchase_order",
    "purchase_order_number": "PO-12345",
    "vendor_number": "V001",
    "order_date": "2024-01-15",
    "payment_terms": "Net 30",
    "currency": "EUR",
    "line_items": [
      {
        "item_no": "ART10247",
        "description": "Vändskiva (komplett)",
        "quantity": "1",
        "unit_of_measure": "Pieces",
        "unit_price": "5.00",
        "amount": "5.00"
      }
    ],
    "amount_excl_vat": "5.00"
  }
}
```

## Deploy to Railway

1. Push this repository to GitHub.
2. Create a new Railway project and connect your repo.
3. Railway will use `railway.json` + `Dockerfile` automatically.
4. Railway injects the `$PORT` environment variable — no config needed.

## Limitations (MVP)

- No database, no auth, no job queue
- No OCR — PDFs must contain selectable text
- No LLM — pure regex parsing
- Only MCR-style purchase orders are supported

# PDF Purchase Order Extractor

A FastAPI service that extracts structured data from **Microsoft Business Central**
Purchase Order PDFs, in **English and Swedish**, using versioned, file-based **document
profiles**. The language and correct profile are detected automatically; language-specific
labels and rules live in JSON profiles, not in Python code.

## What it does

- Accepts a PDF upload via HTTP.
- Reads it into a rich representation (text + per-word coordinates) with `pdfplumber`.
- Auto-detects the document profile (English or Swedish MCR BC Purchase Order).
- Extracts header fields, vendor/ship-to parties and line items — coordinate-first, with
  robust text fallbacks.
- Validates line math and totals, computes a confidence score, and returns structured JSON.
- Protects the existing English behavior with a legacy-parser safety net.

## Architecture

```
upload
  ↓  app/document_reader        general, language-agnostic pdfplumber reader
DocumentRepresentation          full_text + pages[] + per-word coordinates
  ↓  app/profiles/resolver      score detection anchors → pick a profile
ResolvedProfile                 explicit key > language hint > auto-detection
  ↓  app/extraction             profile-driven engine (header grid, parties, line table)
ExtractionResult                fields, parties, line items (internal, with metadata)
  ↓  app/normalization          Decimal-safe numbers, strptime dates, unit mapping
  ↓  app/validation             warnings, line/total checks, confidence, status
ExtractionResponse              the API contract
```

Key modules:

| Module | Responsibility |
|--------|----------------|
| `app/document_reader/` | Read a PDF into `DocumentRepresentation` (no document/language logic). |
| `app/profiles/` | Profile models, `FileProfileRepository`, and the resolver. |
| `app/extraction/` | `PurchaseOrderExtractionEngine` + strategies (header grid, party, line table). |
| `app/normalization/` | Locale-aware `Decimal`/date/unit helpers. |
| `app/validation/` | `WarningItem` catalog, line/total checks, confidence, status. |
| `app/service.py` | Orchestrates the pipeline and builds the response. |
| `app/legacy/` | The original regex parser/reader, retained as an English safety fallback. |

Money is always `Decimal`, never `float`. Profiles contain **no executable code** — only
labels, anchors, locale, mappings and a choice among known strategies.

## API

```
POST /v1/purchase-orders/extract
Content-Type: multipart/form-data
```

Form fields:

| Field | Required | Description |
|-------|----------|-------------|
| `file` | yes | The PDF to extract. |
| `language` | no | Restrict candidate profiles (`en` or `sv`). |
| `profile_key` | no | Force a specific profile (e.g. `mcr_bc_purchase_order_sv_v1`). |

Selection precedence: explicit `profile_key` → `language` filter → automatic detection.
An unknown `profile_key` or unsupported `language` returns a controlled `422`.

### Examples

```bash
# Auto-detect language and profile
curl -X POST -F "file=@purchase-order.pdf" \
  http://localhost:8000/v1/purchase-orders/extract

# Restrict to Swedish profiles
curl -X POST -F "file=@purchase-order.pdf" -F "language=sv" \
  http://localhost:8000/v1/purchase-orders/extract

# Force a specific profile
curl -X POST -F "file=@purchase-order.pdf" \
  -F "profile_key=mcr_bc_purchase_order_sv_v1" \
  http://localhost:8000/v1/purchase-orders/extract
```

### Response

The original contract is preserved; metadata fields are **additive**:

```json
{
  "status": "completed",
  "confidence": 0.95,
  "requires_review": false,
  "warnings": [],
  "warning_codes": [],
  "detected_language": "sv",
  "profile_key": "mcr_bc_purchase_order_sv_v1",
  "profile_version": 1,
  "data": {
    "document_type": "purchase_order",
    "purchase_order_number": "100004",
    "vendor_number": "L00186",
    "order_date": "2026-06-23",
    "expected_receipt_date": "2026-06-30",
    "currency": "SEK",
    "vendor": {"company": "Containertjänst i Tyresö AB"},
    "line_items": [
      {"item_no": "ART25304", "description": "Boom 5 - Klass 5",
       "quantity": "20", "unit_of_measure": "Styck",
       "unit_price": "2091.68", "amount": "41833.60"}
    ],
    "amount_excl_vat": "41833.60"
  }
}
```

- `warnings` are human-readable; `warning_codes` are stable machine codes (see below).
- A result whose `purchase_order_number` is `"UNKNOWN"`, or with any critical error, can
  never be `completed` — it becomes `needs_review` with `requires_review: true`.

## How a document profile works

A profile (`app/profiles/definitions/*.json`) is validated against
`app/profiles/models.py::DocumentProfile` and contains:

- `detection` — weighted anchors (some `required`) and a `minimum_score`. The resolver
  scores every active profile (Unicode-space-normalized, case-insensitive) and picks the
  best qualifying one; ties → `ambiguous_document_profile`, none → `unknown_document_profile`.
- `locale` — `decimal_separator`, `thousands_separators` (space/NBSP/narrow/figure) and
  `date_formats` (used verbatim by `strptime`).
- `labels` — canonical field name → accepted labels in the document.
- `value_mappings` — e.g. unit normalization (`Stk`/`st` → `Styck`).
- `line_table` — column `headers` (one column may span several words) and `stop_anchors`.

The `No.`/`Nr` ambiguity (Purchase Order label vs item column) is resolved by a
coordinate **header grid**: the PO number is read only from the header band above the line
table, never from the item column.

## How to add a new document profile

1. Create `app/profiles/definitions/<key>.json` (unique `profile_key`, `version`, and
   `document_type: "purchase_order"`).
2. Define `detection` anchors — include at least one `required` anchor that uniquely
   identifies the layout/language.
3. Define `labels` for the canonical fields.
4. Define `locale` (decimal/thousands separators and date formats).
5. Define `line_table.headers` (canonical column → header labels) and `stop_anchors`.
6. Add a golden fixture under
   `tests/fixtures/purchase_orders/.../<lang>/` — `source_text.txt` (or a real
   `purchase_order.pdf`) plus `expected.json`.
7. Run `python3 -m pytest`.
8. **Do not** set `active: true` until the golden test passes.

## Warning codes

`unknown_document_profile`, `ambiguous_document_profile`,
`purchase_order_number_not_found`, `vendor_number_not_found`, `order_date_not_found`,
`currency_not_found`, `no_line_items`, `line_item_parse_failed`, `line_amount_mismatch`,
`line_items_total_mismatch`, `total_amount_not_found`, `unsupported_number_format`,
`unsupported_date_format`, `legacy_line_parser_used`, `legacy_parser_fallback_used`.

## Legacy fallback

The original regex parser lives in `app/legacy/` and is **retained**. For English
documents, if the new engine hits a critical error the legacy parser runs; if it produces
a usable result that result is returned with `legacy_parser_fallback_used`. Swedish
documents use the new engine only.

## From files to a database (future)

Profiles are file-based in this MVP but sit behind `ProfileRepository` (a `Protocol`).
`FileProfileRepository` can be replaced by a `PostgresProfileRepository` implementing the
same interface — the resolver, engine and endpoint are unchanged (they receive the
repository via dependency injection in `app/main.py`).

## Running the tests

```bash
python3 -m pytest
```

Fixtures live under `tests/fixtures/purchase_orders/business_central/mcr/{en,sv}/`. Because
no real PDFs ship with the repo, coordinate logic is tested against PDFs generated in-memory
(`tests/pdf_factory.py`) and against the linearized text fixtures. Dropping a real
`purchase_order.pdf` into a language directory automatically activates real-PDF validation
for that language (see that folder's `README.md`).

## MVP limitations

- Profiles are file-based (no database, no auth, no job queue).
- No OCR — PDFs must contain selectable text.
- Only the MCR Business Central Purchase Order layout is profiled (English + Swedish).
- The exact production PDFs were not available during development, so the Swedish fixture
  is synthesized from the known example and coordinate logic is validated against generated
  PDFs rather than the real files.

## Run locally with Docker Compose

```bash
docker compose up --build
```

- API: http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- Health check: http://localhost:8000/health

## Deploy to Railway

1. Push this repository to GitHub.
2. Create a Railway project and connect the repo.
3. Railway uses `railway.json` + `Dockerfile` automatically and injects `$PORT`.

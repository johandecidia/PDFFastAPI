# MCR Business Central Purchase Order golden fixtures

Golden regression fixtures for the MCR Business Central Purchase Order layout, in
English (`en/`) and Swedish (`sv/`).

## Layout

```
en/
├── purchase_order.pdf   # OPTIONAL real PDF — drop the real English MCR BC PO here
├── source_text.txt      # linearized pdfplumber-style text used when no PDF is present
└── expected.json        # golden expected extraction output
sv/
├── purchase_order.pdf   # OPTIONAL real PDF — drop the real Swedish MCR BC PO here
├── source_text.txt
└── expected.json
```

## How the golden tests use these files (`tests/test_golden.py`)

1. If `purchase_order.pdf` exists, the real PDF is read with the production
   `pdfplumber` reader and extracted end-to-end.
2. Otherwise the extractor runs against `source_text.txt`.
3. The result is compared field-by-field against `expected.json`, comparing numeric
   fields as `Decimal` (not order-dependent JSON strings).

Dropping a real `purchase_order.pdf` into either directory automatically activates
real-PDF validation for that language — no code change required.

## ⚠️ Provenance / status

- `en/source_text.txt` mirrors the shape of the existing MCR English sample
  (`tests/conftest.py::SAMPLE_MCR_TEXT`) enriched with Ship-to/Buy-from address
  blocks and a second line item so the golden test covers company/address/line-count.
- `sv/source_text.txt` and `sv/expected.json` are **synthesized** from the values in
  the MVP brief (PO 100004, vendor L00186, 2026-06-23, Containertjänst i Tyresö AB,
  ART25304 "Boom 5 - Klass 5", 20 Styck, 2091.68, 41833.60). **No real Swedish PDF
  was available**, so the Swedish coordinates/layout are best-effort. Replace with the
  real PDF + its true pdfplumber text as soon as it is available.

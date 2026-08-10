from app.extraction import PurchaseOrderExtractionEngine
from app.extraction.models import ExtractedValue, ExtractionResult, LineItemValue
from app.profiles import FileProfileRepository, resolve_profile
from app.profiles.resolver import ResolvedProfile
from app.validation import (
    CONFIDENCE_THRESHOLD,
    ConfidenceInputs,
    ValidationOutcome,
    compute_confidence,
    decide_status,
    validate,
)
from tests.doc_factory import doc_from_text, load_source_text


def _ev(value):
    return ExtractedValue(value=value, strategy="test")


def _extraction(
    po="100004", vendor="L00186", order_date="2026-06-23", currency="SEK",
    amount="41833.60", items=None, warning_codes=None,
):
    fields = {
        "purchase_order_number": _ev(po),
        "vendor_number": _ev(vendor),
        "order_date": _ev(order_date),
        "currency": _ev(currency),
        "amount_excl_vat": _ev(amount),
    }
    return ExtractionResult(
        fields=fields, line_items=items or [], warning_codes=warning_codes or []
    )


def _resolved(status_hint="ok", warning_codes=None):
    return ResolvedProfile(
        profile=None, match=None, detected_language="sv",
        status_hint=status_hint, warning_codes=warning_codes or [], warnings=[],
    )


def _item(qty="20", price="2091.68", amount="41833.60"):
    return LineItemValue(
        item_no="ART25304", description="Boom 5 - Klass 5",
        quantity=qty, unit_price=price, unit_of_measure="Styck", amount=amount,
    )


class TestConfidence:
    def test_perfect(self):
        assert compute_confidence(ConfidenceInputs()) == 1.0

    def test_deductions_and_clamp(self):
        assert compute_confidence(ConfidenceInputs(po_missing=True)) == 0.60
        assert compute_confidence(ConfidenceInputs(legacy_fallback=True)) == 0.95
        # line math errors cap at -0.30
        assert compute_confidence(ConfidenceInputs(line_math_errors=10)) == 0.70
        # clamps to zero
        assert compute_confidence(
            ConfidenceInputs(po_missing=True, no_line_items=True, total_missing=True,
                             vendor_missing=True, order_date_missing=True)
        ) == 0.0

    def test_status_rules(self):
        assert decide_status(0.95, critical_error=False) == ("completed", False)
        assert decide_status(0.95, critical_error=True) == ("needs_review", True)
        assert decide_status(CONFIDENCE_THRESHOLD - 0.01, False) == ("needs_review", True)
        assert decide_status(CONFIDENCE_THRESHOLD, False) == ("completed", False)


class TestValidate:
    def test_valid_swedish_completed(self):
        outcome = validate(
            _resolved(), _extraction(items=[_item()], warning_codes=["legacy_line_parser_used"])
        )
        assert outcome.status == "completed"
        assert outcome.requires_review is False
        assert outcome.confidence == 0.95
        assert outcome.warning_codes == ["legacy_line_parser_used"]

    def test_missing_po_is_critical(self):
        outcome = validate(_resolved(), _extraction(po=None, items=[_item()]))
        assert outcome.status == "needs_review"
        assert outcome.requires_review is True
        assert "purchase_order_number_not_found" in outcome.warning_codes

    def test_unknown_po_never_completed(self):
        outcome = validate(_resolved(), _extraction(po="UNKNOWN", items=[_item()]))
        assert outcome.status != "completed"
        assert "purchase_order_number_not_found" in outcome.warning_codes

    def test_no_line_items_is_critical(self):
        outcome = validate(_resolved(), _extraction(items=[]))
        assert outcome.status == "needs_review"
        assert "no_line_items" in outcome.warning_codes

    def test_line_amount_mismatch(self):
        bad = _item(qty="2", price="5.00", amount="99.00")  # 2*5 != 99
        outcome = validate(_resolved(), _extraction(amount="99.00", items=[bad]))
        assert "line_amount_mismatch" in outcome.warning_codes

    def test_total_mismatch(self):
        item = _item(qty="1", price="10.00", amount="10.00")
        outcome = validate(_resolved(), _extraction(amount="25.00", items=[item]))
        assert "line_items_total_mismatch" in outcome.warning_codes

    def test_tolerance_absorbs_rounding(self):
        # 3 * 3.33 = 9.99, amount 10.00 -> within 0.02 tolerance, no mismatch.
        item = _item(qty="3", price="3.33", amount="10.00")
        outcome = validate(_resolved(), _extraction(amount="10.00", items=[item]))
        assert "line_amount_mismatch" not in outcome.warning_codes
        assert "line_items_total_mismatch" not in outcome.warning_codes

    def test_warnings_deduplicated_and_ordered(self):
        outcome = validate(
            _resolved(warning_codes=["currency_not_found"]),
            _extraction(
                currency=None, order_date=None,
                items=[_item()],
                warning_codes=["currency_not_found", "legacy_line_parser_used"],
            ),
        )
        # deduplicated
        assert outcome.warning_codes.count("currency_not_found") == 1
        # ordered per the catalog: order_date_not_found before currency_not_found
        oi = outcome.warning_codes.index("order_date_not_found")
        ci = outcome.warning_codes.index("currency_not_found")
        li = outcome.warning_codes.index("legacy_line_parser_used")
        assert oi < ci < li

    def test_warning_items_have_message_and_severity(self):
        outcome = validate(_resolved(), _extraction(po=None, items=[_item()]))
        warning = next(w for w in outcome.warnings if w.code == "purchase_order_number_not_found")
        assert warning.severity == "error"
        assert warning.message
        assert isinstance(outcome, ValidationOutcome)


class TestIntegration:
    def _run(self, lang, key):
        repo = FileProfileRepository()
        doc = doc_from_text(load_source_text(lang))
        resolved = resolve_profile(doc, repo)
        extraction = PurchaseOrderExtractionEngine().extract(doc, resolved.profile)
        return validate(resolved, extraction)

    def test_swedish_fixture_completed(self):
        outcome = self._run("sv", "mcr_bc_purchase_order_sv_v1")
        assert outcome.status == "completed"
        assert outcome.confidence >= CONFIDENCE_THRESHOLD

    def test_english_fixture_completed(self):
        outcome = self._run("en", "mcr_bc_purchase_order_en_v1")
        assert outcome.status == "completed"
        assert outcome.confidence >= CONFIDENCE_THRESHOLD

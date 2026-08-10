import pytest

from app.profiles import (
    FileProfileRepository,
    ProfileDocumentTypeMismatch,
    UnknownProfileKeyError,
    UnsupportedLanguageError,
    resolve_profile,
)
from tests.doc_factory import doc_from_text, load_source_text
from tests.test_profiles import _minimal_profile, _write_profile

EN_KEY = "mcr_bc_purchase_order_en_v1"
SV_KEY = "mcr_bc_purchase_order_sv_v1"


@pytest.fixture
def repo():
    return FileProfileRepository()


class TestAutoDetection:
    def test_english_document_selects_english_profile(self, repo):
        resolved = resolve_profile(doc_from_text(load_source_text("en")), repo)
        assert resolved.profile is not None
        assert resolved.profile.profile_key == EN_KEY
        assert resolved.detected_language == "en"
        assert resolved.status_hint == "ok"
        assert resolved.warning_codes == []

    def test_swedish_document_selects_swedish_profile(self, repo):
        resolved = resolve_profile(doc_from_text(load_source_text("sv")), repo)
        assert resolved.profile is not None
        assert resolved.profile.profile_key == SV_KEY
        assert resolved.detected_language == "sv"
        assert resolved.status_hint == "ok"

    def test_unknown_document_returns_unknown_profile_code(self, repo):
        resolved = resolve_profile(doc_from_text("just some random text\nnothing here"), repo)
        assert resolved.profile is None
        assert resolved.status_hint == "needs_review"
        assert "unknown_document_profile" in resolved.warning_codes

    def test_unicode_space_is_normalized_for_matching(self, repo):
        # NBSP (U+00A0) and narrow no-break space (U+202F) inside anchor phrases
        # must still match after whitespace normalization.
        text = (
            "Ink\u00f6psorder\n"
            "Leverant\u00f6rsnr\u00a0Sida\n"
            "Belopp\u00a0exkl.\u202fmoms 10,00"
        )
        resolved = resolve_profile(doc_from_text(text), repo)
        assert resolved.profile is not None
        assert resolved.profile.language == "sv"

    def test_case_insensitive_matching(self, repo):
        text = "purchase order\nvendor no.\namount excl. vat 5,00"
        resolved = resolve_profile(doc_from_text(text), repo)
        assert resolved.profile is not None
        assert resolved.profile.language == "en"


class TestLanguageHint:
    def test_language_hint_selects_swedish(self, repo):
        resolved = resolve_profile(
            doc_from_text(load_source_text("sv")), repo, language_hint="sv"
        )
        assert resolved.profile.profile_key == SV_KEY

    def test_language_hint_restricts_candidates(self, repo):
        # An English document, but forced to Swedish candidates only -> cannot match.
        resolved = resolve_profile(
            doc_from_text(load_source_text("en")), repo, language_hint="sv"
        )
        assert resolved.profile is None
        assert "unknown_document_profile" in resolved.warning_codes

    def test_unsupported_language_raises(self, repo):
        with pytest.raises(UnsupportedLanguageError):
            resolve_profile(doc_from_text("anything"), repo, language_hint="de")


class TestExplicitProfileKey:
    def test_explicit_swedish_profile_works(self, repo):
        resolved = resolve_profile(
            doc_from_text(load_source_text("sv")), repo, profile_key=SV_KEY
        )
        assert resolved.profile.profile_key == SV_KEY
        assert resolved.status_hint == "ok"

    def test_explicit_key_wins_but_flags_poor_match(self, repo):
        # Explicit Swedish profile on an English document: honored, but required
        # anchor "Inköpsorder" is missing -> needs_review with a warning.
        resolved = resolve_profile(
            doc_from_text(load_source_text("en")), repo, profile_key=SV_KEY
        )
        assert resolved.profile.profile_key == SV_KEY
        assert resolved.status_hint == "needs_review"
        assert any("missing required" in w.lower() for w in resolved.warnings)

    def test_unknown_profile_key_raises(self, repo):
        with pytest.raises(UnknownProfileKeyError):
            resolve_profile(doc_from_text("anything"), repo, profile_key="nope_v1")

    def test_wrong_document_type_raises(self, tmp_path):
        data = _minimal_profile("invoice_v1")
        data["document_type"] = "invoice"
        _write_profile(tmp_path, "invoice.json", data)
        repo = FileProfileRepository(tmp_path)
        with pytest.raises(ProfileDocumentTypeMismatch):
            resolve_profile(doc_from_text("anything"), repo, profile_key="invoice_v1")


class TestAmbiguity:
    def test_two_close_profiles_are_ambiguous(self, tmp_path):
        for key in ("alpha_v1", "beta_v1"):
            data = _minimal_profile(key)
            data["detection"] = {
                "minimum_score": 1.0,
                "anchors": [{"text": "Shared Anchor", "weight": 2.0, "required": True}],
            }
            _write_profile(tmp_path, f"{key}.json", data)
        repo = FileProfileRepository(tmp_path)

        resolved = resolve_profile(doc_from_text("Shared Anchor present here"), repo)
        assert resolved.profile is None
        assert "ambiguous_document_profile" in resolved.warning_codes
        assert resolved.status_hint == "needs_review"

    def test_clear_winner_not_ambiguous(self, tmp_path):
        strong = _minimal_profile("strong_v1")
        strong["detection"] = {
            "minimum_score": 1.0,
            "anchors": [
                {"text": "Shared", "weight": 1.0, "required": True},
                {"text": "StrongOnly", "weight": 3.0},
            ],
        }
        weak = _minimal_profile("weak_v1")
        weak["detection"] = {
            "minimum_score": 1.0,
            "anchors": [{"text": "Shared", "weight": 1.0, "required": True}],
        }
        _write_profile(tmp_path, "strong.json", strong)
        _write_profile(tmp_path, "weak.json", weak)
        repo = FileProfileRepository(tmp_path)

        resolved = resolve_profile(doc_from_text("Shared and StrongOnly here"), repo)
        assert resolved.profile is not None
        assert resolved.profile.profile_key == "strong_v1"

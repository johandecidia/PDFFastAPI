import json
from pathlib import Path

import pytest

from app.profiles import (
    DocumentProfile,
    FileProfileRepository,
    ProfileLoadError,
    ProfileRepository,
    load_profiles_from_dir,
)

EN_KEY = "mcr_bc_purchase_order_en_v1"
SV_KEY = "mcr_bc_purchase_order_sv_v1"


def _minimal_profile(profile_key: str, language: str = "en") -> dict:
    return {
        "profile_key": profile_key,
        "version": 1,
        "active": True,
        "document_type": "purchase_order",
        "language": language,
        "source_system": "business_central",
        "detection": {
            "minimum_score": 1.0,
            "anchors": [{"text": "Purchase Order", "weight": 1.0, "required": True}],
        },
        "locale": {
            "decimal_separator": ",",
            "thousands_separators": [" "],
            "date_formats": ["%y-%m-%d"],
        },
        "labels": {"purchase_order_number": ["No."]},
        "line_table": {"headers": {"item_no": ["No."]}, "stop_anchors": ["Total"]},
    }


def _write_profile(directory: Path, name: str, data: dict) -> None:
    (directory / name).write_text(json.dumps(data), encoding="utf-8")


class TestBundledProfiles:
    def test_repository_satisfies_protocol(self):
        repo = FileProfileRepository()
        assert isinstance(repo, ProfileRepository)

    def test_loads_both_bundled_profiles(self):
        repo = FileProfileRepository()
        keys = {p.profile_key for p in repo.list_all()}
        assert {EN_KEY, SV_KEY} <= keys

    def test_get_by_key(self):
        repo = FileProfileRepository()
        assert repo.get_by_key(EN_KEY).language == "en"
        assert repo.get_by_key(SV_KEY).language == "sv"
        assert repo.get_by_key("does_not_exist") is None

    def test_list_active_contains_both(self):
        repo = FileProfileRepository()
        active_keys = {p.profile_key for p in repo.list_active()}
        assert {EN_KEY, SV_KEY} <= active_keys

    def test_english_profile_shape(self):
        profile = FileProfileRepository().get_by_key(EN_KEY)
        assert profile.document_type == "purchase_order"
        required = [a.text for a in profile.detection.anchors if a.required]
        assert "Purchase Order" in required
        assert profile.labels["vendor_number"] == ["Vendor No."]
        assert profile.line_table.headers["unit_of_measure"] == ["Unit of Measure"]
        assert profile.locale.decimal_separator == ","

    def test_swedish_profile_shape(self):
        profile = FileProfileRepository().get_by_key(SV_KEY)
        required = [a.text for a in profile.detection.anchors if a.required]
        assert "Inköpsorder" in required
        assert profile.labels["vendor_number"] == ["Leverantörsnr"]
        assert profile.line_table.headers["unit_of_measure"] == ["Enhet"]
        assert profile.value_mappings["unit_of_measure"]["Stk"] == "Styck"
        # NBSP and narrow/figure spaces must be preserved as thousands separators.
        assert " " in profile.locale.thousands_separators


class TestLoaderValidation:
    def test_duplicate_profile_key_raises(self, tmp_path):
        _write_profile(tmp_path, "a.json", _minimal_profile("dup_key"))
        _write_profile(tmp_path, "b.json", _minimal_profile("dup_key"))
        with pytest.raises(ProfileLoadError, match="Duplicate profile_key"):
            load_profiles_from_dir(tmp_path)

    def test_invalid_json_raises(self, tmp_path):
        (tmp_path / "bad.json").write_text("{ not valid json ", encoding="utf-8")
        with pytest.raises(ProfileLoadError, match="Invalid JSON"):
            load_profiles_from_dir(tmp_path)

    def test_missing_required_field_raises(self, tmp_path):
        data = _minimal_profile("missing")
        del data["detection"]
        _write_profile(tmp_path, "p.json", data)
        with pytest.raises(ProfileLoadError, match="Invalid profile"):
            load_profiles_from_dir(tmp_path)

    def test_unknown_field_raises(self, tmp_path):
        data = _minimal_profile("extra")
        data["surprise"] = "not allowed"
        _write_profile(tmp_path, "p.json", data)
        with pytest.raises(ProfileLoadError, match="Invalid profile"):
            load_profiles_from_dir(tmp_path)

    def test_missing_directory_raises(self, tmp_path):
        with pytest.raises(ProfileLoadError):
            load_profiles_from_dir(tmp_path / "nope")

    def test_deterministic_order(self, tmp_path):
        _write_profile(tmp_path, "z.json", _minimal_profile("z_key"))
        _write_profile(tmp_path, "a.json", _minimal_profile("a_key"))
        keys = [p.profile_key for p in load_profiles_from_dir(tmp_path)]
        assert keys == ["a_key", "z_key"]


class TestActiveFiltering:
    def test_inactive_excluded_from_list_active_but_retrievable(self, tmp_path):
        _write_profile(tmp_path, "active.json", _minimal_profile("active_key"))
        inactive = _minimal_profile("inactive_key")
        inactive["active"] = False
        _write_profile(tmp_path, "inactive.json", inactive)

        repo = FileProfileRepository(tmp_path)
        active_keys = {p.profile_key for p in repo.list_active()}
        assert active_keys == {"active_key"}
        # Inactive profiles are still retrievable by explicit key.
        assert repo.get_by_key("inactive_key") is not None
        assert repo.get_by_key("inactive_key").active is False


def test_document_profile_is_pydantic_model():
    profile = DocumentProfile.model_validate(_minimal_profile("x"))
    assert profile.profile_key == "x"

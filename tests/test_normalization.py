from decimal import Decimal

import pytest

from app.normalization import (
    DEFAULT_UNIT_MAPPING,
    NormalizationError,
    normalize_date,
    normalize_unit,
    parse_decimal,
)

# Swedish / MCR locale.
DEC = ","
THOUSANDS = [" ", " ", " ", " "]  # space, NBSP, narrow, figure
DATE_FORMATS = ["%y-%m-%d", "%Y-%m-%d"]


class TestParseDecimal:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("2 091,68", "2091.68"),          # regular space thousands
            ("2 091,68", "2091.68"),     # NBSP
            ("2 091,68", "2091.68"),     # narrow no-break space
            ("2 091,68", "2091.68"),     # figure space
            ("2091,68", "2091.68"),           # no thousands separator
            ("2091.68", "2091.68"),           # already dot-decimal
            ("41 833,60", "41833.60"),
            ("42", "42"),
            ("0,00", "0.00"),
        ],
    )
    def test_swedish_numbers(self, raw, expected):
        assert parse_decimal(raw, DEC, THOUSANDS) == Decimal(expected)

    def test_negative_and_unicode_minus(self):
        assert parse_decimal("-5,00", DEC, THOUSANDS) == Decimal("-5.00")
        assert parse_decimal("−5,00", DEC, THOUSANDS) == Decimal("-5.00")

    def test_english_dot_locale(self):
        assert parse_decimal("1,234.56", ".", [","]) == Decimal("1234.56")

    @pytest.mark.parametrize(
        "raw", ["", "   ", "abc", "NaN", "Infinity", "1e5", "1,2,3", "1.2.3", "5,0,0"]
    )
    def test_rejects_ambiguous_or_invalid(self, raw):
        with pytest.raises(NormalizationError) as exc_info:
            parse_decimal(raw, DEC, THOUSANDS)
        assert exc_info.value.code == "unsupported_number_format"

    def test_never_silently_zero(self):
        # An invalid value must raise, never become Decimal("0").
        with pytest.raises(NormalizationError):
            parse_decimal("not-a-number", DEC, THOUSANDS)

    def test_returns_decimal_type(self):
        assert isinstance(parse_decimal("41 833,60", DEC, THOUSANDS), Decimal)


class TestNormalizeDate:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("26-06-23", "2026-06-23"),
            ("2026-06-23", "2026-06-23"),
            ("24-08-16", "2024-08-16"),
        ],
    )
    def test_supported_formats(self, raw, expected):
        assert normalize_date(raw, DATE_FORMATS) == expected

    @pytest.mark.parametrize("raw", ["2026/06/23", "not-a-date", "", "2026-13-40"])
    def test_rejects_unsupported(self, raw):
        with pytest.raises(NormalizationError) as exc_info:
            normalize_date(raw, DATE_FORMATS)
        assert exc_info.value.code == "unsupported_date_format"

    def test_does_not_guess_format(self):
        # Day-first is not in the declared formats, so it must be rejected, not guessed.
        with pytest.raises(NormalizationError):
            normalize_date("23-06-2026", DATE_FORMATS)


class TestNormalizeUnit:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("Styck", "Styck"),
            ("Stk", "Styck"),
            ("st", "Styck"),
            ("STK", "Styck"),
            (" st ", "Styck"),
            ("Pieces", "Pieces"),
            ("Pcs", "Pieces"),
            ("pcs", "Pieces"),
            ("Each", "Each"),
            ("EA", "EA"),
            ("ea", "EA"),
        ],
    )
    def test_default_mapping(self, raw, expected):
        assert normalize_unit(raw, DEFAULT_UNIT_MAPPING) == expected

    def test_unknown_unit_returned_cleaned(self):
        assert normalize_unit("  Barrels  ", DEFAULT_UNIT_MAPPING) == "Barrels"

    def test_none_passthrough(self):
        assert normalize_unit(None, DEFAULT_UNIT_MAPPING) is None

    def test_custom_mapping_override(self):
        assert normalize_unit("kg", {"kg": "Kilogram"}) == "Kilogram"

    def test_falls_back_to_default_when_no_mapping(self):
        assert normalize_unit("Stk") == "Styck"

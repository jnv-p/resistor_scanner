"""
tests.py
--------
Unit tests for resistance_calculator and color_detector modules.
Run with:  python -m pytest tests.py -v
"""

import pytest
from resistance_calculator import (
    calculate_resistance,
    decode_4_band,
    decode_5_band,
    _format_ohms,
)


# ---------------------------------------------------------------------------
# _format_ohms
# ---------------------------------------------------------------------------

class TestFormatOhms:
    def test_ohms(self):
        assert _format_ohms(470) == "470 Ω"

    def test_kilohms(self):
        assert _format_ohms(4_700) == "4.7 kΩ"

    def test_megohms(self):
        assert _format_ohms(2_200_000) == "2.2 MΩ"

    def test_gigohms(self):
        assert _format_ohms(1_000_000_000) == "1 GΩ"

    def test_zero(self):
        assert "0" in _format_ohms(0)


# ---------------------------------------------------------------------------
# 4-band decoding
# ---------------------------------------------------------------------------

class TestDecode4Band:
    def test_470_ohm_gold(self):
        r = decode_4_band(["yellow", "violet", "brown", "gold"])
        assert r.resistance_ohms == pytest.approx(470)
        assert r.tolerance == "±5%"
        assert r.is_valid

    def test_10k_ohm(self):
        r = decode_4_band(["brown", "black", "orange", "gold"])
        assert r.resistance_ohms == pytest.approx(10_000)

    def test_1_ohm(self):
        r = decode_4_band(["brown", "black", "gold", "silver"])
        assert r.resistance_ohms == pytest.approx(1.0)
        assert r.tolerance == "±10%"

    def test_100_ohm(self):
        r = decode_4_band(["brown", "black", "brown", "gold"])
        assert r.resistance_ohms == pytest.approx(100)

    def test_invalid_color(self):
        r = decode_4_band(["brown", "black", "brown", "pink"])
        assert not r.is_valid
        assert "pink" in r.error

    def test_case_insensitive(self):
        r = decode_4_band(["BROWN", "Black", "ORANGE", "Gold"])
        assert r.is_valid
        assert r.resistance_ohms == pytest.approx(10_000)


# ---------------------------------------------------------------------------
# 5-band decoding
# ---------------------------------------------------------------------------

class TestDecode5Band:
    def test_1k_1pct(self):
        r = decode_5_band(["brown", "black", "black", "brown", "brown"])
        assert r.resistance_ohms == pytest.approx(1_000)
        assert r.tolerance == "±1%"

    def test_10_ohm(self):
        r = decode_5_band(["brown", "black", "black", "gold", "brown"])
        assert r.resistance_ohms == pytest.approx(10)

    def test_4k7(self):
        r = decode_5_band(["yellow", "violet", "black", "brown", "brown"])
        assert r.resistance_ohms == pytest.approx(4_700)

    def test_with_tcr(self):
        r = decode_5_band(["brown", "black", "black", "brown", "brown", "brown"])
        assert r.tcr == "100 ppm/°C"

    def test_invalid_multiplier(self):
        r = decode_5_band(["brown", "black", "black", "pink", "gold"])
        assert not r.is_valid


# ---------------------------------------------------------------------------
# calculate_resistance dispatcher
# ---------------------------------------------------------------------------

class TestCalculateResistance:
    def test_4_band_dispatch(self):
        r = calculate_resistance(["yellow", "violet", "brown", "gold"])
        assert r.band_count == 4

    def test_5_band_dispatch(self):
        r = calculate_resistance(["brown", "black", "black", "brown", "brown"])
        assert r.band_count == 5

    def test_invalid_count(self):
        with pytest.raises(ValueError, match="Unsupported band count"):
            calculate_resistance(["brown", "black", "red"])

    def test_formatted_value_present(self):
        r = calculate_resistance(["yellow", "violet", "brown", "gold"])
        assert "Ω" in r.formatted_value

    def test_to_dict_keys(self):
        r = calculate_resistance(["yellow", "violet", "brown", "gold"])
        d = r.to_dict()
        for key in ("bands", "band_count", "resistance_ohms", "tolerance",
                    "formatted_value", "is_valid"):
            assert key in d


# ---------------------------------------------------------------------------
# Color detector (import-only smoke test – no real image needed)
# ---------------------------------------------------------------------------

class TestColorDetectorImport:
    def test_module_importable(self):
        from color_detector import detect_bands, classify_color, HSV_RANGES
        assert callable(detect_bands)
        assert callable(classify_color)
        assert len(HSV_RANGES) >= 12

    def test_classify_obvious_colors(self):
        from color_detector import classify_color
        import numpy as np

        # Pure red in HSV
        color, conf = classify_color(np.array([5, 200, 200], dtype=np.uint8))
        assert color == "red"

        # Pure yellow
        color, conf = classify_color(np.array([28, 200, 200], dtype=np.uint8))
        assert color == "yellow"

        # Near-black
        color, conf = classify_color(np.array([0, 0, 20], dtype=np.uint8))
        assert color == "black"

    def test_detect_bands_bad_bytes(self):
        from color_detector import detect_bands
        result = detect_bands(b"not_an_image", expected_bands=4)
        assert not result.is_valid
        assert result.error is not None

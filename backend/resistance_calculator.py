"""
resistance_calculator.py
------------------------
EIA standard resistor color code decoder for 4-band and 5-band resistors.
Supports full multiplier range (pico-ohms to giga-ohms) and tolerance codes.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional


# ---------------------------------------------------------------------------
# EIA color-code tables
# ---------------------------------------------------------------------------

# Significant digit value for each color (bands 1-3)
COLOR_DIGIT: dict[str, int] = {
    "black":  0,
    "brown":  1,
    "red":    2,
    "orange": 3,
    "yellow": 4,
    "green":  5,
    "blue":   6,
    "violet": 7,
    "grey":   8,
    "white":  9,
}

# Multiplier (×10^n) for each color
COLOR_MULTIPLIER: dict[str, float] = {
    "black":  1e0,
    "brown":  1e1,
    "red":    1e2,
    "orange": 1e3,
    "yellow": 1e4,
    "green":  1e5,
    "blue":   1e6,
    "violet": 1e7,
    "grey":   1e8,
    "white":  1e9,
    "gold":   0.1,
    "silver": 0.01,
}

# Tolerance percentage for each color
COLOR_TOLERANCE: dict[str, str] = {
    "brown":  "±1%",
    "red":    "±2%",
    "orange": "±3%",
    "yellow": "±4%",
    "green":  "±0.5%",
    "blue":   "±0.25%",
    "violet": "±0.1%",
    "grey":   "±0.05%",
    "gold":   "±5%",
    "silver": "±10%",
    "none":   "±20%",
}

# Temperature coefficient (ppm/°C) – 5-band resistors only
COLOR_TCR: dict[str, str] = {
    "black":  "250 ppm/°C",
    "brown":  "100 ppm/°C",
    "red":    "50 ppm/°C",
    "orange": "15 ppm/°C",
    "yellow": "25 ppm/°C",
    "green":  "20 ppm/°C",
    "blue":   "10 ppm/°C",
    "violet": "5 ppm/°C",
    "grey":   "1 ppm/°C",
}


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class ResistorResult:
    """Decoded resistor value with full metadata."""
    bands: list[str]
    band_count: int
    resistance_ohms: float
    tolerance: str
    tcr: Optional[str]
    formatted_value: str
    is_valid: bool
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "bands": self.bands,
            "band_count": self.band_count,
            "resistance_ohms": self.resistance_ohms,
            "tolerance": self.tolerance,
            "tcr": self.tcr,
            "formatted_value": self.formatted_value,
            "is_valid": self.is_valid,
            "error": self.error,
        }


# ---------------------------------------------------------------------------
# Formatting helper
# ---------------------------------------------------------------------------

def _format_ohms(value: float) -> str:
    """Convert a raw ohm value to a human-readable string (Ω / kΩ / MΩ / GΩ)."""
    if value < 1_000:
        return f"{value:g} Ω"
    elif value < 1_000_000:
        return f"{value / 1_000:g} kΩ"
    elif value < 1_000_000_000:
        return f"{value / 1_000_000:g} MΩ"
    else:
        return f"{value / 1_000_000_000:g} GΩ"


# ---------------------------------------------------------------------------
# Core decoder
# ---------------------------------------------------------------------------

def decode_4_band(bands: list[str]) -> ResistorResult:
    """
    Decode a 4-band resistor.
    Band layout: [digit1, digit2, multiplier, tolerance]
    """
    b1, b2, bm, bt = [c.lower().strip() for c in bands]

    errors: list[str] = []

    if b1 not in COLOR_DIGIT:
        errors.append(f"Invalid digit band 1: '{b1}'")
    if b2 not in COLOR_DIGIT:
        errors.append(f"Invalid digit band 2: '{b2}'")
    if bm not in COLOR_MULTIPLIER:
        errors.append(f"Invalid multiplier band: '{bm}'")
    if bt not in COLOR_TOLERANCE:
        errors.append(f"Invalid tolerance band: '{bt}'")

    if errors:
        return ResistorResult(
            bands=bands, band_count=4,
            resistance_ohms=0.0, tolerance="?", tcr=None,
            formatted_value="Error", is_valid=False,
            error="; ".join(errors),
        )

    value = (COLOR_DIGIT[b1] * 10 + COLOR_DIGIT[b2]) * COLOR_MULTIPLIER[bm]
    tolerance = COLOR_TOLERANCE[bt]

    return ResistorResult(
        bands=bands, band_count=4,
        resistance_ohms=value,
        tolerance=tolerance,
        tcr=None,
        formatted_value=_format_ohms(value),
        is_valid=True,
    )


def decode_5_band(bands: list[str]) -> ResistorResult:
    """
    Decode a 5-band resistor.
    Band layout: [digit1, digit2, digit3, multiplier, tolerance]
    Optional 6th band for TCR is ignored here (handled if passed as 6-element list).
    """
    b1, b2, b3, bm, bt = [c.lower().strip() for c in bands[:5]]
    btcr = bands[5].lower().strip() if len(bands) == 6 else None

    errors: list[str] = []

    for label, color, table in [
        ("digit band 1", b1, COLOR_DIGIT),
        ("digit band 2", b2, COLOR_DIGIT),
        ("digit band 3", b3, COLOR_DIGIT),
    ]:
        if color not in table:
            errors.append(f"Invalid {label}: '{color}'")

    if bm not in COLOR_MULTIPLIER:
        errors.append(f"Invalid multiplier band: '{bm}'")
    if bt not in COLOR_TOLERANCE:
        errors.append(f"Invalid tolerance band: '{bt}'")

    if errors:
        return ResistorResult(
            bands=bands, band_count=5,
            resistance_ohms=0.0, tolerance="?", tcr=None,
            formatted_value="Error", is_valid=False,
            error="; ".join(errors),
        )

    value = (
        COLOR_DIGIT[b1] * 100
        + COLOR_DIGIT[b2] * 10
        + COLOR_DIGIT[b3]
    ) * COLOR_MULTIPLIER[bm]

    tolerance = COLOR_TOLERANCE[bt]
    tcr = COLOR_TCR.get(btcr) if btcr else None

    return ResistorResult(
        bands=bands, band_count=5,
        resistance_ohms=value,
        tolerance=tolerance,
        tcr=tcr,
        formatted_value=_format_ohms(value),
        is_valid=True,
    )


def calculate_resistance(bands: list[str]) -> ResistorResult:
    """
    Public entry-point. Auto-dispatches based on band count (4 or 5).

    Args:
        bands: List of color name strings, left-to-right as read on the
               physical resistor (most-significant digit first).

    Returns:
        ResistorResult dataclass with decoded value and metadata.

    Raises:
        ValueError: If band count is not 4 or 5.
    """
    n = len(bands)
    if n == 4:
        return decode_4_band(bands)
    elif n in (5, 6):
        return decode_5_band(bands)
    else:
        raise ValueError(
            f"Unsupported band count {n}. Only 4-band and 5-band resistors are supported."
        )

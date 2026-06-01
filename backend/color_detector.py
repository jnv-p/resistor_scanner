"""
color_detector.py
-----------------
Computer-vision pipeline for resistor band detection.

Pipeline stages
───────────────
1. Pre-processing   – normalise exposure via CLAHE, denoise
2. Segmentation     – isolate resistor body from background using
                      GrabCut seeded by edge-based bounding-box
3. Orientation      – rotate image so the resistor lies horizontally
                      via PCA on the foreground mask
4. Profile sampling – collapse the body ROI to a 1-D median color strip
5. Band detection   – find band positions via 1-D peak analysis on
                      saturation / value gradients
6. Color mapping    – classify each band center pixel against HSV LUTs
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np


# ---------------------------------------------------------------------------
# HSV color thresholds  (hue in [0,179], sat/val in [0,255])
# ---------------------------------------------------------------------------
# Each entry:  name → [(h_lo, s_lo, v_lo), (h_hi, s_hi, v_hi), ...]
# Multiple ranges handle hue wrap-around (red) and ambiguous colours.

HSV_RANGES: dict[str, list[tuple[tuple[int, int, int], tuple[int, int, int]]]] = {
    "black":  [((  0,   0,   0), ( 179,  255,  60))],
    "white":  [((  0,   0, 190), ( 179,   40, 255))],
    "grey":   [((  0,   0,  61), ( 179,   40, 189))],
    "brown":  [(( 10,  60,  40), (  20, 255, 160))],
    "red":    [(( 0,  120,  50), (  10, 255, 255)),
               ((165, 120,  50), ( 179, 255, 255))],
    "orange": [(( 11, 150,  80), (  20, 255, 255))],
    "yellow": [(( 21, 100,  80), (  35, 255, 255))],
    "green":  [(( 36,  50,  40), (  85, 255, 200))],
    "blue":   [(( 86,  50,  40), ( 130, 255, 200))],
    "violet": [((131,  50,  40), ( 160, 255, 200))],
    "gold":   [(( 18,  80,  80), (  26, 200, 220))],
    "silver": [((  0,   0, 140), ( 179,  40, 200))],
}

# Scoring weight per channel (h, s, v) – hue matters most.
_CHANNEL_WEIGHTS = np.array([0.6, 0.25, 0.15], dtype=np.float32)


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class DetectionResult:
    """Output of the full CV pipeline."""
    colors: list[str]
    band_count: int
    confidence_scores: list[float]
    profile_image: Optional[np.ndarray] = field(default=None, repr=False)
    debug_info: dict = field(default_factory=dict)
    is_valid: bool = True
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "colors": self.colors,
            "band_count": self.band_count,
            "confidence_scores": [round(c, 3) for c in self.confidence_scores],
            "is_valid": self.is_valid,
            "error": self.error,
            "debug_info": self.debug_info,
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _clahe_equalise(bgr: np.ndarray) -> np.ndarray:
    """Apply CLAHE to the L channel of LAB for adaptive contrast."""
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    lab[:, :, 0] = clahe.apply(lab[:, :, 0])
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)


def _denoise(bgr: np.ndarray) -> np.ndarray:
    return cv2.fastNlMeansDenoisingColored(bgr, None, 7, 7, 7, 21)


def _grabcut_mask(bgr: np.ndarray) -> np.ndarray:
    """
    Return binary foreground mask via GrabCut.
    Seeds the rect from a central 70% crop to exclude common border backgrounds.
    """
    h, w = bgr.shape[:2]
    margin_x, margin_y = int(w * 0.10), int(h * 0.10)
    rect = (margin_x, margin_y, w - 2 * margin_x, h - 2 * margin_y)

    mask = np.zeros((h, w), np.uint8)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)

    try:
        cv2.grabCut(bgr, mask, rect, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        # Fallback: use centre rectangle directly
        mask[:] = cv2.GC_PR_BGD
        mask[margin_y: h - margin_y, margin_x: w - margin_x] = cv2.GC_PR_FGD

    fg_mask = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)

    # Morphological clean-up
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel, iterations=1)

    return fg_mask


def _orient_horizontal(bgr: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Rotate image + mask so the resistor major axis is horizontal.
    Uses PCA on foreground pixel coordinates.
    """
    coords = np.column_stack(np.where(mask > 0)).astype(np.float32)  # (N,2) [row,col]
    if len(coords) < 20:
        return bgr, mask

    mean, eigvec = cv2.PCACompute(coords, mean=None)
    angle_rad = np.arctan2(eigvec[0, 0], eigvec[0, 1])  # principal axis angle
    angle_deg = np.degrees(angle_rad)

    # Only rotate if meaningfully tilted (>5°)
    if abs(angle_deg) < 5 or abs(angle_deg - 90) < 5:
        return bgr, mask

    h, w = bgr.shape[:2]
    cx, cy = w / 2, h / 2
    M = cv2.getRotationMatrix2D((cx, cy), angle_deg, 1.0)

    rotated_bgr = cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_CUBIC,
                                  borderMode=cv2.BORDER_REFLECT_101)
    rotated_mask = cv2.warpAffine(mask, M, (w, h), flags=cv2.INTER_NEAREST)
    return rotated_bgr, rotated_mask


def _extract_body_roi(bgr: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray, tuple]:
    """Crop tightly to foreground bounding box; return cropped bgr, mask, and bbox."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise RuntimeError("No foreground contour found after segmentation.")

    largest = max(contours, key=cv2.contourArea)
    x, y, w, h = cv2.boundingRect(largest)

    # Small padding
    pad = 4
    x1 = max(x - pad, 0)
    y1 = max(y - pad, 0)
    x2 = min(x + w + pad, bgr.shape[1])
    y2 = min(y + h + pad, bgr.shape[0])

    return bgr[y1:y2, x1:x2], mask[y1:y2, x1:x2], (x1, y1, x2, y2)


def _build_1d_profile(bgr_roi: np.ndarray, mask_roi: np.ndarray) -> np.ndarray:
    """
    Collapse ROI → 1-D array of HSV values along the x-axis (horizontal profile).

    For each column we take the median of all unmasked pixels, giving a
    (W, 3) HSV strip that is robust to specular highlights and shadowing.
    """
    hsv_roi = cv2.cvtColor(bgr_roi, cv2.COLOR_BGR2HSV).astype(np.float32)
    h, w = mask_roi.shape
    profile = np.zeros((w, 3), dtype=np.float32)

    for col in range(w):
        col_mask = mask_roi[:, col] > 0
        if col_mask.any():
            profile[col] = np.median(hsv_roi[:, col][col_mask], axis=0)
        else:
            profile[col] = profile[col - 1] if col > 0 else np.array([0, 0, 0])

    return profile  # shape (W, 3)  H, S, V


def _smooth_profile(profile: np.ndarray, kernel: int = 5) -> np.ndarray:
    """Gaussian smooth each channel independently."""
    out = np.empty_like(profile)
    for c in range(3):
        out[:, c] = np.convolve(profile[:, c], np.ones(kernel) / kernel, mode="same")
    return out


def _find_band_positions(profile: np.ndarray, expected_bands: int) -> list[int]:
    """
    Identify band center x-positions by detecting saturation peaks.

    Strategy:
    - Saturation channel typically spikes at each coloured band.
    - We also look at value-gradient for dark (black/brown) bands.
    - Non-maximum suppression with a minimum separation enforces
      one peak per band.
    """
    w = len(profile)
    sat = profile[:, 1].copy()
    val = profile[:, 2].copy()

    # Exclude body-end margins (first/last 10%)
    margin = max(3, int(w * 0.10))
    sat[:margin] = 0
    sat[w - margin:] = 0

    # Composite score: saturation + inverted dark-value cue
    dark_cue = np.clip(255 - val, 0, 255)
    score = 0.7 * sat + 0.3 * dark_cue

    min_sep = max(5, w // (expected_bands * 3))

    peaks: list[int] = []
    remaining = score.copy()

    for _ in range(expected_bands):
        idx = int(np.argmax(remaining))
        if remaining[idx] < 5:      # no more significant peaks
            break
        peaks.append(idx)
        lo = max(0, idx - min_sep)
        hi = min(w, idx + min_sep + 1)
        remaining[lo:hi] = 0

    peaks.sort()
    return peaks


# ---------------------------------------------------------------------------
# Color classification
# ---------------------------------------------------------------------------

def _pixel_color_distance(hsv_pixel: np.ndarray, name: str) -> float:
    """
    Compute a normalised [0,1] distance score between a pixel and a named color.
    Lower = closer match.  Returns 0.0 for perfect match.
    """
    h, s, v = float(hsv_pixel[0]), float(hsv_pixel[1]), float(hsv_pixel[2])
    ranges = HSV_RANGES[name]
    best = 1.0

    for (lo, hi) in ranges:
        # Normalise to [0,1]
        h_lo, s_lo, v_lo = lo[0] / 179, lo[1] / 255, lo[2] / 255
        h_hi, s_hi, v_hi = hi[0] / 179, hi[1] / 255, hi[2] / 255
        hp, sp, vp = h / 179, s / 255, v / 255

        dh = max(0.0, max(h_lo - hp, hp - h_hi))
        ds = max(0.0, max(s_lo - sp, sp - s_hi))
        dv = max(0.0, max(v_lo - vp, vp - v_hi))

        dist = float(np.dot(np.array([dh, ds, dv]), _CHANNEL_WEIGHTS))
        best = min(best, dist)

    return best


def classify_color(hsv_pixel: np.ndarray) -> tuple[str, float]:
    """
    Map a single HSV pixel to the closest EIA resistor color.

    Returns:
        (color_name, confidence)  where confidence ∈ [0, 1].
    """
    scores = {name: _pixel_color_distance(hsv_pixel, name) for name in HSV_RANGES}
    best_name = min(scores, key=scores.__getitem__)
    best_dist = scores[best_name]

    # Convert distance to confidence: confidence = 1 - distance (clamped)
    confidence = float(np.clip(1.0 - best_dist * 4, 0.0, 1.0))
    return best_name, confidence


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def detect_bands(
    image_bytes: bytes,
    expected_bands: int = 4,
    debug: bool = False,
) -> DetectionResult:
    """
    Full CV pipeline: bytes → DetectionResult.

    Args:
        image_bytes:    Raw image file bytes (JPEG / PNG / BMP / …).
        expected_bands: Expected number of color bands (4 or 5).
        debug:          If True, include intermediate arrays in result.

    Returns:
        DetectionResult with detected color names and confidence scores.
    """
    # ── 1. Decode ──────────────────────────────────────────────────────────
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        return DetectionResult(
            colors=[], band_count=0, confidence_scores=[],
            is_valid=False, error="Could not decode image. Unsupported format or corrupt file.",
        )

    # Resize to a reasonable working size (max 800 px on longest side)
    max_dim = 800
    h, w = bgr.shape[:2]
    if max(h, w) > max_dim:
        scale = max_dim / max(h, w)
        bgr = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    # ── 2. Pre-process ─────────────────────────────────────────────────────
    bgr = _clahe_equalise(bgr)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        bgr = _denoise(bgr)

    # ── 3. Segment ─────────────────────────────────────────────────────────
    fg_mask = _grabcut_mask(bgr)

    # ── 4. Orient horizontally ─────────────────────────────────────────────
    bgr, fg_mask = _orient_horizontal(bgr, fg_mask)

    # ── 5. Crop to body ROI ────────────────────────────────────────────────
    try:
        bgr_roi, mask_roi, bbox = _extract_body_roi(bgr, fg_mask)
    except RuntimeError as exc:
        return DetectionResult(
            colors=[], band_count=0, confidence_scores=[],
            is_valid=False, error=str(exc),
        )

    # Ensure the ROI is wider than tall (landscape orientation)
    rh, rw = bgr_roi.shape[:2]
    if rh > rw:
        bgr_roi = cv2.rotate(bgr_roi, cv2.ROTATE_90_CLOCKWISE)
        mask_roi = cv2.rotate(mask_roi, cv2.ROTATE_90_CLOCKWISE)

    # ── 6. Build 1-D color profile ─────────────────────────────────────────
    profile = _build_1d_profile(bgr_roi, mask_roi)
    smooth  = _smooth_profile(profile)

    # ── 7. Find band positions ─────────────────────────────────────────────
    positions = _find_band_positions(smooth, expected_bands)

    if len(positions) < expected_bands:
        # Fallback: evenly space across the central 80% of the strip
        total_w = smooth.shape[0]
        start  = int(total_w * 0.10)
        end    = int(total_w * 0.90)
        positions = np.linspace(start, end, expected_bands, dtype=int).tolist()

    # ── 8. Classify each band ──────────────────────────────────────────────
    colors: list[str] = []
    confidences: list[float] = []

    # Sample a small window (±3 px) around each detected position
    HALF_WIN = 3
    for pos in positions[:expected_bands]:
        lo = max(0, pos - HALF_WIN)
        hi = min(smooth.shape[0], pos + HALF_WIN + 1)
        median_hsv = np.median(smooth[lo:hi], axis=0)
        color, conf = classify_color(median_hsv.astype(np.uint8))
        colors.append(color)
        confidences.append(conf)

    debug_info: dict = {}
    if debug:
        debug_info = {
            "bbox": bbox,
            "band_positions": positions[:expected_bands],
            "profile_shape": list(smooth.shape),
        }

    # Build a tiny profile visualisation (returned for optional display)
    profile_vis = _render_profile_strip(smooth, positions[:expected_bands])

    return DetectionResult(
        colors=colors,
        band_count=len(colors),
        confidence_scores=confidences,
        profile_image=profile_vis,
        debug_info=debug_info,
        is_valid=True,
    )


def _render_profile_strip(profile: np.ndarray, positions: list[int]) -> np.ndarray:
    """
    Render a visual BGR strip (60 px tall) showing the colour profile
    and detected band positions.  For debugging / response preview.
    """
    w = profile.shape[0]
    strip = np.zeros((60, w, 3), dtype=np.uint8)

    # Fill each column with the corresponding HSV→BGR color
    hsv_strip = profile.astype(np.uint8).reshape(1, w, 3)
    bgr_strip = cv2.cvtColor(hsv_strip, cv2.COLOR_HSV2BGR)
    strip[:, :] = bgr_strip[0]

    # Draw white tick marks at detected band positions
    for pos in positions:
        cv2.line(strip, (pos, 0), (pos, 59), (255, 255, 255), 2)

    return strip

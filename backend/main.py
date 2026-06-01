"""
main.py
-------
FastAPI backend — Resistor Color Scanner.

Endpoint summary
────────────────
POST /api/scan          Multipart image upload → decoded resistance
POST /api/scan/manual   JSON colour list → decoded resistance (no CV)
GET  /api/health        Liveness probe
GET  /api/colors        Supported EIA colour names + roles
"""

from __future__ import annotations

import base64
import logging
import os
import time
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from color_detector import detect_bands
from resistance_calculator import (
    COLOR_DIGIT,
    COLOR_MULTIPLIER,
    COLOR_TOLERANCE,
    calculate_resistance,
)

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s – %(message)s",
)
log = logging.getLogger("resistor_scanner")


# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Resistor Scanner API starting up …")
    yield
    log.info("Resistor Scanner API shutting down.")


# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Resistor Color Scanner API",
    description=(
        "Upload an image of a through-hole resistor and receive its resistance "
        "value decoded from EIA colour bands using OpenCV and NumPy."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# ── CORS ──────────────────────────────────────────────────────────────────────
# Vite dev server runs on 5173 by default.
# Override in production via env-var:
#   CORS_ORIGINS="https://myapp.com" uvicorn main:app
_env_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]

ALLOWED_ORIGINS: list[str] = [
    "http://localhost:5173",    # Vite dev (primary)
    "http://127.0.0.1:5173",
    "http://localhost:3000",    # CRA fallback
    "http://127.0.0.1:3000",
    *_env_origins,
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=r"https?://localhost:\d+",   # any other local dev port
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "X-Request-ID"],
    expose_headers=["X-Processing-Time-Ms"],
    max_age=600,
)


# ── Unified error taxonomy ────────────────────────────────────────────────────
# Every error sent to the UI carries:
#   error_code  – machine-readable constant the frontend switch-cases on
#   detail      – one sentence shown directly as the error message
#   hint        – actionable tip shown as smaller sub-text
# ─────────────────────────────────────────────────────────────────────────────

class ScanError(Exception):
    """Raised anywhere in the request lifecycle with a typed, UI-ready payload."""

    # Error code constants
    DECODE_FAILED       = "DECODE_FAILED"
    FILE_EMPTY          = "FILE_EMPTY"
    FILE_TOO_LARGE      = "FILE_TOO_LARGE"
    UNSUPPORTED_FORMAT  = "UNSUPPORTED_FORMAT"
    RESISTOR_NOT_FOUND  = "RESISTOR_NOT_FOUND"
    BAND_COUNT_MISMATCH = "BAND_COUNT_MISMATCH"
    CALCULATION_FAILED  = "CALCULATION_FAILED"
    PIPELINE_ERROR      = "PIPELINE_ERROR"

    # (detail, hint) copy for each code
    _COPY: dict[str, tuple[str, str]] = {
        DECODE_FAILED:       ("Could not read the image file.",
                              "Ensure the file is a valid JPEG, PNG, WebP, BMP, or TIFF."),
        FILE_EMPTY:          ("The uploaded file is empty.",
                              "Please capture or choose a non-empty image."),
        FILE_TOO_LARGE:      ("Image exceeds the 10 MB size limit.",
                              "Reduce image resolution or use a lower-quality export."),
        UNSUPPORTED_FORMAT:  ("Unsupported image format.",
                              "Accepted formats: JPEG, PNG, WebP, BMP, TIFF."),
        RESISTOR_NOT_FOUND:  ("No resistor body detected in the image.",
                              "Place the resistor on a plain, contrasting background and retry."),
        BAND_COUNT_MISMATCH: ("Could not isolate the expected number of colour bands.",
                              "Try better lighting, or toggle between 4-band and 5-band mode."),
        CALCULATION_FAILED:  ("One or more detected colours are not valid EIA band colours.",
                              "Low-confidence bands are highlighted — try a sharper, better-lit photo."),
        PIPELINE_ERROR:      ("An internal processing error occurred.",
                              "Please try again. If this persists, check the server logs."),
    }

    def __init__(self, code: str, extra: str = "") -> None:
        self.code = code
        detail, hint = self._COPY.get(code, ("Unknown error.", ""))
        self.detail = f"{detail} {extra}".strip()
        self.hint   = hint
        super().__init__(self.detail)

    def to_response(self, http_status: int) -> JSONResponse:
        return JSONResponse(
            status_code=http_status,
            content={
                "success":    False,
                "error_code": self.code,
                "detail":     self.detail,
                "hint":       self.hint,
            },
        )


_SCAN_ERROR_STATUS: dict[str, int] = {
    ScanError.FILE_EMPTY:          400,
    ScanError.UNSUPPORTED_FORMAT:  415,
    ScanError.FILE_TOO_LARGE:      413,
    ScanError.DECODE_FAILED:       422,
    ScanError.RESISTOR_NOT_FOUND:  422,
    ScanError.BAND_COUNT_MISMATCH: 422,
    ScanError.CALCULATION_FAILED:  422,
    ScanError.PIPELINE_ERROR:      500,
}


# ── Exception handlers ────────────────────────────────────────────────────────

@app.exception_handler(ScanError)
async def _scan_error_handler(request, exc: ScanError) -> JSONResponse:
    http_status = _SCAN_ERROR_STATUS.get(exc.code, 422)
    log.warning("ScanError [%s] %s", exc.code, exc.detail)
    return exc.to_response(http_status)


@app.exception_handler(HTTPException)
async def _http_exception_handler(request, exc: HTTPException) -> JSONResponse:
    """Normalise FastAPI's built-in HTTPException into the shared error shape."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success":    False,
            "error_code": "HTTP_ERROR",
            "detail":     exc.detail,
            "hint":       "",
        },
    )


@app.exception_handler(Exception)
async def _generic_exception_handler(request, exc: Exception) -> JSONResponse:
    log.exception("Unhandled exception: %s", exc)
    return ScanError(ScanError.PIPELINE_ERROR).to_response(500)


# ── Pydantic models ───────────────────────────────────────────────────────────

class BandInfo(BaseModel):
    color:      str
    confidence: float = Field(..., ge=0.0, le=1.0)


class ScanResponse(BaseModel):
    success:             bool
    resistance_ohms:     float
    formatted_value:     str
    tolerance:           str
    tcr:                 str | None
    bands:               list[BandInfo]
    band_count:          int
    processing_time_ms:  float
    profile_image_b64:   str | None = None
    warnings:            list[str]  = []


class HealthResponse(BaseModel):
    status:  str
    version: str


class ColorInfo(BaseModel):
    name:            str
    is_digit:        bool
    is_multiplier:   bool
    is_tolerance:    bool
    tolerance_value: str | None


class ManualScanRequest(BaseModel):
    colors: list[str] = Field(
        ...,
        min_length=4,
        max_length=6,
        examples=[["brown", "black", "red", "gold"]],
        description="EIA colour names, left-to-right, most-significant first.",
    )


# ── Constants ─────────────────────────────────────────────────────────────────

ALLOWED_CONTENT_TYPES = {
    "image/jpeg", "image/jpg", "image/png",
    "image/bmp",  "image/webp", "image/tiff",
}
MAX_FILE_BYTES = 10 * 1024 * 1024   # 10 MB


# ── Helpers ───────────────────────────────────────────────────────────────────

def _encode_strip(strip) -> str | None:
    """Encode a BGR ndarray to a base64 PNG string (for debug mode)."""
    if strip is None:
        return None
    try:
        import cv2
        ok, buf = cv2.imencode(".png", strip)
        if ok:
            return base64.b64encode(buf.tobytes()).decode()
    except Exception:
        pass
    return None


def _build_warnings(colors: list[str], confidences: list[float]) -> list[str]:
    msgs: list[str] = []
    low = [f"band {i+1} ({c})" for i, (c, s) in enumerate(zip(colors, confidences)) if s < 0.40]
    if low:
        msgs.append(
            f"Low confidence on {', '.join(low)}. "
            "Better lighting or a cleaner background will improve accuracy."
        )
    if len(set(colors)) == 1:
        msgs.append(
            "All bands resolved to the same colour — the resistor body may not have been "
            "isolated correctly. Try a plain white or dark background."
        )
    return msgs


def _cv_error_to_scan_error(detection_error: str) -> ScanError:
    """Map a free-text CV pipeline error to the most specific ScanError code."""
    err = detection_error.lower()
    if any(k in err for k in ("contour", "foreground", "segment", "grabcut")):
        return ScanError(ScanError.RESISTOR_NOT_FOUND)
    if any(k in err for k in ("band", "peak", "profile")):
        return ScanError(ScanError.BAND_COUNT_MISMATCH)
    if any(k in err for k in ("decode", "format", "imdecode")):
        return ScanError(ScanError.DECODE_FAILED)
    return ScanError(ScanError.PIPELINE_ERROR, detection_error)


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/api/health", response_model=HealthResponse, tags=["meta"])
async def health_check():
    """Liveness probe."""
    return HealthResponse(status="ok", version=app.version)


@app.get("/api/colors", response_model=list[ColorInfo], tags=["meta"])
async def list_colors():
    """Return all supported EIA colour names and their band roles."""
    all_names = set(COLOR_DIGIT) | set(COLOR_MULTIPLIER) | set(COLOR_TOLERANCE)
    return [
        ColorInfo(
            name=c,
            is_digit=c in COLOR_DIGIT,
            is_multiplier=c in COLOR_MULTIPLIER,
            is_tolerance=c in COLOR_TOLERANCE,
            tolerance_value=COLOR_TOLERANCE.get(c),
        )
        for c in sorted(all_names)
    ]


@app.post(
    "/api/scan",
    response_model=ScanResponse,
    status_code=status.HTTP_200_OK,
    tags=["scanner"],
    summary="Scan a resistor image and decode its resistance value",
)
async def scan_resistor(
    file:  UploadFile = File(...,          description="JPEG/PNG/WebP image of the resistor"),
    bands: int        = Form(default=4, ge=4, le=5, description="Expected band count (4 or 5)"),
    debug: bool       = Form(default=False,description="Return band positions and HSV profile strip"),
) -> JSONResponse:
    """
    Upload a resistor photo and receive the decoded resistance value.

    All errors are returned as JSON with the shape:
        { success, error_code, detail, hint }

    On success:
        { success, resistance_ohms, formatted_value, tolerance, tcr,
          bands[{color, confidence}], band_count, processing_time_ms,
          warnings[], profile_image_b64? }
    """
    t0 = time.perf_counter()

    # ── Content-type validation ────────────────────────────────────────────
    ct = (file.content_type or "").lower().replace("image/jpg", "image/jpeg")
    if ct not in ALLOWED_CONTENT_TYPES:
        raise ScanError(ScanError.UNSUPPORTED_FORMAT, f"(got '{ct}')")

    # ── Read + size guard ──────────────────────────────────────────────────
    image_bytes = await file.read()
    if not image_bytes:
        raise ScanError(ScanError.FILE_EMPTY)
    if len(image_bytes) > MAX_FILE_BYTES:
        raise ScanError(ScanError.FILE_TOO_LARGE, f"({len(image_bytes) // 1024} KB)")

    log.info("scan_resistor: %s  %d B  %d-band", file.filename, len(image_bytes), bands)

    # ── CV pipeline ────────────────────────────────────────────────────────
    try:
        detection = detect_bands(image_bytes, expected_bands=bands, debug=debug)
    except Exception as exc:
        log.exception("CV pipeline raised unexpectedly")
        raise ScanError(ScanError.PIPELINE_ERROR, str(exc)) from exc

    if not detection.is_valid:
        raise _cv_error_to_scan_error(detection.error or "unknown CV failure")

    # ── Resistance calculation ─────────────────────────────────────────────
    try:
        result = calculate_resistance(detection.colors)
    except ValueError as exc:
        raise ScanError(ScanError.CALCULATION_FAILED, str(exc)) from exc

    if not result.is_valid:
        raise ScanError(ScanError.CALCULATION_FAILED, result.error or "")

    # ── Build response ─────────────────────────────────────────────────────
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    log.info("scan_resistor OK: %s %s  %.0f ms", result.formatted_value, result.tolerance, elapsed_ms)

    body = ScanResponse(
        success=True,
        resistance_ohms=result.resistance_ohms,
        formatted_value=result.formatted_value,
        tolerance=result.tolerance,
        tcr=result.tcr,
        bands=[BandInfo(color=c, confidence=s)
               for c, s in zip(detection.colors, detection.confidence_scores)],
        band_count=result.band_count,
        processing_time_ms=elapsed_ms,
        profile_image_b64=_encode_strip(detection.profile_image) if debug else None,
        warnings=_build_warnings(detection.colors, detection.confidence_scores),
    )

    return JSONResponse(
        content=body.model_dump(),
        headers={"X-Processing-Time-Ms": str(elapsed_ms)},
    )


@app.post(
    "/api/scan/manual",
    response_model=ScanResponse,
    tags=["scanner"],
    summary="Decode resistance from manually supplied colour names (no image needed)",
)
async def manual_scan(body: ManualScanRequest) -> ScanResponse:
    """Bypass CV — useful for unit-testing the calculator independently."""
    t0 = time.perf_counter()
    try:
        result = calculate_resistance(body.colors)
    except ValueError as exc:
        raise ScanError(ScanError.CALCULATION_FAILED, str(exc)) from exc

    if not result.is_valid:
        raise ScanError(ScanError.CALCULATION_FAILED, result.error or "")

    return ScanResponse(
        success=True,
        resistance_ohms=result.resistance_ohms,
        formatted_value=result.formatted_value,
        tolerance=result.tolerance,
        tcr=result.tcr,
        bands=[BandInfo(color=c, confidence=1.0) for c in body.colors],
        band_count=result.band_count,
        processing_time_ms=round((time.perf_counter() - t0) * 1000, 2),
        warnings=[],
    )


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )

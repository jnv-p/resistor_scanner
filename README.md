# Resistor Color Scanner

A full-stack engineering portfolio project that decodes resistor values from photos.
Snap a picture of any 4-band or 5-band resistor — the system identifies each colour
band using OpenCV + NumPy and returns the decoded EIA resistance value in real time.

```
┌─────────────────────┐        POST /api/scan        ┌──────────────────────┐
│   React + Vite      │  ──── FormData (image) ────▶  │   FastAPI + OpenCV   │
│   Navy/neon UI      │  ◀── JSON { value, bands } ── │   CV + EIA decoder   │
│   localhost:5173    │                               │   localhost:8000     │
└─────────────────────┘                               └──────────────────────┘
```

---

## Project structure

```
resistor-scanner/
│
├── backend/                         # Python — FastAPI + OpenCV
│   ├── main.py                      # FastAPI app, CORS, error taxonomy, routes
│   ├── color_detector.py            # 10-stage OpenCV pipeline
│   ├── resistance_calculator.py     # Pure EIA colour-code decoder
│   ├── tests.py                     # pytest unit tests
│   ├── requirements.txt             # Python dependencies
│   ├── .env.example                 # Environment variable template
│   └── .gitignore
│
└── frontend/                        # JavaScript — React + Vite
    ├── index.html                   # HTML shell (Vite entry)
    ├── vite.config.js               # Vite config + /api proxy
    ├── package.json                 # Node dependencies
    ├── tailwind.config.js           # Tailwind setup
    ├── postcss.config.js            # PostCSS (required by Tailwind)
    ├── .env                         # VITE_API_URL=http://localhost:8000
    ├── .env.example                 # Template
    ├── .gitignore
    └── src/
        ├── main.jsx                 # React root — mounts <ResistorScanner />
        ├── index.css                # Global reset + base styles
        └── ResistorScanner.jsx      # Full scanner UI component
```

---

## Quick start

### 1 — Backend

```bash
cd backend
pip install -r requirements.txt
python main.py
# Server: http://localhost:8000
# Swagger: http://localhost:8000/docs
```

### 2 — Frontend (separate terminal)

```bash
cd frontend
npm install
npm run dev
# App: http://localhost:5173
```

Open **http://localhost:5173** in your browser. That's it.

---

## How the CV pipeline works

```
Image bytes (JPEG / PNG / WebP)
   │
   ▼  ① Decode + resize to max 800 px
   ▼  ② CLAHE equalisation  →  handles uneven lighting
   ▼  ③ NL-Means denoising  →  reduces sensor noise
   ▼  ④ GrabCut segmentation  →  isolates resistor body from background
   ▼  ⑤ PCA orientation  →  rotates resistor to horizontal
   ▼  ⑥ Bounding-box crop
   ▼  ⑦ Per-column HSV median  →  1-D colour profile strip
   ▼  ⑧ Gaussian smoothing
   ▼  ⑨ Saturation-peak detection  →  band x-positions
   ▼  ⑩ HSV range matching  →  colour name + confidence score
```

---

## API reference

### `POST /api/scan`
Upload a resistor photo.

| Field   | Type   | Default | Description                  |
|---------|--------|---------|------------------------------|
| `file`  | file   | —       | JPEG / PNG image (max 10 MB) |
| `bands` | int    | `4`     | Band count: 4 or 5           |
| `debug` | bool   | `false` | Return HSV profile strip     |

**Success response:**
```json
{
  "success": true,
  "resistance_ohms": 4700.0,
  "formatted_value": "4.7 kΩ",
  "tolerance": "±5%",
  "tcr": null,
  "bands": [
    { "color": "yellow", "confidence": 0.92 },
    { "color": "violet", "confidence": 0.88 },
    { "color": "red",    "confidence": 0.91 },
    { "color": "gold",   "confidence": 0.85 }
  ],
  "band_count": 4,
  "processing_time_ms": 214.3,
  "warnings": []
}
```

**Error response (all errors share this shape):**
```json
{
  "success": false,
  "error_code": "RESISTOR_NOT_FOUND",
  "detail": "No resistor body detected in the image.",
  "hint": "Place the resistor on a plain, contrasting background and retry."
}
```

**Error codes:**

| Code                  | HTTP | Cause                                  |
|-----------------------|------|----------------------------------------|
| `FILE_EMPTY`          | 400  | Zero-byte upload                       |
| `UNSUPPORTED_FORMAT`  | 415  | Not JPEG/PNG/WebP/BMP/TIFF             |
| `FILE_TOO_LARGE`      | 413  | Exceeds 10 MB                          |
| `DECODE_FAILED`       | 422  | OpenCV can't read the image            |
| `RESISTOR_NOT_FOUND`  | 422  | GrabCut found no foreground body       |
| `BAND_COUNT_MISMATCH` | 422  | Peak detector found too few bands      |
| `CALCULATION_FAILED`  | 422  | Detected colour not a valid EIA code   |
| `PIPELINE_ERROR`      | 500  | Unexpected internal error              |

### `POST /api/scan/manual`
Decode from colour names — no image needed (useful for testing).

```bash
curl -X POST http://localhost:8000/api/scan/manual \
  -H "Content-Type: application/json" \
  -d '{"colors": ["brown","black","red","gold"]}'
```

### `GET /api/health`
Returns `{"status": "ok"}`.

### `GET /api/colors`
Returns all supported EIA colour names and their band roles.

---

## Photography tips for best accuracy

- Use a **plain white or dark background** — GrabCut needs contrast
- Ensure **even, diffused lighting** — avoid harsh shadows or direct sun
- Fill the frame with the resistor — it should occupy at least 30% of the image
- Keep the resistor **roughly horizontal** — PCA corrects ≤45° tilt
- Minimum **640 × 480 px** resolution

---

## Running tests

```bash
cd backend
pip install pytest httpx
pytest tests.py -v
```

---

## Production deployment

**Backend** — set `CORS_ORIGINS` to your frontend domain:

```bash
CORS_ORIGINS=https://yourapp.com uvicorn main:app --host 0.0.0.0 --port 8000
```

**Frontend** — update `.env` and build:

```bash
echo "VITE_API_URL=https://api.yourapp.com" > .env
npm run build
# Serve the dist/ folder with Nginx / Vercel / Netlify
```

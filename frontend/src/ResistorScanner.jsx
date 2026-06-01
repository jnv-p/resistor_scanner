/**
 * ResistorScanner.jsx
 * -------------------
 * Navy + neon engineering scanner UI.
 * Talks to FastAPI backend at VITE_API_URL (defaults to http://localhost:8000).
 *
 * FormData shape sent to POST /api/scan:
 *   file   – Blob (JPEG from canvas capture, or raw file from <input>)
 *   bands  – "4" | "5"
 *   debug  – "false"
 */

import { useState, useRef, useCallback, useEffect } from "react";

// ─── Config ────────────────────────────────────────────────────────────────
const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

// ─── EIA colour → CSS values ───────────────────────────────────────────────
const BAND_CSS = {
  black:  { bg: "#1a1a1a", border: "#555",    text: "#fff" },
  brown:  { bg: "#7B3F00", border: "#a05a2c", text: "#fff" },
  red:    { bg: "#cc0000", border: "#ff4444", text: "#fff" },
  orange: { bg: "#e65c00", border: "#ff8533", text: "#fff" },
  yellow: { bg: "#cca300", border: "#ffcc00", text: "#111" },
  green:  { bg: "#1a7a1a", border: "#33cc33", text: "#fff" },
  blue:   { bg: "#003399", border: "#3366ff", text: "#fff" },
  violet: { bg: "#5c0099", border: "#9933ff", text: "#fff" },
  grey:   { bg: "#555555", border: "#888888", text: "#fff" },
  white:  { bg: "#dddddd", border: "#ffffff", text: "#111" },
  gold:   { bg: "#7a6000", border: "#d4af37", text: "#fff" },
  silver: { bg: "#5a5a5a", border: "#aaaaaa", text: "#fff" },
};

// ─── Error-code → user copy (mirrors backend ScanError._COPY) ──────────────
const ERROR_COPY = {
  RESISTOR_NOT_FOUND:  { icon: "◎", colour: "#f87171" },
  BAND_COUNT_MISMATCH: { icon: "≋", colour: "#fbbf24" },
  CALCULATION_FAILED:  { icon: "⊘", colour: "#fbbf24" },
  DECODE_FAILED:       { icon: "⊗", colour: "#f87171" },
  FILE_EMPTY:          { icon: "⊗", colour: "#f87171" },
  FILE_TOO_LARGE:      { icon: "⊗", colour: "#f87171" },
  UNSUPPORTED_FORMAT:  { icon: "⊗", colour: "#f87171" },
  PIPELINE_ERROR:      { icon: "⚡", colour: "#f87171" },
  NETWORK_ERROR:       { icon: "⚡", colour: "#f87171" },
};

// ─── Helpers ──────────────────────────────────────────────────────────────

/**
 * Core fetch wrapper.
 * Always resolves — never throws — returning either
 *   { ok: true,  data }
 *   { ok: false, error_code, detail, hint }
 */
async function scanImage(blob, bandCount) {
  const fd = new FormData();
  fd.append("file",  blob, "scan.jpg");   // filename triggers JPEG content-type
  fd.append("bands", String(bandCount));
  fd.append("debug", "false");

  let response;
  try {
    response = await fetch(`${API_BASE}/api/scan`, {
      method: "POST",
      body:   fd,
      // Do NOT set Content-Type — the browser sets multipart/form-data + boundary
    });
  } catch (networkErr) {
    // fetch() itself failed (offline, CORS preflight blocked, backend down)
    return {
      ok:         false,
      error_code: "NETWORK_ERROR",
      detail:     "Could not reach the scanner backend.",
      hint:       `Check that the API server is running on ${API_BASE}.`,
    };
  }

  let body;
  try {
    body = await response.json();
  } catch {
    return {
      ok:         false,
      error_code: "PIPELINE_ERROR",
      detail:     "Server returned a non-JSON response.",
      hint:       "Check the server logs for details.",
    };
  }

  if (!response.ok || body.success === false) {
    return {
      ok:         false,
      error_code: body.error_code ?? "PIPELINE_ERROR",
      detail:     body.detail    ?? "An unknown error occurred.",
      hint:       body.hint      ?? "",
    };
  }

  return { ok: true, data: body };
}

// ─── Sub-components ───────────────────────────────────────────────────────

function CornerBrackets() {
  const s = { position: "absolute", width: 14, height: 14, opacity: 0.55 };
  return (
    <>
      <div style={{ ...s, top: 8, left: 8,  borderTop:    "2px solid #22d3ee", borderLeft:  "2px solid #22d3ee" }} />
      <div style={{ ...s, top: 8, right: 8, borderTop:    "2px solid #22d3ee", borderRight: "2px solid #22d3ee" }} />
      <div style={{ ...s, bottom: 8, left: 8,  borderBottom: "2px solid #22d3ee", borderLeft:  "2px solid #22d3ee" }} />
      <div style={{ ...s, bottom: 8, right: 8, borderBottom: "2px solid #22d3ee", borderRight: "2px solid #22d3ee" }} />
    </>
  );
}

function ScanOverlay() {
  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden",
                  borderRadius: 14, pointerEvents: "none", zIndex: 10 }}>
      {/* sweeping scanline */}
      <div style={{
        position: "absolute", left: 0, right: 0, height: 2,
        background: "linear-gradient(90deg,transparent,#22d3ee,#34d399,#22d3ee,transparent)",
        boxShadow: "0 0 12px 4px rgba(34,211,238,.55)",
        animation: "scanline 1.6s ease-in-out infinite",
      }} />
      {/* CRT scanline texture */}
      <div style={{
        position: "absolute", inset: 0,
        background: "repeating-linear-gradient(0deg,transparent,transparent 3px,rgba(34,211,238,.018) 3px,rgba(34,211,238,.018) 4px)",
      }} />
    </div>
  );
}

function ConfBar({ value }) {
  const pct = Math.round(value * 100);
  const col = pct >= 80 ? "#34d399" : pct >= 55 ? "#fbbf24" : "#f87171";
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
      <div style={{ flex: 1, height: 3, background: "rgba(255,255,255,.07)", borderRadius: 2, overflow: "hidden" }}>
        <div style={{ width: `${pct}%`, height: "100%", background: col, borderRadius: 2, transition: "width .6s ease" }} />
      </div>
      <span style={{ fontSize: 10, color: col, minWidth: 28, fontFamily: "inherit" }}>{pct}%</span>
    </div>
  );
}

function BandTag({ band }) {
  const css = BAND_CSS[band.color] ?? BAND_CSS.grey;
  return (
    <div style={{ padding: "7px 8px", background: "rgba(255,255,255,.03)",
                  borderRadius: 7, border: `1px solid ${css.border}33`,
                  display: "flex", flexDirection: "column", gap: 4 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
        <div style={{ width: 11, height: 11, borderRadius: 2,
                      background: css.bg, border: `1.5px solid ${css.border}`, flexShrink: 0 }} />
        <span style={{ fontSize: 10, fontWeight: 500, color: "#e2e8f0",
                       textTransform: "capitalize" }}>{band.color}</span>
      </div>
      <ConfBar value={band.confidence} />
    </div>
  );
}

/** SVG resistor body with per-band coloured stripes. */
function ResistorSVG({ bands }) {
  if (!bands?.length) return null;
  const pos4 = [22, 35, 48, 68];
  const pos5 = [18, 28, 38, 52, 64];
  const pos  = bands.length >= 5 ? pos5 : pos4;
  return (
    <svg viewBox="0 0 100 28" xmlns="http://www.w3.org/2000/svg"
         style={{ width: "100%", maxWidth: 300, display: "block", margin: "0 auto" }}>
      <defs>
        <linearGradient id="bodyShade" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%"   stopColor="rgba(255,255,255,.18)" />
          <stop offset="55%"  stopColor="rgba(0,0,0,0)"         />
          <stop offset="100%" stopColor="rgba(0,0,0,.28)"        />
        </linearGradient>
      </defs>
      {/* lead wires */}
      <line x1="0"  y1="14" x2="12" y2="14" stroke="#22d3ee" strokeWidth="1.8" />
      <line x1="88" y1="14" x2="100" y2="14" stroke="#22d3ee" strokeWidth="1.8" />
      {/* body */}
      <rect x="12" y="6" width="76" height="16" rx="8" fill="#c8a96e" />
      <rect x="12" y="6" width="76" height="16" rx="8" fill="url(#bodyShade)" />
      {/* band stripes */}
      {bands.map((b, i) => {
        const css = BAND_CSS[b.color] ?? BAND_CSS.grey;
        return (
          <rect key={i} x={pos[i] - 3} y="6" width="6" height="16"
                fill={css.bg} stroke={css.border} strokeWidth=".5" rx="1" />
        );
      })}
    </svg>
  );
}

function ErrorPanel({ error_code, detail, hint, onDismiss }) {
  const meta = ERROR_COPY[error_code] ?? ERROR_COPY.PIPELINE_ERROR;
  return (
    <div style={{
      padding: "14px 16px", borderRadius: 12, marginTop: 14,
      background: "rgba(248,113,113,.07)", border: `1px solid ${meta.colour}44`,
      animation: "fadeUp .3s ease both",
    }}>
      <div style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
        <span style={{ fontSize: 18, color: meta.colour, lineHeight: 1, flexShrink: 0 }}>{meta.icon}</span>
        <div style={{ flex: 1 }}>
          <p style={{ margin: 0, fontSize: 13, color: meta.colour, fontWeight: 500 }}>{detail}</p>
          {hint && <p style={{ margin: "4px 0 0", fontSize: 11, color: "rgba(148,163,184,.65)", lineHeight: 1.5 }}>{hint}</p>}
        </div>
        <button onClick={onDismiss}
          style={{ background: "none", border: "none", color: "rgba(148,163,184,.5)",
                   cursor: "pointer", fontSize: 16, lineHeight: 1, padding: 0, flexShrink: 0 }}>✕</button>
      </div>
    </div>
  );
}

function ResultCard({ result }) {
  const [visible, setVisible] = useState(false);
  useEffect(() => { const t = setTimeout(() => setVisible(true), 60); return () => clearTimeout(t); }, []);

  return (
    <div style={{
      opacity: visible ? 1 : 0, transform: visible ? "translateY(0)" : "translateY(14px)",
      transition: "all .5s cubic-bezier(.16,1,.3,1)",
      background: "rgba(2,10,30,.97)", border: "1px solid rgba(34,211,238,.26)",
      borderRadius: 16, overflow: "hidden",
      boxShadow: "0 0 40px rgba(34,211,238,.07), inset 0 1px 0 rgba(34,211,238,.09)",
    }}>
      {/* header */}
      <div style={{ padding: "11px 16px", borderBottom: "1px solid rgba(34,211,238,.1)",
                    display: "flex", alignItems: "center", gap: 8 }}>
        <div style={{ width: 7, height: 7, borderRadius: "50%",
                      background: "#34d399", boxShadow: "0 0 8px #34d399" }} />
        <span style={{ fontSize: 10, letterSpacing: ".15em", color: "#22d3ee", textTransform: "uppercase" }}>
          Scan Complete
        </span>
        <span style={{ marginLeft: "auto", fontSize: 10, color: "rgba(148,163,184,.45)" }}>
          {result.processing_time_ms?.toFixed(0)} ms
        </span>
      </div>

      {/* value */}
      <div style={{ padding: "20px 18px 14px", textAlign: "center" }}>
        <div style={{ fontSize: 42, fontWeight: 700, color: "#22d3ee",
                      letterSpacing: "-.02em", lineHeight: 1.1 }}>
          {result.formatted_value}
        </div>
        <div style={{ display: "flex", justifyContent: "center", gap: 10, marginTop: 9 }}>
          <span style={{ fontSize: 11, padding: "3px 11px", borderRadius: 20,
                         background: "rgba(34,211,238,.08)", border: "1px solid rgba(34,211,238,.18)",
                         color: "#94a3b8" }}>
            {result.tolerance}
          </span>
          {result.tcr && (
            <span style={{ fontSize: 11, padding: "3px 11px", borderRadius: 20,
                           background: "rgba(251,191,36,.08)", border: "1px solid rgba(251,191,36,.18)",
                           color: "#fbbf24" }}>
              {result.tcr}
            </span>
          )}
        </div>
      </div>

      {/* resistor visual */}
      <div style={{ padding: "0 18px 16px", borderTop: "1px solid rgba(255,255,255,.04)",
                    borderBottom: "1px solid rgba(255,255,255,.04)", paddingTop: 14 }}>
        <ResistorSVG bands={result.bands} />
      </div>

      {/* band tags grid */}
      <div style={{ padding: "14px 18px",
                    display: "grid",
                    gridTemplateColumns: `repeat(${result.bands.length}, 1fr)`,
                    gap: 6 }}>
        {result.bands.map((b, i) => <BandTag key={i} band={b} />)}
      </div>

      {/* warnings */}
      {result.warnings?.length > 0 && (
        <div style={{ margin: "0 18px 18px", padding: "10px 12px",
                      background: "rgba(251,191,36,.07)", border: "1px solid rgba(251,191,36,.2)",
                      borderRadius: 8 }}>
          {result.warnings.map((w, i) => (
            <p key={i} style={{ margin: i ? "6px 0 0" : 0, fontSize: 11, color: "#fbbf24", lineHeight: 1.5 }}>
              ⚠ {w}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

// ─── Main component ───────────────────────────────────────────────────────

export default function ResistorScanner() {
  // phase: "idle" | "camera" | "scanning" | "result"
  const [phase,      setPhase]      = useState("idle");
  const [bandCount,  setBandCount]  = useState(4);
  const [result,     setResult]     = useState(null);
  const [imageUrl,   setImageUrl]   = useState(null);
  const [scanError,  setScanError]  = useState(null);   // { error_code, detail, hint }
  const [camError,   setCamError]   = useState(null);   // string

  const videoRef  = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);   // holds MediaStream so we can stop tracks
  const fileRef   = useRef(null);

  // ── Camera helpers ──────────────────────────────────────────────────────

  const stopCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach(t => t.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  }, []);

  const startCamera = async () => {
    setScanError(null); setCamError(null); setResult(null);
    if (imageUrl) { URL.revokeObjectURL(imageUrl); setImageUrl(null); }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment", width: { ideal: 1920 }, height: { ideal: 1080 } },
      });
      streamRef.current = stream;
      setPhase("camera");
      // videoRef may not be in DOM yet — wait one tick
      requestAnimationFrame(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          videoRef.current.play().catch(() => {});
        }
      });
    } catch (err) {
      const msg = err?.name === "NotAllowedError"
        ? "Camera permission denied. Use the file upload option below."
        : "Camera unavailable on this device. Use the file upload option below.";
      setCamError(msg);
    }
  };

  // ── Capture a frame from the live video and send to backend ─────────────

  const captureAndScan = useCallback(async () => {
    if (!videoRef.current) return;
    const video  = videoRef.current;
    const canvas = canvasRef.current;
    canvas.width  = video.videoWidth  || 1280;
    canvas.height = video.videoHeight || 720;
    canvas.getContext("2d").drawImage(video, 0, 0);

    canvas.toBlob(async (blob) => {
      if (!blob) { setScanError({ error_code: "PIPELINE_ERROR", detail: "Canvas capture failed.", hint: "" }); return; }
      stopCamera();
      const url = URL.createObjectURL(blob);
      setImageUrl(url);
      setPhase("scanning");
      const outcome = await scanImage(blob, bandCount);
      handleOutcome(outcome);
    }, "image/jpeg", 0.92);
  }, [bandCount, stopCamera]);

  // ── File upload path ─────────────────────────────────────────────────────

  const handleFileChange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setScanError(null); setResult(null);
    if (imageUrl) URL.revokeObjectURL(imageUrl);
    const url = URL.createObjectURL(file);
    setImageUrl(url);
    setPhase("scanning");
    const outcome = await scanImage(file, bandCount);
    handleOutcome(outcome);
    // reset input so the same file can be re-selected
    e.target.value = "";
  };

  // ── Shared outcome handler ───────────────────────────────────────────────

  const handleOutcome = (outcome) => {
    if (outcome.ok) {
      setResult(outcome.data);
      setPhase("result");
      setScanError(null);
    } else {
      setScanError({ error_code: outcome.error_code, detail: outcome.detail, hint: outcome.hint });
      setPhase("idle");
    }
  };

  // ── Reset ────────────────────────────────────────────────────────────────

  const reset = useCallback(() => {
    stopCamera();
    if (imageUrl) { URL.revokeObjectURL(imageUrl); setImageUrl(null); }
    setPhase("idle"); setResult(null); setScanError(null); setCamError(null);
  }, [stopCamera, imageUrl]);

  useEffect(() => () => { stopCamera(); }, [stopCamera]);

  // ── Shared button styles ─────────────────────────────────────────────────
  const primaryBtn = {
    display: "flex", alignItems: "center", justifyContent: "center", gap: 8,
    padding: "14px 24px", borderRadius: 10, cursor: "pointer",
    background: "linear-gradient(135deg,rgba(34,211,238,.15),rgba(52,211,153,.1))",
    border: "1px solid rgba(34,211,238,.42)", color: "#22d3ee",
    fontFamily: "inherit", fontSize: 14, fontWeight: 500, letterSpacing: ".08em",
    transition: "all .2s", width: "100%",
  };
  const ghostBtn = {
    padding: "10px 18px", borderRadius: 8, cursor: "pointer",
    background: "transparent", border: "1px solid rgba(255,255,255,.1)",
    color: "rgba(148,163,184,.65)", fontFamily: "inherit", fontSize: 12, transition: "all .2s",
  };

  // ── Render ───────────────────────────────────────────────────────────────
  return (
    <div style={{ minHeight: "100vh", background: "#020a1e",
                  fontFamily: "'JetBrains Mono','Courier New',monospace",
                  padding: "24px 16px", display: "flex", flexDirection: "column",
                  alignItems: "center", color: "#f1f5f9" }}>

      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;700&display=swap');
        *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
        @keyframes scanline  { 0%,100%{top:-2px} 50%{top:100%} }
        @keyframes pulseRing { 0%{transform:scale(1);opacity:.55} 100%{transform:scale(1.5);opacity:0} }
        @keyframes blink     { 0%,100%{opacity:1} 50%{opacity:.25} }
        @keyframes spin      { to{transform:rotate(360deg)} }
        @keyframes fadeUp    { from{opacity:0;transform:translateY(10px)} to{opacity:1;transform:translateY(0)} }
      `}</style>

      {/* hidden canvas for frame capture */}
      <canvas ref={canvasRef} style={{ display: "none" }} />

      <div style={{ width: "100%", maxWidth: 440 }}>

        {/* ── Header ─────────────────────────────────────────────────────── */}
        <div style={{ textAlign: "center", marginBottom: 28, animation: "fadeUp .6s ease both" }}>
          <div style={{ display: "inline-flex", alignItems: "center", gap: 7, marginBottom: 12,
                        padding: "4px 13px", borderRadius: 20,
                        background: "rgba(34,211,238,.07)", border: "1px solid rgba(34,211,238,.15)" }}>
            <div style={{ width: 5, height: 5, borderRadius: "50%", background: "#34d399",
                          animation: "blink 1.4s ease infinite" }} />
            <span style={{ fontSize: 9, letterSpacing: ".2em", color: "#22d3ee", textTransform: "uppercase" }}>
              EIA Colour Code System v2.1
            </span>
          </div>
          <h1 style={{ fontSize: 26, fontWeight: 700, color: "#f1f5f9", letterSpacing: "-.02em", lineHeight: 1.2 }}>
            Resistor<br /><span style={{ color: "#22d3ee" }}>Color Scanner</span>
          </h1>
          <p style={{ marginTop: 7, fontSize: 11, color: "rgba(148,163,184,.5)", letterSpacing: ".05em" }}>
            OpenCV · EIA-RS-279 · FastAPI
          </p>
        </div>

        {/* ── Band selector ──────────────────────────────────────────────── */}
        <div style={{ display: "flex", gap: 8, justifyContent: "center", marginBottom: 16 }}>
          {[4, 5].map(n => (
            <button key={n} onClick={() => setBandCount(n)} style={{
              padding: "6px 20px", borderRadius: 6, cursor: "pointer",
              border:      `1px solid ${bandCount === n ? "rgba(34,211,238,.5)"  : "rgba(255,255,255,.1)"}`,
              background:  bandCount === n ? "rgba(34,211,238,.1)"  : "transparent",
              color:       bandCount === n ? "#22d3ee" : "rgba(148,163,184,.6)",
              fontFamily: "inherit", fontSize: 12, fontWeight: 500,
              letterSpacing: ".05em", transition: "all .2s",
            }}>{n}-Band</button>
          ))}
        </div>

        {/* ════════════════════════ IDLE ════════════════════════ */}
        {phase === "idle" && (
          <div style={{ animation: "fadeUp .5s ease both" }}>
            <div style={{ position: "relative", padding: "28px 20px", borderRadius: 16,
                          background: "rgba(2,10,30,.9)", border: "1px solid rgba(34,211,238,.15)",
                          marginBottom: 14 }}>
              <CornerBrackets />

              {/* pulsing camera icon */}
              <div style={{ position: "relative", width: 70, height: 70, margin: "0 auto 22px" }}>
                <div style={{ position: "absolute", inset: 0, borderRadius: "50%",
                              border: "2px solid rgba(34,211,238,.3)",
                              animation: "pulseRing 2s ease infinite" }} />
                <div style={{ width: "100%", height: "100%", borderRadius: "50%",
                              background: "rgba(34,211,238,.07)", border: "2px solid rgba(34,211,238,.33)",
                              display: "flex", alignItems: "center", justifyContent: "center" }}>
                  <svg width="30" height="30" viewBox="0 0 24 24" fill="none"
                       stroke="#22d3ee" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/>
                    <circle cx="12" cy="13" r="4"/>
                  </svg>
                </div>
              </div>

              {/* primary CTA */}
              <button style={primaryBtn} onClick={startCamera}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none"
                     stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="3"/>
                </svg>
                Start Scanner
              </button>
              <p style={{ marginTop: 11, fontSize: 10, color: "rgba(148,163,184,.42)", textAlign: "center" }}>
                Activates your device camera for live capture
              </p>
            </div>

            {/* secondary: file upload */}
            <div style={{ padding: "12px 14px", borderRadius: 10,
                          background: "rgba(255,255,255,.02)", border: "1px solid rgba(255,255,255,.06)" }}>
              <p style={{ fontSize: 9, letterSpacing: ".12em", color: "rgba(148,163,184,.35)",
                          textTransform: "uppercase", marginBottom: 8 }}>Fallback — File Upload</p>
              <input ref={fileRef} type="file" accept="image/*"
                     style={{ display: "none" }} onChange={handleFileChange} />
              <button style={{ ...ghostBtn, width: "100%", textAlign: "center" }}
                      onClick={() => fileRef.current?.click()}>
                Choose image file
              </button>
            </div>

            {/* camera permission error */}
            {camError && (
              <ErrorPanel error_code="PIPELINE_ERROR" detail={camError} hint=""
                          onDismiss={() => setCamError(null)} />
            )}

            {/* scan / network error */}
            {scanError && (
              <ErrorPanel {...scanError} onDismiss={() => setScanError(null)} />
            )}
          </div>
        )}

        {/* ════════════════════════ CAMERA ══════════════════════ */}
        {phase === "camera" && (
          <div style={{ animation: "fadeUp .4s ease both" }}>
            <div style={{ position: "relative", borderRadius: 16, overflow: "hidden",
                          border: "1px solid rgba(34,211,238,.3)", background: "#000",
                          aspectRatio: "4/3" }}>
              <video ref={videoRef} autoPlay playsInline muted
                     style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }} />
              {/* alignment reticle */}
              <div style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
                <div style={{ position: "absolute", top: "50%", left: "50%",
                              transform: "translate(-50%,-50%)",
                              width: "68%", height: "34%",
                              border: "1.5px solid rgba(34,211,238,.6)", borderRadius: 6 }} />
                <div style={{ position: "absolute", top: 10, left: "50%", transform: "translateX(-50%)",
                              padding: "3px 11px", borderRadius: 20,
                              background: "rgba(0,0,0,.72)", border: "1px solid rgba(34,211,238,.3)",
                              fontSize: 10, color: "#22d3ee", letterSpacing: ".1em", whiteSpace: "nowrap" }}>
                  ALIGN RESISTOR
                </div>
              </div>
            </div>
            <div style={{ display: "flex", gap: 10, marginTop: 12 }}>
              <button style={{ ...primaryBtn, flex: 1, fontSize: 13 }} onClick={captureAndScan}>
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none"
                     stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <circle cx="12" cy="12" r="10"/>
                  <circle cx="12" cy="12" r="3" fill="currentColor"/>
                </svg>
                Capture
              </button>
              <button style={ghostBtn} onClick={reset}>Cancel</button>
            </div>
          </div>
        )}

        {/* ════════════════════════ SCANNING ════════════════════ */}
        {phase === "scanning" && (
          <div style={{ animation: "fadeUp .35s ease both" }}>
            <div style={{ position: "relative", borderRadius: 16, overflow: "hidden",
                          border: "1px solid rgba(34,211,238,.28)",
                          background: "#000", minHeight: 220 }}>
              <ScanOverlay />
              {imageUrl && (
                <img src={imageUrl} alt="Captured frame"
                     style={{ width: "100%", height: 220,
                              objectFit: "contain", display: "block", opacity: .42 }} />
              )}
              <div style={{ position: "absolute", inset: 0, zIndex: 15,
                            display: "flex", flexDirection: "column",
                            alignItems: "center", justifyContent: "center", gap: 14 }}>
                <div style={{ width: 38, height: 38, borderRadius: "50%",
                              border: "2px solid transparent",
                              borderTopColor: "#22d3ee", borderRightColor: "#34d399",
                              animation: "spin .8s linear infinite" }} />
                <div style={{ textAlign: "center" }}>
                  <p style={{ fontSize: 12, color: "#22d3ee", letterSpacing: ".12em" }}>ANALYSING</p>
                  <p style={{ marginTop: 4, fontSize: 10, color: "rgba(148,163,184,.5)" }}>Running CV pipeline…</p>
                </div>
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
              {["Segmenting body", "Profiling HSV", "Matching EIA codes"].map(label => (
                <div key={label} style={{ flex: 1, padding: "6px 8px", borderRadius: 6, textAlign: "center",
                                          background: "rgba(34,211,238,.04)",
                                          border: "1px solid rgba(34,211,238,.1)",
                                          fontSize: 9, color: "rgba(148,163,184,.45)", lineHeight: 1.5 }}>
                  {label}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* ════════════════════════ RESULT ══════════════════════ */}
        {phase === "result" && result && (
          <div>
            <ResultCard result={result} />

            {/* captured image thumbnail */}
            {imageUrl && (
              <div style={{ marginTop: 12, borderRadius: 10, overflow: "hidden",
                            border: "1px solid rgba(255,255,255,.07)",
                            background: "#000", height: 100 }}>
                <img src={imageUrl} alt="Scanned resistor"
                     style={{ width: "100%", height: "100%",
                              objectFit: "contain", display: "block" }} />
              </div>
            )}

            <div style={{ display: "flex", gap: 10, marginTop: 12 }}>
              <button style={{ ...primaryBtn, flex: 1, fontSize: 13 }} onClick={reset}>
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none"
                     stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
                  <polyline points="1 4 1 10 7 10"/>
                  <path d="M3.51 15a9 9 0 1 0 .49-3.37"/>
                </svg>
                New Scan
              </button>
              <button style={ghostBtn} onClick={() => fileRef.current?.click()}>Upload</button>
              <input ref={fileRef} type="file" accept="image/*"
                     style={{ display: "none" }} onChange={handleFileChange} />
            </div>
          </div>
        )}

      </div>

      {/* footer */}
      <div style={{ marginTop: 40, display: "flex", gap: 20, opacity: .22 }}>
        {["CV Pipeline", "EIA-RS-279", "4/5 Band"].map(t => (
          <span key={t} style={{ fontSize: 9, color: "#64748b", letterSpacing: ".12em", textTransform: "uppercase" }}>{t}</span>
        ))}
      </div>
    </div>
  );
}

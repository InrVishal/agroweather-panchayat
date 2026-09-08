"""Generate docs/SYSTEM_ARCHITECTURE.svg (and .png) for SIH26074.

Run: py docs/make_architecture_svg.py

The SVG is emitted with named <g> groups and stable ids so it can be edited by hand or in
Inkscape/Illustrator afterwards. Nothing in the diagram is decorative: every status colour
maps to an evidence-backed verification state recorded in the project's reports.
"""
import os

W, H = 1840, 3420

# ---------------------------------------------------------------- palette
PAL = {
    "green":  ("#e8f5e9", "#2e7d32", "#1b5e20"),   # VERIFIED / AVAILABLE
    "yellow": ("#fff8e1", "#f9a825", "#7a5300"),   # VERIFIED BUT INSUFFICIENT
    "blue":   ("#e3f2fd", "#1565c0", "#0d47a1"),   # TO BE VERIFIED / ACQUIRED
    "gray":   ("#eceff1", "#78909c", "#37474f"),   # BENCHMARK / VALIDATION ONLY
    "red":    ("#ffebee", "#c62828", "#b71c1c"),   # DO NOT USE / INVALIDATED
    "proc":   ("#f5f7f9", "#90a4ae", "#263238"),   # processing stage
    "model":  ("#ede7f6", "#5e35b1", "#311b92"),   # model stage (planned)
    "out":    ("#e0f7fa", "#00838f", "#004d55"),   # output
    "panel":  ("#ffffff", "#cfd8dc", "#37474f"),   # panel background
}
FONT = "'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif"
MONO = "'Cascadia Mono',Consolas,'DejaVu Sans Mono',monospace"

S = []          # svg fragments


def esc(t):
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def box(x, y, w, h, kind="proc", rx=8, dash=None, sw=1.6, op=1.0):
    f, s, _ = PAL[kind]
    d = f' stroke-dasharray="{dash}"' if dash else ""
    S.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
             f'fill="{f}" stroke="{s}" stroke-width="{sw}" opacity="{op}"{d}/>')


def txt(x, y, t, size=15, kind="proc", weight="normal", anchor="middle",
        mono=False, fill=None, style=""):
    c = fill or PAL[kind][2]
    S.append(f'<text x="{x}" y="{y}" font-family="{MONO if mono else FONT}" '
             f'font-size="{size}" font-weight="{weight}" fill="{c}" '
             f'text-anchor="{anchor}"{style}>{esc(t)}</text>')


def lines(x, y, items, size=13, kind="proc", lh=17, anchor="middle", mono=False,
          weight="normal", fill=None):
    for i, t in enumerate(items):
        txt(x, y + i * lh, t, size, kind, weight, anchor, mono, fill)


def card(x, y, w, h, kind, title, body, tag=None, title_size=15, body_size=12.5):
    """A titled box with body lines and an optional status tag along the bottom."""
    box(x, y, w, h, kind)
    txt(x + w / 2, y + 26, title, title_size, kind, "600")
    lines(x + w / 2, y + 48, body, body_size, kind, 16)
    if tag:
        S.append(f'<rect x="{x + 10}" y="{y + h - 30}" width="{w - 20}" height="21" '
                 f'rx="5" fill="{PAL[kind][1]}"/>')
        txt(x + w / 2, y + h - 15, tag, 10.5, kind, "700", fill="#ffffff")


def panel(x, y, w, h, title, subtitle=None):
    box(x, y, w, h, "panel", rx=12, sw=1.4)
    S.append(f'<rect x="{x}" y="{y}" width="{w}" height="42" rx="12" '
             f'fill="#37474f"/>')
    S.append(f'<rect x="{x}" y="{y + 30}" width="{w}" height="12" fill="#37474f"/>')
    txt(x + 18, y + 27, title, 15, "panel", "700", "start", fill="#ffffff")
    if subtitle:
        txt(x + w - 18, y + 27, subtitle, 12, "panel", "500", "end", fill="#b0bec5")


def arrow(x1, y1, x2, y2, color="#546e7a", w=2.0, dash=None, marker="arrow"):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    S.append(f'<path d="M {x1} {y1} L {x2} {y2}" fill="none" stroke="{color}" '
             f'stroke-width="{w}"{d} marker-end="url(#{marker})"/>')


def elbow(x1, y1, x2, y2, color="#546e7a", w=2.0, dash=None):
    """Vertical-then-horizontal-then-vertical connector."""
    my = (y1 + y2) / 2
    d = f' stroke-dasharray="{dash}"' if dash else ""
    S.append(f'<path d="M {x1} {y1} L {x1} {my} L {x2} {my} L {x2} {y2}" fill="none" '
             f'stroke="{color}" stroke-width="{w}"{d} marker-end="url(#arrow)"/>')


def band(y, label, sub=""):
    """Full-width section label."""
    S.append(f'<line x1="40" y1="{y}" x2="{W-40}" y2="{y}" stroke="#cfd8dc" '
             f'stroke-width="1.2"/>')
    txt(40, y - 10, label, 16, "proc", "700", "start", fill="#37474f")
    if sub:
        txt(W - 40, y - 10, sub, 12.5, "proc", "500", "end", fill="#78909c")


# ============================================================ decision layer
def decision_layer():
    """Task 9 — the scientific decision layer.

    Reads left to right: what was tested and failed, what that implies, and what would have
    to be true before any model is trained.  Solid outlines are measured results; dashed
    outlines are hypotheses and planned stages that do not exist today.
    """
    band(2650, "SCIENTIFIC DECISION LAYER — the information bottleneck and the two "
               "remaining hypotheses",
         "measured = solid · hypothesis / planned = dashed")

    # ---------------------------------------------- column 1: what was tested
    panel(60, 2672, 520, 640, "TESTED AND FAILED", "two independent 0.25° sources")
    cx1 = 320
    y = 2732
    seq = [("0.25° NOAA GFS", "yellow", ["forecast semantics VERIFIED",
                                         "122 runs / 854 records"], 58),
           ("ERROR DECOMPOSITION", "proc", ["e = w + m, cross term ≡ 0"], 44),
           ("FAIL", "red", ["R_oos −2.25%  (gate: ≥10%)"], 44),
           ("0.25° ECMWF IFS", "yellow", ["semantics VERIFIED · matched slice",
                                          "cell-mean MSE −32.2% — better forecast"], 58),
           ("ERROR DECOMPOSITION", "proc", ["identical method, imported not rewritten"], 44),
           ("FAIL", "red", ["R_oos −2.94%  (worse, not better)"], 44)]
    for i, (title, kind, body, h) in enumerate(seq):
        box(100, y, 440, h, kind, rx=7, sw=1.8)
        txt(cx1, y + 21, title, 13.5, kind, "700")
        lines(cx1, y + 38, body, 11, kind, 14)
        if i < len(seq) - 1:
            arrow(cx1, y + h, cx1, y + h + 20, "#546e7a", 2)
        y += h + 22

    box(100, 3236, 440, 56, "red", rx=7, sw=2)
    txt(cx1, 3258, "within-cell MSE IDENTICAL: 83.789 mm²", 12.5, "red", "700")
    txt(cx1, 3276, "w = y − ȳ contains no forecast term", 11.5, "red", "500")

    # ---------------------------------------------- column 2: the bottleneck
    arrow(580, 2960, 630, 2960, "#c62828", 3, marker="arrowred")
    panel(630, 2672, 540, 640, "INFORMATION BOTTLENECK", "why swapping sources cannot help")
    cx2 = 900

    box(660, 2732, 480, 96, "red", rx=8, sw=2.2)
    txt(cx2, 2757, "THE BOTTLENECK", 14, "red", "700")
    lines(cx2, 2777, ["At a FIXED 0.25° partition the within-cell branch is",
                      "algebraically independent of the forecast. It is 31.2%",
                      "of ECMWF total MSE and no 0.25° model can reduce it."],
          11, "red", 14)

    txt(cx2, 2856, "TWO REMAINING HYPOTHESES", 13, "proc", "700")

    box(660, 2870, 480, 108, "blue", rx=8, sw=1.8, dash="6 4")
    txt(cx2, 2892, "A · HIGHER-RESOLUTION NWP", 12.5, "blue", "700")
    lines(cx2, 2910, ["Measured ceiling from the gauge field:",
                      "≤10.9% of total MSE reclassified at ~5.5 km",
                      "95% CI [7.9, 13.2] — and that is an UPPER BOUND.",
                      "65% of within-cell variance sits below 4.5 km."],
          10.5, "blue", 13.5)

    box(660, 2992, 480, 120, "green", rx=8, sw=1.8)
    txt(cx2, 3014, "B · FORECAST-STATE-DEPENDENT SPREAD", 12.5, "green", "700")
    lines(cx2, 3032, ["MEASURED, and it transfers out of sample:",
                      "within-cell spread 2.39 → 21.64 mm  (9.05×)",
                      "held-out Gaussian NLL +0.278 nats/obs vs constant σ",
                      "SPREAD only — the point value stays unpredictable,",
                      "and most of this is rainfall's mean–variance scaling."],
          10.5, "green", 13.5)

    box(660, 3126, 480, 54, "yellow", rx=7, sw=1.8)
    txt(cx2, 3147, "B changes the PRODUCT, not the resolution:", 11.5, "yellow", "700")
    txt(cx2, 3164, "a calibrated distribution, not a sharper point value", 11, "yellow", "500")

    box(660, 3194, 480, 98, "gray", rx=7, sw=1.6, dash="5 4")
    txt(cx2, 3216, "NOT ESTABLISHED", 12, "gray", "700")
    lines(cx2, 3234, ["That the within-cell PATTERN is predictable from any",
                      "atmospheric state. Terrain explains 4.6%; station offsets",
                      "do not transfer across the season (0.897 → 0.641,",
                      "amplitude 4.503 → 2.467 mm/day)."], 10.5, "gray", 13.5)

    # ---------------------------------------------- column 3: the gate
    arrow(1170, 2960, 1220, 2960, "#1565c0", 3, marker="arrowblue")
    panel(1220, 2672, 560, 664, "PRE-REGISTERED GATE",
          "nothing downstream runs until this passes")
    cx3 = 1500

    box(1250, 2732, 500, 106, "yellow", rx=8, sw=2.2)
    txt(cx3, 2756, "NEW PRE-REGISTERED GATE", 13.5, "yellow", "700")
    lines(cx3, 2775, ["A · forecast semantics   B · spatial validity",
                      "C · information value    D · generalization",
                      "THRESHOLD UNCHANGED:  R_oos ≥ 10% of MSE_total",
                      "plus: must beat a σ = f(forecast rain) baseline"],
          11, "yellow", 14.5)

    arrow(cx3, 2838, cx3, 2862, "#546e7a", 2)
    box(1250, 2862, 500, 34, "red", rx=6, sw=1.8)
    txt(cx3, 2884, "ONLY IF PASSED — otherwise STOP", 12.5, "red", "700")

    y = 2916
    planned = [("MULTI-SEASON ACQUISITION", "blue", "not started — 2021–2024 not downloaded"),
               ("DIFFERENCE-AWARE GAT", "model", "PLANNED — not justified by evidence today"),
               ("3-COMPONENT MDN", "model", "PLANNED — σ head has measured support (B)"),
               ("PANCHAYAT FORECAST", "out", "future output — not produced today"),
               ("AGRO-ADVISORY", "out", "future output — not produced today")]
    for i, (title, kind, note) in enumerate(planned):
        box(1250, y, 500, 56, kind, rx=7, sw=1.7, dash="6 4")
        txt(cx3, y + 23, title, 13, kind, "700")
        txt(cx3, y + 41, note, 10.5, kind, "500")
        if i < len(planned) - 1:
            arrow(cx3, y + 56, cx3, y + 74, "#90a4ae", 1.8, dash="4 3")
        y += 74

    box(1250, y - 4, 500, 34, "gray", rx=6, sw=1.6)
    txt(cx3, y + 18, "NO MODEL HAS BEEN TRAINED AT ANY POINT", 12, "gray", "700")


# ================================================================ build
def build():
    S.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" font-family="{FONT}">')
    S.append('''<defs>
  <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7"
          markerHeight="7" orient="auto-start-reverse">
    <path d="M 0 0 L 10 5 L 0 10 z" fill="#546e7a"/>
  </marker>
  <marker id="arrowred" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7"
          markerHeight="7" orient="auto-start-reverse">
    <path d="M 0 0 L 10 5 L 0 10 z" fill="#c62828"/>
  </marker>
  <marker id="arrowblue" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7"
          markerHeight="7" orient="auto-start-reverse">
    <path d="M 0 0 L 10 5 L 0 10 z" fill="#1565c0"/>
  </marker>
</defs>''')
    S.append(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')

    # ------------------------------------------------ header
    S.append(f'<rect x="0" y="0" width="{W}" height="96" fill="#1a237e"/>')
    txt(40, 42, "SIH26074 — Downscaling of Weather Forecast from Block Level to "
                "Panchayat Level", 24, "proc", "700", "start", fill="#ffffff")
    txt(40, 72, "Agro-Meteorological Advisory Services  ·  End-to-end system "
                "architecture and scientific status  ·  2026-09-08",
        14, "proc", "400", "start", fill="#c5cae9")

    # ------------------------------------------------ status banner
    box(40, 118, W - 80, 74, "yellow", rx=10, sw=2)
    txt(60, 146, "CURRENT SCIENTIFIC STATUS — the modelling stages below are PLANNED "
                 "ARCHITECTURE, not an operational system.", 15.5, "yellow", "700",
        "start")
    txt(60, 172, "TWO forecast sources now tested. GFS R_oos −2.25%, ECMWF R_oos "
                 "−2.94% — both fail the 10% gate. The within-cell term is ALGEBRAICALLY "
                 "INDEPENDENT of the forecast (identical to 14 d.p.), so no 0.25° model "
                 "can raise the sub-grid signal.",
        13, "yellow", "400", "start")

    # ------------------------------------------------ legend
    lg = [("green", "VERIFIED / AVAILABLE"), ("yellow", "VERIFIED BUT INSUFFICIENT"),
          ("blue", "TO BE VERIFIED / ACQUIRED"), ("gray", "BENCHMARK / VALIDATION ONLY"),
          ("red", "INVALIDATED — DO NOT USE"), ("model", "PLANNED — NOT TRAINED")]
    x = 40
    for k, lab in lg:
        box(x, 208, 26, 20, k, rx=4)
        txt(x + 34, 223, lab, 12.5, "proc", "600", "start", fill="#37474f")
        x += 34 + len(lab) * 7.1 + 26
    txt(W - 40, 223, "colour = verification state, evidence-backed", 12, "proc",
        "400", "end", fill="#90a4ae")

    # ================================================ A · DATA SOURCES
    band(262, "A · REAL DATA SOURCES", "real data only — no synthetic values anywhere")
    y0, bh, bw = 280, 196, 265
    xs = [62, 349, 636, 923, 1210, 1497]
    card(xs[0], y0, bw, bh, "green", "Karnataka gauge rainfall",
         ["NWDP / KSNDMC, ~1,050 gauges", "2013–2025 daily, real point obs",
          "station · lat/lon · district ·", "block · GP fields",
          "OBSERVATION — ground truth", "at gauge locations only"],
         "VERIFIED / AVAILABLE")
    card(xs[1], y0, bw, bh, "yellow", "NOAA GFS 0.25° archive",
         ["JJAS 2025 pilot, 122 runs,", "854/854 records, 0 missing",
          "run/valid/lead from GRIB §1/§4", "594.5 MB moved · 23.5 MB kept",
          "FORECAST — causally verified,", "sub-grid signal insufficient"],
         "VERIFIED · INSUFFICIENT FOR STATIC DOWNSCALING")
    card(xs[2], y0, bw, bh, "yellow", "ECMWF IFS open data",
         ["0.25° oper, credential-free S3", "matched JJAS 2025 slice acquired",
          "BETTER cell-mean: MSE −32.2%,", "corr 0.644 vs 0.505",
          "but sub-grid term UNCHANGED", "FORECAST — R_oos −2.94%"],
         "SEMANTICS PASS · INFORMATION VALUE FAIL")
    card(xs[3], y0, bw, bh, "green", "ETOPO 2022 DEM",
         ["30 arc-second (~900 m) surface", "elevation, NOAA NCEI",
          "elevation · relief · slope ·", "curvature · gradients",
          "TERRAIN — static predictors", "weak transferable signal (R²≈0.045)"],
         "VERIFIED / AVAILABLE")
    card(xs[4], y0, bw, bh, "gray", "IMD 0.25° rainfall grid",
         ["124 NetCDF files, 1901–2024", "~4,940 land cells",
          "Shepard IDW from ≤4 gauges", "within 1.5° — interpolated",
          "NOT Panchayat ground truth", "historical validation only"],
         "BENCHMARK / VALIDATION ONLY")
    card(xs[5], y0, bw, bh, "blue", "Panchayat GIS boundaries",
         ["must come from authoritative", "government GIS (LGD / village",
          "cadastral relationships)", "polygons must NOT be invented",
          "ADMINISTRATIVE GIS", "blocks Panchayat-level output"],
         "PENDING ACQUISITION")

    # invalidated strip
    yr = y0 + bh + 16
    box(62, yr, W - 124, 54, "red", rx=8, sw=2)
    txt(84, yr + 23, "INVALIDATED — DO NOT USE:  previous \"training_pairs_real.npz\" "
                     "forecast dataset", 14.5, "red", "700", "start")
    txt(84, yr + 43, "only JJAS 2021 present · 2022–2025 absent · 7 lead labels were "
                     "byte-identical duplicates · issue_date back-computed from "
                     "valid_date · reported model results not reproducible from the data",
        12.5, "red", "400", "start")

    # arrows from sources into ingestion
    for x in xs:
        arrow(x + bw / 2, yr + 54 + 4, x + bw / 2, 604, "#b0bec5", 1.6, dash="4 4")

    # ================================================ B · PROCESSING
    band(586, "B · DATA INGESTION, QUALITY CONTROL AND ALIGNMENT",
         "every stage below is implemented and gate-tested")
    y1, ph, pw = 610, 168, 380
    px = [62, 500, 938, 1376]
    card(px[0], y1, pw, ph, "green", "Ingestion + QC",
         ["GRIB2 byte-range retrieval (no bulk)", "hand-written GRIB2 reader, verified",
          "bit-identical vs NCEP subsetter", "gauge QC: rain floor, peer ratio,",
          "predeclared exclusions only"], "IMPLEMENTED")
    card(px[1], y1, pw, ph, "green", "Temporal alignment + causality",
         ["run_time from GRIB §1 (never path)", "valid = run + lead, asserted per record",
          "daily = cum[N] − cum[N−1] (no overlap)", "gauge-day convention: IMD 08:30 IST",
          "documented nationally, NOT by NWDP"], "GATE-TESTED · 854/854")
    card(px[2], y1, pw, ph, "green", "Spatial grid alignment",
         ["GFS 0.25° and IMD 0.25° share the", "same lattice → index selection +",
          "latitude flip only", "NO interpolation, NO resampling,",
          "no longitude wrap over India"], "VERIFIED EXACT")
    card(px[3], y1, pw, ph, "proc", "Feature construction",
         ["forecast: precipitation at cell", "terrain: elevation, relief, slope,",
          "curvature, upslope, orographic flux", "BANNED: station / GP / block /",
          "district IDs as predictors"], "ID FEATURES PROHIBITED")
    for i in range(3):
        arrow(px[i] + pw + 6, y1 + ph / 2, px[i + 1] - 6, y1 + ph / 2)

    # ================================================ C · BASELINE
    band(818, "C · FORECAST BASELINE", "the quantity a downscaler must beat")
    cx0, cxw = 560, 700
    card(cx0, 838, cxw, 104, "yellow", "0.25° quantitative forecast field → block "
                                       "aggregation",
         ["real NWP forecast (NOAA GFS 0.25°) aggregated to block level — NEVER an "
          "\"IMD block forecast\"",
          "lead-1 vs gauges: MAE 8.379 · RMSE 18.883 · corr 0.505 · bias +2.461 mm/day"],
         "MEASURED, JJAS 2025")
    elbow(px[3] + pw / 2, y1 + ph + 6, cx0 + cxw / 2, 834)
    arrow(cx0 + cxw / 2, 942, cx0 + cxw / 2, 986)

    # ================================================ D–F model column
    band(966, "D–F · PLANNED MODEL PIPELINE  (NOT TRAINED — no model exists today)",
         "architecture only")

    card(cx0, 990, cxw, 118, "model", "D · Spatial graph construction",
         ["nodes = gauge locations   edges = 8-nearest-neighbour + same-block",
          "edge attributes: distance, bearing, elevation difference, same-block flag",
          "edges from geography only — never from rainfall correlation"],
         "PLANNED")
    arrow(cx0 + cxw / 2, 1108, cx0 + cxw / 2, 1140)

    box(cx0, 1144, cxw, 168, "model")
    txt(cx0 + cxw / 2, 1172, "E · Difference-Aware GAT", 16, "model", "700")
    S.append(f'<rect x="{cx0+40}" y="1186" width="{cxw-80}" height="40" rx="6" '
             f'fill="#ffffff" stroke="#b39ddb"/>')
    txt(cx0 + cxw / 2, 1212,
        "h_i  =  x_i W_self  +  SUM_j  a_ij ( x_j - x_i ) W_nb", 17, "model", "600",
        mono=True)
    lines(cx0 + cxw / 2, 1252,
          ["the neighbourhood term sums DIFFERENCES, so it vanishes on a uniform",
           "neighbourhood and is not a convex combination — additive local corrections",
           "are possible. A standard row-stochastic GAT can only shrink variance."],
          12.5, "model", 17)
    txt(cx0 + cxw / 2, 1303, "no station / Panchayat / block / district ID as input",
        12, "model", "700")
    arrow(cx0 + cxw / 2, 1312, cx0 + cxw / 2, 1344)

    card(cx0, 1348, cxw, 76, "model", "Residual node representation",
         ["target = observed rainfall − baseline forecast (residual formulation)"],
         None)
    arrow(cx0 + cxw / 2, 1424, cx0 + cxw / 2, 1456)

    box(cx0, 1460, cxw, 128, "model")
    txt(cx0 + cxw / 2, 1488, "F · 3-component Mixture Density Network", 16, "model", "700")
    txt(cx0 + cxw / 2, 1516, "p( r | x )  =  SUM_k  pi_k * N( r | mu_k , sigma_k ) ,  k = 1..3",
        15, "model", "600", mono=True)
    lines(cx0 + cxw / 2, 1544,
          ["pi = log-softmax (mixing weights)    sigma = softplus + 1e-3 (positivity)",
           "trained by negative log-likelihood via logsumexp"], 12.5, "model", 17)
    arrow(cx0 + cxw / 2, 1588, cx0 + cxw / 2, 1616)

    tw, tg = 200, 50
    tx0 = cx0 + (cxw - (3 * tw + 2 * tg)) / 2
    for i, (lab, sub) in enumerate([("pi 1   pi 2   pi 3", "mixing weights"),
                                    ("mu 1   mu 2   mu 3", "component means"),
                                    ("sigma 1  sigma 2  sigma 3", "component widths")]):
        bx = tx0 + i * (tw + tg)
        box(bx, 1620, tw, 66, "model")
        txt(bx + tw / 2, 1648, lab, 17, "model", "700", mono=True)
        txt(bx + tw / 2, 1670, sub, 11.5, "model")
        arrow(bx + tw / 2, 1686, cx0 + cxw / 2, 1718)

    card(cx0, 1722, cxw, 68, "model", "Predictive distribution",
         ["E[residual]  =  SUM_k  pi_k * mu_k"], None)
    arrow(cx0 + cxw / 2, 1790, cx0 + cxw / 2, 1806)
    card(cx0, 1810, cxw, 64, "model", "Base forecast + residual",
         ["prediction  =  baseline forecast  +  E[residual]"], None)

    # ---------------- left panel: evidence
    panel(40, 990, 480, 640, "H · SCIENTIFIC EVIDENCE", "measured, not assumed")
    ey = 1058
    ev = [
        ("Lead-1 error decomposition (exact)", [
            "MSE_total  356.549 mm²          100.0%",
            "  within-cell        83.789      23.5%",
            "    station-persistent 10.097     2.8%",
            "    transient          73.692    20.7%",
            "  cell-mean         272.760      76.5%",
            "    systematic bias   46.398     13.0%",
            "    transient        226.362     63.5%",
            "cross term −3.26e−16 → exact"]),
        ("Out-of-sample sub-grid correction", [
            "registered split   R_oos = −2.25%",
            "best-case interleaved     = +2.27%",
            "  …and MAE got WORSE 8.004→8.320"]),
        ("Station structure is real but drifts", [
            "odd/even correlation        +0.897",
            "Jun–Jul vs Aug–Sep          +0.641",
            "amplitude 4.503 → 2.467 mm/day"]),
        ("Terrain reach", [
            "best terrain R² 0.045 → 0.103% of MSE"]),
        ("ECMWF comparison (same protocol)", [
            "cell-mean MSE   272.760 → 185.041  −32.2%",
            "within-cell MSE  83.789 →  83.789   0.000",
            "  (w = y − ybar has no forecast term)",
            "R_oos           −2.25%  →  −2.94%"]),
    ]
    for title, rows in ev:
        txt(62, ey, title, 13, "proc", "700", "start", fill="#37474f")
        ey += 20
        for r in rows:
            txt(70, ey, r, 11.5, "proc", "400", "start", mono=True, fill="#455a64")
            ey += 15
        ey += 10
    txt(62, ey + 2, "MAE is NOT additively decomposable — never subtract", 11.5,
        "red", "700", "start")
    txt(62, ey + 18, "MAEs and call the difference an error component.", 11.5,
        "red", "700", "start")

    panel(40, 1650, 480, 230, "REJECTED PATHS", "not wasted — they bound the problem")
    ry = 1716
    for t, c in [("old forecast dataset → INVALID → do not use", "red"),
                 ("verified 0.25° GFS → real causal forecast → decomposition", "yellow"),
                 ("→ 76.5% cell-mean MSE → negative OOS correction", "yellow"),
                 ("→ static downscaling insufficient", "red"),
                 ("ECMWF 0.25°: better forecast, same sub-grid ceiling", "red"),
                 ("terrain-only residual: failed leave-region-out (+383 mm)", "gray"),
                 ("terrain×flow interactions: failed permutation tests", "gray"),
                 ("more model capacity cannot supply missing information", "red")]:
        S.append(f'<circle cx="70" cy="{ry-4}" r="4" fill="{PAL[c][1]}"/>')
        txt(84, ry, t, 12, c, "500" if c == "gray" else "600", "start")
        ry += 22

    # ---------------- right panel: validation
    panel(1320, 990, 480, 560, "I · VALIDATION ARCHITECTURE", "designed, not yet run")
    vy = 1050
    for t, sub in [("TEMPORAL HOLDOUT", "earlier years → later unseen years"),
                   ("SPATIAL HOLDOUT", "held-out geographic regions"),
                   ("BLOCK HOLDOUT", "entire blocks unseen in training"),
                   ("SPATIOTEMPORAL HOLDOUT", "unseen location AND unseen time")]:
        box(1342, vy, 436, 46, "gray", rx=6)
        txt(1360, vy + 20, t, 12.5, "gray", "700", "start")
        txt(1360, vy + 36, sub, 11.5, "gray", "400", "start")
        vy += 54
    vy += 6
    txt(1342, vy, "MANDATORY CONTROLS", 12.5, "proc", "700", "start", fill="#37474f")
    vy += 18
    for t in ["node-shuffle control (features permuted across nodes,",
              "   topology fixed) — previously FAILED at −0.21 mm",
              "held-out nodes REMOVED from the training graph,",
              "   asserted per fold — not merely excluded from the loss",
              "no ID features (station / GP / block / district)",
              "no future observation leaks into a forecast-time input",
              "scalers, calibration and model selection fitted",
              "   INSIDE training folds only"]:
        txt(1348, vy, t, 11.5, "proc", "500", "start", fill="#455a64")
        vy += 16

    panel(1320, 1570, 480, 230, "METRICS", "report all — never MAE alone")
    my = 1626
    for head, items in [("Point", "MAE · RMSE · bias · correlation"),
                        ("Probabilistic", "NLL · CRPS · interval coverage ·"),
                        ("", "calibration · heavy-rain reliability"),
                        ("Spatial", "spatial variance recovery"),
                        ("Per-lead", "all metrics broken out by lead 1–7")]:
        if head:
            txt(1342, my, head, 12, "proc", "700", "start", fill="#37474f")
        txt(1450, my, items, 12, "proc", "400", "start", fill="#455a64")
        my += 22
    txt(1342, my + 8, "Do not claim calibration quality until measured.", 11.5,
        "red", "700", "start")

    # ================================================ G · OUTPUT
    band(1898, "G · PANCHAYAT-LEVEL RESULT  (planned output — not produced today)")
    arrow(cx0 + cxw / 2, 1874, cx0 + cxw / 2, 1914)
    card(cx0, 1918, cxw, 62, "out", "Panchayat-level rainfall estimate", [], None)
    ow, og = 380, 60
    ox0 = (W - (3 * ow + 2 * og)) / 2
    for i, (t, b) in enumerate([("Rainfall estimate", "point forecast, mm/day"),
                                ("Uncertainty interval", "from the predictive mixture"),
                                ("Heavy-rain probability", "P(r > threshold)")]):
        bx = ox0 + i * (ow + og)
        arrow(cx0 + cxw / 2, 1980, bx + ow / 2, 2014)
        card(bx, 2018, ow, 74, "out", t, [b], None)
        arrow(bx + ow / 2, 2092, W / 2, 2136)

    # ================================================ J · GIS
    band(2124, "J · GIS / WEB APPLICATION",
         "prototype shell — must not be populated with fabricated forecasts")
    box(62, 2144, W - 124, 210, "panel", rx=10)
    hw, hg = 232, 42
    hx0 = (W - (5 * hw + 4 * hg)) / 2
    for i, (lvl, st) in enumerate([("INDIA", "green"), ("STATE", "green"),
                                   ("DISTRICT", "green"), ("BLOCK", "green"),
                                   ("PANCHAYAT", "blue")]):
        bx = hx0 + i * (hw + hg)
        box(bx, 2172, hw, 56, st, rx=6)
        txt(bx + hw / 2, 2199, lvl, 14, st, "700")
        txt(bx + hw / 2, 2217, "boundaries pending" if st == "blue"
            else "administrative level", 10.5, st)
        if i:
            arrow(bx - hg + 6, 2200, bx - 6, 2200)
    lines(W / 2, 2262,
          ["User journey: search or select a Panchayat → choose forecast period → view "
           "rainfall, uncertainty and heavy-rain probability → inspect map → receive "
           "agro-meteorological advisory",
           "",
           "The interface must display NOTHING until a verified forecast source and "
           "authoritative Panchayat GIS exist. No fabricated Panchayat values, no "
           "invented polygons, no simulated live data."],
          12.5, "proc", 20)
    box(62, 2314, W - 124, 32, "blue", rx=6, dash="6 4")
    txt(W / 2, 2335, "STATUS: prototype shell only — not proof of operational "
                     "forecasting capability", 12.5, "blue", "700")

    # ================================================ PIVOT
    band(2392, "SCIENTIFIC PIVOT — what happens next", "Task 3")
    py_ = 2412
    box(62, py_, 800, 176, "yellow", rx=10, sw=2)
    txt(462, py_ + 28, "FIRST ROUTE — TESTED", 15, "yellow", "700")
    for i, t in enumerate(["0.25° GFS  (verified forecast semantics)",
                           "↓", "static predictors (terrain, geometry)",
                           "↓", "statistical downscaling"]):
        txt(462, py_ + 52 + i * 19, t, 12.5, "yellow", "500")
    box(102, py_ + 140, 720, 26, "red", rx=5)
    txt(462, py_ + 158, "INSUFFICIENT TRANSFERABLE SIGNAL — do not proceed", 13,
        "red", "700")

    arrow(872, py_ + 88, 968, py_ + 88, "#1565c0", 3, marker="arrowblue")

    box(978, py_, 800, 176, "yellow", rx=10, sw=2)
    txt(1378, py_ + 28, "SECOND ROUTE — TESTED 2026-09-08", 15, "yellow", "700")
    for i, t in enumerate(["ECMWF IFS 0.25°  (semantics PASS, matched JJAS 2025 slice)",
                           "↓",
                           "cell-mean MSE −32.2%  —  a genuinely better forecast",
                           "↓",
                           "within-cell term UNCHANGED (forecast-invariant)  →  R_oos "
                           "−2.94%"]):
        txt(1378, py_ + 52 + i * 19, t, 12.5, "yellow", "500")
    box(1018, py_ + 140, 720, 26, "red", rx=5)
    txt(1378, py_ + 158, "INFORMATION-VALUE GATE FAILED — do not acquire, do not train",
        13, "red", "700")

    decision_layer()

    # footer
    S.append(f'<line x1="40" y1="{H-58}" x2="{W-40}" y2="{H-58}" stroke="#cfd8dc"/>')
    txt(40, H - 34, "Evidence: analysis/NEXT_RESEARCH_DIRECTION.md · "
                    "analysis/ECMWF_GFS_COMPARISON_2025.md · "
                    "analysis/spatial_information_budget.json · "
                    "analysis/HIGHER_RESOLUTION_GATE_PREREGISTERED.md",
        12, "proc", "400", "start", fill="#78909c")
    txt(W - 40, H - 34, "No model has been trained. No synthetic data exists in this "
                        "project.", 12, "proc", "700", "end", fill="#c62828")
    S.append("</svg>")
    return "\n".join(S)


if __name__ == "__main__":
    os.makedirs("docs", exist_ok=True)
    svg = build()
    open("docs/SYSTEM_ARCHITECTURE.svg", "w", encoding="utf-8").write(svg)
    print(f"wrote docs/SYSTEM_ARCHITECTURE.svg ({len(svg)/1024:.1f} kB)")
    try:
        # reportlab's renderPM needs cairo; the copy shipped inside ecmwflibs is the
        # only one on this machine, so make it findable before importing.
        try:
            import ecmwflibs
            _p = os.path.dirname(ecmwflibs.__file__)
            os.add_dll_directory(_p)
            os.environ["PATH"] = _p + os.pathsep + os.environ.get("PATH", "")
        except Exception:
            pass
        from svglib.svglib import svg2rlg
        from reportlab.graphics import renderPM
        d = svg2rlg("docs/SYSTEM_ARCHITECTURE.svg")
        renderPM.drawToFile(d, "docs/SYSTEM_ARCHITECTURE.png", fmt="PNG", dpi=110)
        print("wrote docs/SYSTEM_ARCHITECTURE.png")
    except Exception as e:
        print(f"PNG rasterisation failed: {e}")

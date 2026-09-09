# Frontend scope — validated vs unvalidated

**Deliverables:** [index.html](index.html) · [build_frontend.py](build_frontend.py) ·
[frontend_template.html](frontend_template.html) ·
[frontend_smoke.js](frontend_smoke.js) · [frontend_browser_check.js](frontend_browser_check.js)

```
model_artifacts.npz  ->  build_frontend.py  ->  index.html  ->  Chrome / WebGL
```

`py build_frontend.py` then `node frontend_smoke.js` and `node frontend_browser_check.js`.
`index.html` is **generated** — verified byte-identical after regeneration
(`md5 a363da069c828a7b8fe32f0fa871c755`). It is never hand-edited, and contains no
demo, placeholder, fixture or synthetic value.

---

## VALIDATED — and shown as such

| Claim | Evidence |
|---|---|
| **36 IMD subdivisions** at real coordinates | `subdivisions`, `coords` from the artifact |
| **Historical 1901–2017 data**, 93 complete years | `years`; 74 train + 19 held-out, no overlap |
| **Ridge (coarse) prediction** per node-year | `ridge_coef`, `ridge_intercept`, `scaler_*` |
| **GAT contribution** per node-year | `gatDelta`, shipped at 3 dp (see precision note) |
| **Combined prediction** | `attended` |
| **Observed rainfall** | real IMD record |
| **MDN distribution**: components, weights, σ | `mdn_weights`, `mdn_means`, `mdn_stds` |
| **±1σ uncertainty** (whiskers + inspector) | weighted MDN σ per node |
| **Actual GAT behaviour**: 99.99% self-attention, max off-diagonal 5.0 × 10⁻⁵ | `attnRows`, `edgeWeight` |
| **Subdivision-scale metrics** MAE 86.8 / RMSE 123.9 / baseline 199.7 mm | `test_mae`, `test_rmse`, `baseline_mae` |
| **Data provenance** | every displayed number traces to the artifact or the source CSV |

**Provenance reference (verification only — not hardcoded in the UI).**
Punjab / 1916 recomputed from `model_artifacts.npz` alone, and confirmed live in
Chrome: Ridge **654.0**, GAT **+0.31**, Combined **654.3**, Observed **588.4**,
Monsoon **527.6** mm.

---

## UNVALIDATED — and marked as such in the UI

| Not claimed | How the UI handles it |
|---|---|
| **Panchayat-level accuracy** | Banner: *"Panchayat-level accuracy has NOT been validated"* |
| **250 km → 5 km downscaling** | No fine-resolution claim anywhere; no block geometry |
| **Elevation residual** | Residual row reads `disabled`, with the reason |
| **Terrain-aware prediction** | No elevation exists; vertical axis labelled *not elevation* |
| **Live forecasting** | Year control labelled *historical model output; not a forecast* |
| **Farmer advisory accuracy** | No advisory content at all |
| **Operational deployment** | Not claimed |

---

## Visual encoding — what is data and what is presentation

**Vertical axis = predicted rainfall. Never elevation.** No DEM, `.tif`, elevation
column or validated elevation covariate exists in this project; elevation acquisition
was never carried out. The HUD states this on screen. There is no terrain shading,
topographic language, or elevation legend.

**Square-root scale for colour *and* height.** Annual rainfall is strongly
right-skewed (median ~1123 mm, max 6218 mm); on a linear scale the interquartile
range occupies only ~14% of the ramp and nearly every node renders identically. Both
channels use the same square-root transform so they always agree, and the legend's
ticks (100 / 500 / 1.5k / 3k / 5k mm) sit at their true non-linear positions, making
the compression self-evident. Labelled *"square-root scale · exact mm in inspector"*.
**Nothing is clipped and no outlier is hidden** — only the visual mapping is
transformed; the underlying values are untouched and exact millimetres appear in the
tooltip and inspector.

**Delaunay field surface = interpolation, not prediction.** 49 triangles over the 36
**real** coordinates, every edge ≤ 700 km so the surface never bridges open sea
(Andaman & Nicobar ~1700 km from the mainland centroid and Lakshadweep ~1500 km
render as standalone columns). The legend says *"field — drawn between real nodes"*.
It is **not** 5 km rainfall, panchayat rainfall, block-level prediction, or a
validated continuous field. It exists for spatial comprehension and can be switched
off.

**Geography is not adjusted for looks.** Nodes sit at their real lat/lon under a
consistent equirectangular projection with a cos(latitude) correction; none were
moved for aesthetics.

**Precision.** The GAT contribution (~0.3 mm) is shipped as its own 3-decimal array
rather than derived by subtracting two values rounded to 0.1 mm — that subtraction
carried up to 0.05 mm of quantisation error, ~17% of the quantity, and displayed
Punjab/1916 as +0.30 instead of +0.31.

**Attention is drawn at true strength.** Edges render at opacity 0.055 and are almost
invisible, because that is the measured result — the fitted GAT is an identity
operator whose contribution never exceeds **1.47 mm** across all 93 years × 36 nodes
(mean 0.57 mm). Edges were not brightened to look better. **AMPLIFY — INSPECTION AID**
is OFF by default, is visualization-only, and was verified in a live browser to leave
every model value unchanged.

---

## Defects surfaced, not hidden

**Degenerate MDN component — Gujarat Region.** σ ≈ 0.03 mm at ≈1.4% weight, sitting on
`GaussianMixture`'s `reg_covar = 1e-3` variance floor. Labelled **degenerate** in the
component table and described as a *fitted-model artifact associated with the variance
floor; not evidence of genuine bimodality*. The density plot is scaled to the
non-degenerate mass so the real distribution stays legible, and any clipped bar is
marked. The component was **not** removed and the MDN was **not** altered.

---

## Engineering posture

**Runtime data validation.** Before anything renders, the payload is checked: array
presence and shapes, finite values, σ > 0, mixture weights summing to 1, edge and
triangle indices in bounds, attention rows well-formed, train/test partition covering
the years without overlap, and the `residualEnabled` / `elevationAvailable` flags both
false. On failure the scene is **not** rendered and a **Data integrity error** panel
lists the problems. Scientific data is never silently repaired or interpolated.
Proven by 9 negative tests that each corrupt the payload and confirm rejection.

**Security.** No `eval`, no `new Function`, no dynamic script, no inline event
handlers (verified 0 in the shipped page), no credentials or filesystem paths. Every
artifact-derived string — subdivision names in particular — reaches the DOM through
`textContent` via explicit element creation, never `innerHTML`. One external script
only: the pinned `three.js/r128` on cdnjs.

**Accessibility (baseline, not audited).** All controls are real `<button>` elements
with visible `:focus-visible` outlines; toggles carry `aria-pressed`; the slider has
an `aria-label`; the canvas is keyboard-focusable with a descriptive `aria-label`.
The inspector provides every number as text, so the 3D view is not the only route to
the data. **No WCAG conformance is claimed** — contrast, screen-reader and full
keyboard journeys have not been tested.

---

## Honest summary

A **subdivision-resolution annual-rainfall regressor with calibrated per-node
uncertainty**, whose graph-attention component is measurably inert, and whose
downscaling residual is disabled pending a covariate that survives validation.

It does not claim to downscale to panchayat level, to ingest live data, to model
terrain, or to produce agricultural advice.

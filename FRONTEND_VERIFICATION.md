# Frontend Verification

**Target:** [index.html](index.html) · **Date:** 2026-09-07
**Harness:** [frontend_browser_check.js](frontend_browser_check.js) (real Chrome via DevTools Protocol) ·
[frontend_smoke.js](frontend_smoke.js) (logic-level) ·
evidence in `shots/` and `browser_results.json`

---

## 1. Verification status

# PASS WITH LIMITATIONS

The page **initially FAILED** real-browser verification: it was completely broken.
Four frontend-only defects were found and fixed; it now passes with zero
exceptions at every viewport tested. Remaining limitations are in §9.

**No model file was modified.** `train_model.py`, `residual_test.py`,
`resolution_test.py` and `model_artifacts.npz` are byte-for-byte as they were
before this task (MAE 86.8099 / RMSE 123.9227 / baseline 199.6597,
`gat_params = [1.0004, 0.0006, −0.0009, 11.482]` — unchanged).

### Defects found and fixed (all frontend-only)

| # | Severity | Defect | Fix |
|---|---|---|---|
| 1 | **Critical** | Pinned CDN path `three.js/0.128.0/three.min.js` **returns HTTP 404**. cdnjs serves an HTML error page; Chrome's ORB blocks HTML delivered to a `<script>` tag (`ERR_BLOCKED_BY_ORB`), so `THREE` was never defined. **The entire 3D scene, year selector, node inspector and MDN chart were dead.** | cdnjs uses revision naming: `three.js/r128/three.min.js` (200, `application/javascript`) |
| 2 | Major | No `<meta name="viewport">`. Mobile emulation laid the page out at **980 px** on a 390 px device, scaling all text down. | Added standard viewport meta |
| 3 | Major | Below ~860 px the fixed 296 px inspector left the canvas unusable, and at 390 px the inspector collapsed to **46 px tall**. | Column stacking under 860 px; page scrolls vertically instead of crushing panels. Inspector now 215 px at 390 px |
| 4 | Minor | When the CDN failed, the page showed a blank scene and `—` for every metric with **no explanation** — readable as "the model has no data". | Dependency-free notice stating it is a resource-loading failure, not a data problem; headline metrics populated from the inlined payload. **No fallback CDN is fetched.** |

Defect 1 is the important one: the previous sign-off rested on a logic-level
smoke test with a stubbed `THREE`, which by construction could not catch a
broken script URL. **A stubbed dependency cannot verify that the real dependency
loads.**

---

## 2. Automated verification

`node frontend_smoke.js`, re-run after every fix — **SMOKE PASSED**:

```
years stepped through     : 93
inspector panels rendered : 108  (all 36 nodes x 3 years)
prediction chain rows     : 4
MDN legend non-empty      : true
degenerate node flagged   : true
clip notice shown         : true
console errors            : 0
```

Payload integrity: mixture weights sum to 1 (mean abs error 0.00e+0), all σ > 0,
no train/test overlap (74 + 19 = 93), all 110 edge indices in range, no
non-finite values.

---

## 3. Browser verification

| | |
|---|---|
| Browser | **Google Chrome 152.0.7977.82**, headless=new, real install |
| Driver | Chrome DevTools Protocol over Node 22's built-in WebSocket (no puppeteer/playwright installed) |
| GPU / renderer | `ANGLE (Intel, Intel(R) Arc(TM) Graphics (0x00007D55) Direct3D11 vs_5_0 ps_5_0, D3D11)` — **hardware-backed, not SwiftShader** |
| WebGL | context acquired, `isContextLost() = false` |
| three.js | **loaded, r128** |
| Fonts | IBM Plex Mono/Sans/Sans Condensed all HTTP 200; `document.fonts.check` = true |
| Uncaught exceptions | **0** |
| Console errors/warnings | **0** |
| Log errors/warnings | **0** |
| Failed network requests | **0** |

Viewports tested — all with **0 exceptions and no horizontal scroll**:

| Viewport | Banner | Canvas | Inspector | Result |
|---|---|---|---|---|
| 1440 × 900 desktop | 87 px | 1094 × 723 | 346 × 723 | clean |
| 1280 × 720 laptop | 87 px | 934 × 543 | 346 × 543 | clean |
| 768 narrow | 106 px | 768 × 337 | 768 × 195 | stacks correctly |
| 390 phone | 165 px | 390 × 226 | 390 × 215 | stacks, scrolls, readable |

Screenshots were visually inspected, not merely captured: `shots/desktop-1440x900.png`,
`desktop-node-selected.png`, `laptop-1280x720.png`, `narrow-768.png`,
`phone-390.png`, `cdn-blocked.png`.

MDN canvas measures 0 × 0 before any node is selected — that is correct, the
section is `display:none` until selection. After a real click it is **309 × 132**.

---

## 4. Scientific-data verification

The UI displays the real fitted artifacts. Verified by **independently
recomputing** a displayed value from `model_artifacts.npz` + the real CSV, with
no involvement of the page:

| Punjab, 1916 | Recomputed from artifacts | Displayed in browser |
|---|---|---|
| Ridge coarse | 654.0 mm | 654.0 mm |
| GAT contribution | +0.31 mm | +0.30 mm |
| Combined | 654.3 mm | 654.3 mm |
| Observed (real IMD) | 588.4 mm | 588.4 mm |
| JJAS monsoon input | 527.6 mm | 527.6 mm |

**Match.** No synthetic, demo, placeholder or random values are present.

Year selector: exactly **93 years**, the years the real dataset supports
(1901–2017 minus incomplete years). Train/held-out is labelled per year and was
checked across the range — `1916: held-out test year`, `1927: held-out test year`,
`1942 / 1974 / 1999 / 2016: training year`. 1916 confirmed present in
`test_years`. There is no forecast mode and none was added.

Scene: all 36 subdivisions, real lat/lon, 110 valid edges. Node colour and height
encode predicted rainfall; halo radius encodes MDN σ from the fitted mixtures.

---

## 5. Attention verification

Rendered in the page from the real payload:

- self-attention **99.99 %**
- largest off-diagonal edge weight **5.0 × 10⁻⁵**
- GAT contribution per node observed at **+0.30 to +0.70 mm** across sampled
  nodes; the payload's maximum across all 93 years × 36 nodes is **1.5 mm**

Edges render at opacity 0.05 and are visually almost invisible in the
screenshots — the scene *demonstrates* the identity-attention finding. The
on-screen note states this is the finding, not a rendering fault.

Amplify control: **default OFF (verified `checked === false` in a live browser)**,
labelled *"Amplify edges (inspection aid — not the real weight)"*. Toggling it on
and off changed only `LineBasicMaterial.opacity`/`color`; no underlying model
value changed (headline metrics identical before and after).

---

## 6. Residual status

> **No elevation data was acquired or validated. The elevation-based residual
> therefore remains disabled.**

There is no DEM, `.tif`, elevation column, or elevation key in
`model_artifacts.npz`. The elevation-acquisition step was never executed — it was
only ever a recommendation.

Verified in-browser on every node clicked: the prediction chain renders
`+ residual term … disabled` in warning colour, above a panel reading *"No
covariate has passed validation. Latitude/longitude offsets failed their
permutation test (scrambled coordinates scored better, p = 0.96) and made unseen
subdivisions worse by 119 mm. No elevation data was acquired."*

Every occurrence of "elevation", "terrain height" or "DEM" in the rendered text
was extracted and inspected. All are **negations**: *"Not elevation"*, *"no
elevation raster was ever acquired, so terrain height is not represented"*, *"No
elevation data was acquired."* There is no positive elevation claim anywhere.

---

## 7. MDN defect

**Gujarat Region** carries a degenerate mixture component. Confirmed by real
click in the browser; the legend renders:

```
98.7% · μ 945 mm · σ 35 mm
 1.4% · μ 1257 mm · σ 0.03 mm  degenerate
▬ clipped: a component sits on the GaussianMixture variance floor (reg_covar 1e-3).
  Its density spike is rendered clipped so the real mass stays legible. This is a
  defect in the fitted MDN, not in the chart.
```

σ = 0.03 mm sits exactly on sklearn's `reg_covar = 1e-3` variance floor. It is an
overfit artifact, **not** genuine rainfall bimodality, and is labelled as such.
The component was **not** removed and the fitted MDN was **not** altered.

Measured honestly: at the chart's 54-bin resolution the spike is narrower than
one bin and is never sampled, so it does not visibly distort the histogram. The
clipping is a safety net; the **disclosure** is what does the work.

---

## 8. Scope verification

**Validated and shown as such:** subdivision-resolution training on real
1901–2017 IMD data, 36 regions; Ridge backbone, GAT attended output, MDN
predictive distributions, observed rainfall, held-out MAE 86.8 / RMSE 123.9 /
naive baseline 199.7 mm.

**Explicitly marked unvalidated:** panchayat-level accuracy; the residual
downscaling term.

Banner verified live: `top = 0`, `fullWidth = true`, **87 px tall** on desktop
(165 px at phone width), body text 13.5 px — headline-sized, not a footnote, and
not inside an About/Help panel. All required phrases present: *"IMD subdivision
resolution"*, *"36 regions"*, *"1901–2017"*, *"Panchayat-level accuracy has not
been validated"*, *"no real fine-resolution ground truth"*, *"residual … disabled"*.
Language was not softened.

**Prohibited features — all confirmed ABSENT** by regex over rendered `innerText`
in a live browser: farmer feedback controls, live IMD API toggle, fake live
rainfall, panchayat-level prediction claims, validated-elevation claims,
fabricated DEM/topographic data, operational advisory claims.

---

## 9. Known limitations

1. **CDN dependency is a real single point of failure.** With `cdnjs` and Google
   Fonts blocked, three.js does not load and the 3D scene does not render —
   `ReferenceError: THREE is not defined` is still thrown. The page now degrades
   honestly (scope banner intact, real metrics shown, explicit "resource-loading
   failure, not a data problem" notice), but **the visualization itself is
   unavailable offline.** Per the brief no dependency was silently swapped; see
   §10 for the recommendation.
2. **One browser, one GPU.** Chrome 152 on Intel Arc / D3D11 only. Firefox,
   Safari, and software-rendering fallback were not tested.
3. **Headless rendering.** Screenshots were captured and visually inspected, but
   no physical device was used; touch interaction (pinch-zoom, drag-orbit on a
   real touchscreen) is unverified.
4. **Sampling, not exhaustive, in-browser.** Node clicking used a grid raycast
   that reached 7 distinct nodes including Gujarat Region. All 36 nodes were
   exercised in the logic-level smoke test (108 panels), not by real clicks.
5. **No accessibility audit.** Contrast, keyboard navigation and screen-reader
   behaviour were not assessed. The 3D canvas has no keyboard-accessible
   equivalent.
6. Long-session stability, memory growth from the play-loop, and WebGL
   context-loss recovery were not tested.

---

## 10. Final recommendation

**The frontend can be frozen for demo and review use**, with the CDN caveat made
explicit to anyone presenting it.

It faithfully visualizes the evidence that exists: it shows the real fitted
model, marks the identity-attention finding rather than hiding it, discloses the
Gujarat MDN defect rather than smoothing it, keeps the residual disabled with the
reason stated, and puts the validation boundary in a banner that cannot be
missed.

Two items, deliberately **not** actioned here to avoid expanding a verification
task:

1. **Self-contained packaging (recommended).** Vendor `three.min.js` (~600 KB
   minified) and the Plex woff2 subsets into the file or a local `vendor/`
   directory. This removes the only failure mode that breaks the visualization
   and makes the page genuinely archival — which matters for a project whose
   value is reproducibility. Should be done as its own change, then re-verified.
2. Cross-browser and accessibility passes (§9 items 2 and 5).

Neither is a blocker for freezing; item 1 is a blocker for offline demoing.

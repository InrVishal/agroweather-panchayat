# Frontend Freeze Report

**Target:** [index.html](index.html) · **Date:** 2026-09-07
**Status:** **FROZEN — verified in Chrome only, with one documented offline limitation**

Claim boundary: [FRONTEND_SCOPE.md](FRONTEND_SCOPE.md).
No ML file or model artifact was modified.

---

## 1. Environment tested

| | |
|---|---|
| Browser | **Google Chrome 152.0.7977.82**, headless=new |
| Driver | Chrome DevTools Protocol over Node 22's built-in WebSocket |
| GPU / renderer | `ANGLE (Intel, Intel(R) Arc(TM) Graphics (0x00007D55) Direct3D11 vs_5_0 ps_5_0, D3D11)` — hardware, not SwiftShader |
| WebGL | context acquired, `isContextLost() = false` |
| three.js | loaded, **r128** |
| Fonts | IBM Plex Mono / Sans / Sans Condensed — HTTP 200, `document.fonts.check` true |
| Viewports | 1440×900, 1280×720, 768×1024, 390×844 |

**NOT TESTED:** Firefox, Safari, Edge, iOS Safari, Android Chrome, software
rendering, physical touch devices, screen readers, long-session memory, WebGL
context-loss recovery.

---

## 2. Console / network status

| | Result |
|---|---|
| Uncaught exceptions | **0** at every viewport |
| Console errors / warnings | **0** |
| Log errors / warnings | **0** |
| Failed network requests | **0** |
| Inline event handlers in shipped page | **0** |
| External scripts | 1 — pinned `three.js/r128` on cdnjs |
| Credential-like strings | **0** |
| `eval` / `new Function` | **0** (the single grep hit is a comment asserting their absence) |

---

## 3. Automated test result — `node frontend_smoke.js`

**SMOKE PASSED**, 0 console errors.

```
years stepped through     : 93
inspector panels rendered : 108  (all 36 nodes x 3 years)
residual "disabled" shown : 108 of 108
uncertainty section filled: 108 of 108
degenerate MDN flagged    : true
hover tooltip complete    : true
attention list populated  : true
aria-pressed maintained   : true
surface triangles         : 49
mixture weight err        : 0.00e+0
min sigma                 : 0.03 mm
train/test                : 74 / 19 no overlap
bad payloads rejected     : 9 of 9
```

The last line matters most: nine deliberately corrupted payloads (σ ≤ 0, weights not
summing to 1, non-finite prediction, non-finite GAT delta, out-of-range edge and
triangle indices, row-width mismatch, residual silently re-enabled, elevation silently
claimed) were each rejected, with the scene refusing to render. Without these
negatives, "runtime validation exists" would be an untested claim.

A stubbed `THREE` verifies logic only. It cannot verify CDN availability, real
three.js API compatibility, WebGL init, rendering or GPU behaviour — hence the
browser test below is mandatory, not optional.

---

## 4. Browser test result

Composition — the 3D scene is the dominant element at every size:

| Viewport | Scene | % of viewport | Banner | h-scroll | Exceptions |
|---|---|---|---|---|---|
| 1440×900 | 1440×792 | **88%** | 76 px | none | 0 |
| 1280×720 | 1280×612 | **85%** | 76 px | none | 0 |
| 768 | 768×892 | **87%** | 100 px | none | 0 |
| 390 | 390×656 | **78%** | 156 px | none | 0 |

Verified working in the live browser: camera reset / auto-rotate, field and column
toggles, attention mode, amplify aid, year stepping with train/held-out labels
(1916 · test, 1927 · test, 1942 / 1974 / 1999 / 2016 · training), hover tooltip,
click-to-inspect (19 distinct nodes reached by real canvas clicks), MDN canvas
319×172 after selection, uncertainty rows, data-integrity panel not shown on a good
payload.

---

## 5. Screenshot QA

Screenshots were **opened and inspected**, not merely captured; several fixes came
directly from reading them. `shots/`: `desktop-1440x900`, `desktop-node-selected`,
`desktop-attention-mode`, `desktop-amplify-aid`, `laptop-1280x720`, `narrow-768`,
`phone-390`, `cdn-blocked`. Layout coordinates were also measured programmatically —
that is how the inspector-under-banner defect was found, since it was invisible to
eyeballing.

---

## 6. Data provenance verification

Punjab / 1916 recomputed from `model_artifacts.npz` alone and compared with the live
browser:

| | Recomputed | Browser |
|---|---|---|
| Ridge | 654.0 mm | 654.0 mm |
| GAT contribution | +0.31 mm | **+0.31 mm** |
| Combined | 654.3 mm | 654.3 mm |
| Observed | 588.4 mm | 588.4 mm |
| Monsoon (JJAS) | 527.6 mm | 527.6 mm |

The GAT figure previously displayed **+0.30**, because it was derived by subtracting
two values stored at 0.1 mm — up to 0.05 mm of quantisation on a ~0.3 mm quantity.
It now ships as its own 3-decimal array. Used as a verification reference only; not
hardcoded into the UI.

---

## 7. Attention verification

- Self-attention **99.99%** (per-node 99.984%), neighbour total **1.57 × 10⁻⁴**
- Max off-diagonal edge weight **5.0 × 10⁻⁵**
- GAT contribution across all 93 years × 36 nodes: **max 1.471 mm, mean 0.570 mm**
- Real neighbour weights surfaced in inspection mode (Coastal Andhra Pradesh
  3.86 × 10⁻⁵, Jharkhand 3.75 × 10⁻⁵, Orissa 3.39 × 10⁻⁵, …)

Edges render at opacity 0.055 and are almost invisible — the scientific result, not a
rendering weakness. **AMPLIFY — INSPECTION AID**: OFF by default (verified), and
toggling it left all six headline model values byte-identical (verified in-browser).

---

## 8. Residual status

**No elevation data was acquired or validated. The elevation-based residual therefore
remains disabled.** No DEM, `.tif`, elevation column, or elevation key exists. The
prediction chain shows `Residual term — disabled` on **108 of 108** inspector states
and **every node reached by real clicks**, above a panel giving the reason (lat/lon
offsets failed their permutation test, scrambled coordinates scoring better at
p = 0.96, and worsened unseen subdivisions by 119 mm).

---

## 9. MDN defect

Gujarat Region carries a degenerate component — **σ ≈ 0.03 mm at ≈1.4% weight**, on
the `reg_covar = 1e-3` variance floor. Rendered, labelled `degenerate`, and described
as a fitted-model artifact rather than genuine bimodality. Not removed; the MDN was
not altered.

---

## 10. Responsive verification

Recomposed rather than shrunk. Below 860 px the inspector stops overlaying and stacks;
controls, legend and time scrubber leave the canvas to become real rows. The canvas
flexes to take remaining height. No horizontal scroll at any tested width. The
earlier failure classes — a 46 px collapsed inspector, a 980 px desktop layout on
mobile, the inspector rendering underneath the banner — are all gone and each is now
covered by a measured assertion.

---

## 11. Known limitations

1. **CDN / offline.** three.js and IBM Plex are externally hosted. With both blocked:
   `ReferenceError: THREE is not defined`, and the page shows **3D VISUALIZATION
   UNAVAILABLE** — *"Required visualization dependency could not be loaded. Model data
   is not necessarily missing"* — while real metrics (86.8 / 123.9 / 199.7 mm,
   99.99%, 5.0e-5), the banner and all scope text stay intact. **No fallback CDN is
   fetched. Offline support is not claimed.** Vendoring three.js locally is a separate
   deployment change, deliberately not done here.
2. **Accessibility.** Baseline only (semantic buttons, focus-visible outlines,
   `aria-pressed`, labelled slider, focusable canvas with description, all numbers
   available as text). **No WCAG conformance is claimed**; contrast, screen readers
   and full keyboard journeys are untested.
3. **Cross-browser.** Chrome 152 only. Everything else is untested — see §1.
4. **Touch.** Unverified. Pointer events are used throughout so touch support is
   architecturally reachable, but no touch behaviour is claimed.
5. **Sampling.** In-browser node inspection reached 19 of 36 nodes by raycast clicks;
   all 36 are covered by the smoke test's 108 inspector states.
6. Long-session memory and WebGL context-loss recovery untested.

---

## 12. Change control

`index.html` regenerated and confirmed **byte-identical**
(`md5 a363da069c828a7b8fe32f0fa871c755`) — it is generated by `build_frontend.py`,
never hand-edited, and contains no test fixture.

**Model metrics unchanged: 86.8099 / 123.9227 / 199.6597.**
`train_model.py`, `residual_test.py`, `resolution_test.py` and `model_artifacts.npz`
are untouched (mtimes predate this work; `git status` shows no modification).

Files changed by this pass:

| File | Change |
|---|---|
| `frontend_template.html` | runtime validation + data-integrity panel; safe DOM construction; uncertainty section; tooltip gains year and train/held-out; legend gains held-out key; focus/aria; `ramp()` no longer allocates per frame; dead buggy `css` helper removed; GAT row uses `gatDelta` |
| `build_frontend.py` | emits `gatDelta` at 3 dp; reports GAT contribution range |
| `index.html` | regenerated |
| `frontend_smoke.js` | tracking mini-DOM; 9 negative validation tests; assertions for uncertainty, tooltip completeness, aria-pressed, gatDelta |
| `frontend_browser_check.js` | probes for data integrity, a11y, security surface, uncertainty; probe accepts only real subdivision names |
| `FRONTEND_SCOPE.md`, `FRONTEND_FREEZE.md` | this documentation |

Not committed — reported only, as instructed. `shots/` and `browser_results.json` are
verification evidence, not deliverables. A stray temp file (`_check.js`) was removed.

---

## 13. Recommendation

**The frontend can be frozen.** It renders the real fitted model, shows the
identity-attention finding rather than concealing it, discloses the Gujarat MDN defect
rather than smoothing it, keeps the residual disabled with the reason stated, invents
no geography or elevation, refuses to render a payload that fails validation, and puts
the validation boundary in a banner that cannot be missed.

Outstanding, each as its own change: (1) vendor the CDN assets for offline use;
(2) cross-browser pass; (3) accessibility audit; (4) touch verification.

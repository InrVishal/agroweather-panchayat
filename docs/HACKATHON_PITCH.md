# SIH26074 — 10-slide judge pitch

**Product:** AgroWeather Panchayat  
**Problem statement:** Downscaling of Weather Forecast from Block Level to Panchayat Level, for Agro-Meteorological Advisory Services.

Do not read unverified skill numbers. Metrics below are from this repository’s analyses.

---

## SLIDE 1 — Problem

Farmers do not decide at the scale of a 0.25° grid cell (~700 km²).

They decide at the **Panchayat**.

Irrigation, spraying, sowing, fertiliser and harvest all depend on **whether it will rain here**, not on a district or block average.

---

## SLIDE 2 — Why block / coarse forecasts are insufficient

A 0.25° cell contains on the order of **fifty Gram Panchayats**.

Within-cell rainfall spread, on held-out JJAS 2025 data, moves from about **2.39 mm to 21.64 mm** as forecast intensity increases (~9×).

A single cell-mean number hides the decision.

---

## SLIDE 3 — Insight

**Point prediction is not enough.**

Agricultural decisions are threshold decisions:

- Will rain exceed 10 mm (skip irrigation)?
- 25 mm (hold spray)?
- 50 mm (protect harvest / heavy-rain watch)?

That requires a **predictive distribution**, not a false precise millimetre.

---

## SLIDE 4 — Real data architecture

Verified in this project:

- **Observations:** Karnataka NWDP / KSNDMC gauges (point truth at gauges only)
- **Forecasts:** NOAA GFS 0.25° and **ECMWF IFS 0.25°** (semantics verified)
- **Terrain:** ETOPO 2022
- **Historical benchmark:** IMD 0.25° rainfall — **interpolated, not Panchayat ground truth**

Pipeline: raw → QC → temporal/spatial alignment → forecast baseline → (research) distributional model → thresholds → advisory → GIS app.

---

## SLIDE 5 — Scientific validation

| Gate | Result |
|---|---|
| Forecast semantics (GFS, ECMWF) | **PASS** |
| ECMWF lead-1 vs gauges | MAE **8.045** mm/day · RMSE **16.396** · corr **0.644** |
| GFS lead-1 vs gauges | MAE 8.379 · RMSE 18.883 · corr 0.505 |
| 0.25° information-value (`R_oos`) | **FAIL** (ECMWF **−2.94%**) |
| Panchayat model | **Not validated** |
| Panchayat GIS polygons | **Not held** |

ECMWF is a **better cell-mean forecast** than GFS. It is **not** a validated Panchayat downscaler.

---

## SLIDE 6 — Why GFS / ECMWF 0.25° static downscaling failed

The within-cell error term is `w = y − ȳ`.

It **contains no forecast**. Changing GFS → ECMWF improved the cell mean (MSE −32.2%) and left the sub-grid term **bit-identical**.

A better 0.25° model cannot, by construction, add static sub-grid information.

**We do not claim Panchayat skill we did not measure.**

---

## SLIDE 7 — Distributional approach

What *does* transfer: **spread**.

- σ scales with forecast rainfall intensity
- Held-out Gaussian NLL improved by **+0.278 nats/observation** vs constant σ
- Point-pattern R² remains **0.0225** (poor)

So: **distributional forecasting is promising and not yet fully validated.**

Next experiment (not rushed for the demo):  
`σ = f(P)` vs `σ = f(P + dynamic forecast state)` — **before** an MDN.

MDN is on the architecture as a **planned research component**.

---

## SLIDE 8 — Product demo

AgroWeather Panchayat:

1. Map-first dashboard (Karnataka gauges, real names)
2. India → State → District → Block → Panchayat
3. Real Data: ECMWF **cell** sample + provenance
4. Honest empty states for Panchayat forecast, probabilities, advisory
5. Demo scenario: labelled **NOT A LIVE FORECAST** walkthrough of uncertainty → thresholds → advisory

Honesty is the product.

---

## SLIDE 9 — Future higher-resolution pathway

Research roadmap — **not yet deployed**:

Higher-resolution NWP  
→ information-value validation (pre-registered gate)  
→ difference-aware GAT  
→ MDN  
→ Panchayat-level predictive distribution  
→ GIS polygons from verified LGD/cadastral data

No polygon is fabricated in the meantime.

---

## SLIDE 10 — Impact

Extension officers get a **decision surface**, not a fake millimetre:

- Real forecasts where they exist
- Explicit uncertainty where the science is unfinished
- Advisory rules ready to connect the moment a distribution validates

Closing line:

> Rather than fabricate precision we cannot validate, our system makes uncertainty explicit and builds the Panchayat forecasting layer on verified forecast information.

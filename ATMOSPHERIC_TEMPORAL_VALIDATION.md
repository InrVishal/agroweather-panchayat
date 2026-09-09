# Atmospheric phase — temporal and spatiotemporal validation

**Date:** 2026-09-08 · `atmospheric-1.0.0`, seed `20260907`
All values in **mm/day**. **HISTORICAL GENERALISATION — NOT FORECASTING.**

The split was **declared in [ATMOSPHERIC_PHASE_PLAN.md](ATMOSPHERIC_PHASE_PLAN.md) §7 before
any model was fitted**: train ≤ 2020, validate 2021–2022, **test ≥ 2023**. The test years
were not tuned on, and no model, feature or hyperparameter was changed after seeing them.

Train = 951,583 station-days · Test = 328,546 station-days.

---

## 1. Why this section decides the phase

The hypothesis is that **time-varying** atmospheric state supplies the regime information
static geography lacks. The spatial tests hold time fixed and vary location. Only these
tests vary time — so this is where a hypothesis about temporal information has to earn its
keep.

---

## 2. Temporal holdout (train ≤ 2020, test ≥ 2023)

| Model | MAE | RMSE | bias | corr | vs A2 |
|---|---|---|---|---|---|
| A0 coarse only (`prate`) | **9.534** | 20.86 | +2.569 | 0.222 | −0.814 |
| A1 coarse + offset | 10.120 | 20.74 | +1.294 | 0.222 | −0.228 |
| A2 coarse recalibrated | 10.348 | 20.66 | +0.973 | 0.222 | 0.000 |
| **B + terrain (control)** | **9.426** | 19.26 | +1.075 | 0.425 | −0.922 |
| C + atmospheric state | 10.680 | 20.10 | −0.415 | 0.314 | **+0.332** |
| D + terrain + atmosphere | 9.621 | 18.76 | −0.010 | 0.468 | −0.727 |
| **E IDW from training gauges** | **4.402** | **11.08** | +0.047 | **0.852** | −5.946 |

- Best model is **B — terrain only**. vs best baseline A0: **−0.109 mm/day (1.1%)**
- **Atmosphere beyond terrain (D − B): +0.195 mm/day — atmosphere makes it WORSE**
- **C (atmosphere without terrain) is +0.332 worse than the calibrated baseline**
- vs IDW: **+5.023 mm/day worse** — IDW is **53% better**

## 3. Spatiotemporal holdout — unseen block **and** unseen year

The closest available proxy to "new panchayat + future weather".

| Model | MAE | RMSE | corr | vs A2 |
|---|---|---|---|---|
| A0 coarse only | **9.534** | 20.86 | 0.222 | −0.835 |
| A2 coarse recalibrated | 10.370 | 20.69 | 0.216 | 0.000 |
| **B + terrain (control)** | **9.442** | 19.40 | 0.409 | −0.928 |
| C + atmospheric state | 10.759 | 20.30 | 0.284 | **+0.389** |
| D + terrain + atmosphere | 9.701 | 18.98 | 0.445 | −0.669 |
| **E IDW** | **5.611** | **13.25** | **0.781** | −4.758 |

- Best model again **B — terrain only**. vs best baseline: **−0.092 mm/day (1.0%)**
- **Atmosphere beyond terrain: +0.259 mm/day — worse again**
- vs IDW: **+3.831 worse**

---

## 4. The result, stated plainly

**Atmospheric state helps slightly across space and hurts across time.**

| Regime | D − B (atmosphere beyond terrain) |
|---|---|
| Spatial block holdout | **−0.194** (helps) |
| Leave-cell-out | **−0.248** (helps) |
| **Temporal holdout** | **+0.195** (hurts) |
| **Spatiotemporal holdout** | **+0.259** (hurts) |

**This is exactly backwards for the hypothesis.** A covariate set whose value is that it
varies *in time* should earn its largest gain when the test period is unseen. Instead it
loses its small spatial gain and turns negative the moment the years change.

The most economical explanation: within a fixed set of years, the atmospheric fields act
partly as a **year/season fingerprint** — 2.5° fields are nearly uniform over Karnataka, so
across stations on the same day they mostly encode *which day it is*. Under spatial CV every
test day is also a training day, so that fingerprint is available and mildly useful. Under
temporal CV the test days are new, the fitted relationship does not carry over, and the extra
parameters cost more than they return.

**The best model under both temporal tests is terrain alone** — the covariate set this
project already declared closed.

---

## 5. A bug this section caught

The first run reported **IDW MAE 0.010 with correlation 1.000** on the temporal holdout.

That is impossible, and it was my error. `idw_daily` built its source set from stations
appearing in training rows. Under a *spatial* split the held-out station is genuinely absent,
so no guard was needed. Under a *temporal* split **every station appears in training on other
days**, so each test station became its own zero-distance neighbour and IDW returned the
answer.

Fixed by excluding self-matches **by station index rather than by distance** — a distance
threshold would not be robust to co-located gauges. All IDW figures above are post-fix.

Had the temporal holdout not been run, this bug would never have surfaced; had the number
been merely flattering rather than impossible, it might have been believed. The buggy output
is preserved as `atmospheric_run_BUGGY_idw.txt`.

---

## 6. Honest reading of the correlation gain

One result survives every regime: **correlation roughly doubles**, 0.22 → 0.41–0.47, and
RMSE falls from 20.7 to 18.8–19.4, including under spatiotemporal holdout.

So the models genuinely capture real structure that the coarse field misses, and they do it
on unseen ground in unseen years. That is not nothing.

But it is **terrain**, not atmosphere, that delivers it — B reaches corr 0.409–0.425 on its
own — and it does not convert into usable MAE against an honest baseline: **1.0–1.1%**.
RMSE and correlation reward getting large events approximately right; MAE on a 56.6%-zero
target is dominated by the many small days. Reporting the correlation gain without the MAE
result would misrepresent what the model can do.

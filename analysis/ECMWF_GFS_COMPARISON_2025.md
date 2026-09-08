# GFS vs ECMWF — matched comparison, JJAS 2025

**Date:** 2026-09-08 · Script: `analysis/ecmwf_decomposition_2025.py` ·
Machine-readable: `analysis/ECMWF_ERROR_DECOMPOSITION_2025.json`
Companion: [ECMWF_ERROR_DECOMPOSITION_2025.md](ECMWF_ERROR_DECOMPOSITION_2025.md)

**No model was trained.** Both columns use the same observations, the same alignment, the
same spatial aggregation, the same error definitions, the same split and the same
pre-registered criterion. The decomposition functions are **imported** from the GFS
analysis, not reimplemented, so ECMWF cannot be flattered by a redefinition of error.

Primary alignment: **IMD convention** (gauge date D = 03:00 UTC D−1 → 03:00 UTC D).
Error = `observed − forecast`, so a positive bias means the forecast is too dry.

---

## 1. Head-to-head, lead 1

| | **NOAA GFS** | **ECMWF IFS** | change |
|---|---|---|---|
| Resolution | 0.25° | 0.25° | — |
| Station-days | 89,177 | 89,177 | — |
| **Lead-1 MAE** | 8.379 | **8.045** | **−0.334** |
| **Lead-1 RMSE** | 18.883 | **16.396** | **−2.486** |
| **Lead-1 bias** | +2.461 | **+0.868** | **−1.593** |
| **Lead-1 correlation** | 0.505 | **0.644** | **+0.140** |
| Forecast mean at gauge cells | 6.845 | 8.438 | (observed 9.306) |
| **Total MSE** | 356.549 | **268.830** | **−87.720 (−24.6%)** |
| **Within-cell MSE** | 83.789 | **83.789** | **±0.000** |
| **Cell-mean MSE** | 272.760 | **185.041** | **−87.720 (−32.2%)** |
| Systematic cell bias MSE | 46.398 | 31.533 | −14.865 |
| **Cell-mean transient MSE** | 226.362 | **153.508** | **−72.854 (−32.2%)** |
| Within-cell transient MSE | 73.692 | 73.692 | ±0.000 |
| Within-cell persistent MSE | 10.097 | 10.097 | ±0.000 |
| **Cell-mean share of total MSE** | **76.5%** | **68.8%** | −7.7 pp |
| **Within-cell share of total MSE** | 23.5% | **31.2%** | +7.7 pp |

---

## 2. Question A — is ECMWF a better forecast of the cell mean?

# YES, substantially.

ECMWF reduces the cell-mean MSE by **32.2%** (272.760 → 185.041 mm²) and the cell-mean
*transient* term — the largest single component of the whole budget — by the same 32.2%
(226.362 → 153.508 mm²). Correlation against gauges rises from 0.505 to 0.644, RMSE falls
by 2.49 mm/day, and the dry bias shrinks from +2.461 to +0.868 mm/day.

This is a real, large improvement, and it is what the hypothesis predicted: at equal
resolution, a better model gives a better estimate of cell-average precipitation.

**ECMWF is the better baseline forecast for this project.** That conclusion stands on its
own and is independent of everything below.

---

## 3. Question B — does ECMWF supply more predictable within-cell information?

# NO — and it cannot, by construction.

**The within-cell branch of this decomposition is identical to the last decimal place:**

```
Within-cell MSE            GFS 83.78886636890807   ECMWF 83.78886636890807
Within-cell persistent     GFS 10.097              ECMWF 10.097
Within-cell transient      GFS 73.692              ECMWF 73.692
Out-of-sample MSE removed  GFS -6.0285             ECMWF -6.0285
```

That is not a coincidence and not a bug. It is algebra. The within-cell deviation is

```
w  =  y_i  −  ȳ_(c,t)          (gauge value minus the mean of the gauges in its own cell-day)
```

which contains **no forecast term at all**. The forecast enters only the cell-mean
component `m = ȳ − f`. So changing the forecast source can move error **only** between
`m`-derived quantities; the entire sub-grid branch, and the station-persistent structure
that a static downscaler would exploit, is invariant to it.

**Consequence, and it is the important one:** *no operational forecast at 0.25°, however
skilful, can increase the sub-grid signal available to a static per-location downscaler.*
This generalises the JJAS 2025 GFS finding from "GFS is insufficient" to "the sub-grid
ceiling is a property of the gauge field, not of the NWP model."

**A better forecast makes the downscaling ratio worse, not better.** Because ECMWF shrinks
the denominator while the recoverable numerator is fixed, the within-cell share *rises*
from 23.5% to 31.2% and the registered `R_oos` moves from −2.25% to **−2.94%**. The forecast
improved; the downscaling case got weaker.

---

## 4. The pre-registered gate

Criterion, fixed before any of these numbers existed
([DECISION_CRITERION_PREREGISTERED.md](DECISION_CRITERION_PREREGISTERED.md), git `eaed791`)
and **not changed after seeing the ECMWF result**:

> **PROCEED if `R_oos` ≥ 10% of MSE_total.**

| Measurement (primary alignment) | GFS | ECMWF | vs threshold |
|---|---|---|---|
| **`R_oos`, registered split (Jun–Jul → Aug–Sep)** | −2.25% | **−2.94%** | **fails** |
| `R_oos`, best-case interleaved split | +2.27% | +2.91% | fails |
| MAE change from the best-case correction | +0.315 (worse) | +0.163 (worse) | fails |
| Reachable by terrain-like static predictors | 0.103% | **0.132%** | fails |
| Alternative alignment, registered split | −1.98% | **−2.30%** | fails |

Every variant, under both alignments, for both forecast sources, is far below 10%, and
both registered measurements are **negative** — the correction actively harms.

---

## 5. Station structure and terrain — unchanged, as expected

Both are forecast-invariant for the same algebraic reason, and the measured values confirm
it to four decimals:

| Diagnostic | GFS | ECMWF |
|---|---|---|
| corr(odd days, even days) | +0.8967 | +0.8967 |
| corr(Jun–Jul, Aug–Sep) | +0.6413 | +0.6413 |
| Offset SD, early → late | 4.503 → 2.467 | 4.503 → 2.467 |
| Offset SD vs sampling-noise expectation | 3.178 vs 0.832 | 3.178 vs 0.832 |
| Best terrain R² (elevation relief) | 0.0455 | 0.0455 |

Persistent per-station structure is real (interleaved correlation 0.897, offsets ~4× larger
than sampling noise could produce) but **not stationary across the season**, and terrain
explains ~4.6% of it. Neither fact depends on which forecast is used.

**Correct wording throughout:** *within-cell variability not represented by the forecast
grid*. Never "irreducible".

---

## 6. Decision table

| Source | Forecast semantics | Information value (sub-grid) | Cell-mean quality |
|---|---|---|---|
| **NOAA GFS 0.25°** | **PASS** | **FAIL** (`R_oos` −2.25%) | baseline |
| **ECMWF IFS 0.25°** | **PASS** | **FAIL** (`R_oos` −2.94%) | **better — cell-mean MSE −32.2%** |

---

## 7. What this does and does not license

**Do not claim** ECMWF solves the spatial-resolution problem — both sources are 0.25°, and
the resolution never changed. **Do not claim** ECMWF is better because it is ECMWF, because
its Ghats rainfall is larger, or because the probe passed. The only ground for the
statements in §2 is the quantitative decomposition.

**Do claim**, because it is measured: ECMWF is a materially better forecast of 0.25°
cell-average rainfall over Karnataka in JJAS 2025 — 32.2% less cell-mean MSE, correlation
0.644 vs 0.505, bias +0.868 vs +2.461 mm/day.

**And state the limit plainly:** that improvement does not create Panchayat-level skill,
because the part of the error a Panchayat-level downscaler would have to explain is
untouched by it.

**Scope.** `R_oos` bounds **static per-location** predictors — anything computable from a
site's fixed attributes. A downscaler using *forecast-dependent* sub-grid predictors is not
bounded by the identity in §3, and the improved ECMWF state might in principle drive such
predictors better. That is a different experiment, it is not what was pre-registered, and
this project has already measured terrain×flow interactions as failing permutation tests.
It should not be started on the strength of a hypothesis.

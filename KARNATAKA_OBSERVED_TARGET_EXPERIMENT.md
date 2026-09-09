# Karnataka observed-target experiment — method

**Date:** 2026-09-08 · Implementation: `KARNATAKA_OBSERVED_TARGET_TEST.py`
(`karnataka-observed-1.0.0`, seed `20260907`) · Raw output: `karnataka_observed_run.txt`

**This is HISTORICAL SPATIAL GENERALISATION, not forecasting.** Every covariate is
time-invariant geography and the target is a single observed year. Nothing here predicts a
future value, and no result may be described as forecast skill.

---

## 1. Target

For each station *s*:

```
target(s) = observed annual rainfall 2023 at gauge s, in mm
```

Direct gauge readings. **Stations are never aggregated into an "observed grid".** Building
one would require interpolation — recreating the very process ([Shepard IDW from ≤4 gauges])
that this experiment exists to test against. Predictions are made *for individual stations*
and scored against *that station's own reading*.

3,504 stations, 292 IMD cells, median 11 gauges per cell.

---

## 2. Models

Every model predicts a station's rainfall as `coarse component + residual`.

| | Model | Coarse component | Residual covariates |
|---|---|---|---|
| **A0** | raw coarse | IMD 0.25° cell value for 2023 | none |
| **A1** | offset-corrected coarse | cell value + constant fitted on training | none |
| **A2** | **recalibrated coarse** | `a·cell + b`, fitted on training | none |
| **B** | + terrain | A2 | `elev_mean, elev_std, elev_relief, slope_mag, laplacian` |
| **C** | + terrain × flow | A2 | `aspect_cos, aspect_sin, upslope, w_orog, curv_flow, upwind_rise_50, upwind_rise_100, land_fetch` |
| **D** | + both | A2 | B ∪ C |
| **E** | **IDW from training gauges** | — | — |

Estimator: `G.ridge_fit` — standardised Ridge, unpenalised intercept, α = 10. Design matrix
from `G.covariate_block`, including each covariate's interaction with the coarse rainfall
level. **Identical to the failed experiment.** No new covariate, no tuning, no search.

### Why A1 and A2 are mandatory

The IMD cell value sits about **127 mm above the gauge mean** in 2023 (§5). A model given a
free intercept absorbs that offset and beats the *raw* baseline while containing **no spatial
information whatever**. Reporting `D vs A0` would therefore overstate the result by a factor
of roughly four.

A2 gives the baseline the same freedom the models have. **It is the fair reference, and it
makes the test strictly harder.** Both are reported so the split between calibration and
spatial skill is visible.

### Why model E is a genuinely different baseline this time

In the gridded experiment, IDW beat every physical model — unsurprisingly, since **the target
had itself been produced by inverse-distance interpolation**, so IDW was reproducing the
target's own generating process rather than competing with it.

Here the target is a direct gauge reading and IDW is an honest competitor: for each held-out
station, interpolate from **training gauges only** (k = 6, power 2). The held-out station's
own value is never available to it. **This is the first fair IDW comparison in the project.**

---

## 3. Validation

Stations are spatially correlated, so **no random station split is used anywhere.**

| Regime | Construction | Question |
|---|---|---|
| **Spatial block CV** | 85 contiguous 0.5° blocks, assigned to 5 folds. Train 2,731–2,935, test 569–778 | can it predict a region it never saw? |
| **Leave-cell-out** | whole 0.25° cells held out, 5 folds | the panchayat case: predict where **no gauge** was seen |
| **Leave-region-out** | hold out all Ghats+coastal stations (836); then all interior stations (2,668) | does **one** physical relationship transfer between regimes? |
| **Replication** | repeat block CV at 0.25° and 1.0° blocks | does the result survive an arbitrary methodological choice? |

Held-out rainfall never enters feature construction, standardisation, calibration or
fitting: A1/A2 coefficients, ridge weights, and standardisation means/scales are all fitted
**inside each training fold**.

Regions are defined by district name (`UDUPI, DAKSHINA KANNADA, UTTARA KANNADA, KODAGU,
CHIKKAMAGALURU, SHIVAMOGGA, HASSAN`). District is used **only to construct the holdout** and
is never a model input.

---

## 4. Permutation test

For each covariate: scramble its values **across stations**, preserving the marginal
distribution exactly, and refit under spatial block CV. 40 scrambles.

```
p = (#{scrambled MAE <= real MAE} + 1) / (n_perm + 1)
```

Low p ⇒ the real covariate beat almost every scramble ⇒ it carries transferable spatial
signal. High p ⇒ scrambling did not hurt, or helped ⇒ no signal.

Station-level scrambling — not the cell-level scrambling used in the gridded experiment,
because covariates now vary *within* cells, which is the entire point.

---

## 5. Independence check (run first, as a gate)

Comparing the KSNDMC cell mean against the IMD gridded value for the 248 cells with ≥5
gauges:

| | |
|---|---|
| Correlation | **0.9576** |
| IMD − gauge mean | **bias +127.0 mm, MAE 173.2 mm** |
| Gauge cell-mean spread | 692.6 mm |

**Predeclared stop rule:** if r > 0.98 **and** MAE < 50 mm, the same gauges are driving both
fields and the experiment stops. **Not triggered.**

The two fields disagree by 173 mm on average, with the gridded product running systematically
**127 mm wetter** than the gauges beneath it. The gauge target therefore carries information
the gridded product does not.

**Independence is supported, not proven.** IMD4 draws 5,840 of its 6,955 stations from state
government networks, and station-level overlap cannot be ruled out from published
documentation. The honest rating remains **B**. Two structural arguments limit the damage:
the within-cell *deviations* among 11 gauges cannot be present in a field built from ≤4
gauges up to 167 km away; and any overlap inflates the coarse baseline, making a PASS
*harder*, not easier.

---

## 6. Leakage guard

`KARNATAKA_OBSERVED_TARGET_TEST.py` raises `SystemExit` if any banned name reaches the
covariate set:

```
lat, lon, dlat, dlon, cell, cid, yidx, year, district, taluk, kgis,
station, rain, coarse, coarse_lat, coarse_lon, coarse_y, unit_key, y, dist_edge
```

Every covariate is additionally reported with its correlation against latitude, longitude
and the coarse value. A physical field is *allowed* to correlate with geography — the Ghats
really are in the west — but it must still survive spatial holdout, and the correlations are
printed so a reader can judge which features are close to being coordinates. Two are worth
watching: `land_fetch` (r = **0.856** with longitude) and `elev_mean` (r = **−0.629** with
the coarse value).

---

## 7. Acceptance criteria, fixed in advance

A PASS requires **all** of:

1. beats coarse-only on spatially held-out stations;
2. survives geographic block holdout;
3. survives permutation testing;
4. not caused by one small region or a few stations;
5. does not use location identity;
6. adds information beyond IDW;
7. physically interpretable.

A tiny improvement is not a breakthrough. Results: [KARNATAKA_OBSERVED_TARGET_RESULTS.md](KARNATAKA_OBSERVED_TARGET_RESULTS.md).

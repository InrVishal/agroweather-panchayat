# Atmospheric phase — spatial validation

**Date:** 2026-09-08 · `atmospheric-1.0.0`, seed `20260907` · Raw: `atmospheric_run.txt`
Target: **daily** JJAS gauge rainfall, 1,054 stations, 1,514,369 station-days, 2013–2025.
All values in **mm/day**.

**HISTORICAL ATMOSPHERIC-STATE SPATIAL GENERALISATION — NOT FORECASTING.**

---

## 1. Models

| | Coarse component | Residual covariates |
|---|---|---|
| **A0** | NCEP `prate`, raw | none |
| **A1** | `prate` + fitted offset | none |
| **A2** | `prate` linearly recalibrated | none |
| **B** | A2 | terrain only (**the control**) |
| **C** | A2 | atmospheric state only |
| **D** | A2 | terrain + atmosphere |
| **E** | — | IDW from training gauges, same day |

Ridge, standardised, unpenalised intercept, α = 10, explicit `coarse + residual`. All
predictions clipped at zero, identically for every model including baselines.

**Two references are reported.** A2 is the calibrated baseline; **A0 is the best baseline**
in this phase, because linear recalibration minimises squared error while MAE is reported on
a target that is 56.6% zeros. Quoting only "vs A2" would inflate every result by ~0.9 mm/day.
The honest number is **vs best baseline**.

---

## 2. Spatial block holdout — 87 contiguous 0.5° blocks, 5 folds

| Model | MAE | RMSE | bias | corr | vs A2 |
|---|---|---|---|---|---|
| A0 coarse only (`prate`) | **9.977** | 20.68 | +1.641 | 0.208 | −0.891 |
| A1 coarse + offset | 10.809 | 20.63 | +0.015 | 0.206 | −0.059 |
| A2 coarse recalibrated | 10.868 | 20.58 | +0.005 | 0.203 | 0.000 |
| B + terrain (control) | 10.089 | 19.60 | +0.080 | 0.361 | −0.778 |
| C + atmospheric state | 10.552 | 20.24 | +0.014 | 0.269 | −0.315 |
| **D + terrain + atmosphere** | **9.895** | 19.27 | −0.095 | **0.399** | −0.973 |
| **E IDW from training gauges** | **6.377** | **14.76** | −0.052 | **0.714** | −4.490 |

- **D vs best baseline (A0): −0.082 mm/day** — 0.8%
- **D vs IDW: +3.518 mm/day worse** — IDW is **36% better**
- **Atmosphere beyond terrain (D − B): −0.194 mm/day**

## 3. Leave-cell-out — whole 0.25° cells held out, 5 folds

| Model | MAE | corr | vs A2 |
|---|---|---|---|
| A0 coarse only | **9.977** | 0.208 | −0.898 |
| A2 coarse recalibrated | 10.875 | 0.201 | 0.000 |
| B + terrain | 10.172 | 0.350 | −0.703 |
| C + atmospheric state | 10.546 | 0.269 | −0.328 |
| **D + terrain + atmosphere** | **9.924** | 0.396 | −0.951 |
| **E IDW** | **5.759** | **0.759** | −5.116 |

- **D vs best baseline: −0.053 mm/day**
- **D vs IDW: +4.165 mm/day worse** — IDW **42% better**
- Atmosphere beyond terrain (D − B): **−0.248 mm/day**

## 4. Leave-region-out

| Held out | A2 | B terrain | D terrain+atmos |
|---|---|---|---|
| **Ghats + coast** (317 stations) | 16.693 | **16.497** (−0.197) | 17.062 (**+0.368**) |
| **interior** (737 stations) | 15.092 | **11.725** (−3.367) | 12.086 (−3.006) |

**Terrain alone (B) beats terrain + atmosphere (D) in both directions.** Holding out the
Ghats, adding atmospheric state makes the model **worse than the coarse baseline**.

This is the same regional non-transfer the terrain phase found, and atmospheric state does
not repair it — it makes the harder direction slightly worse.

---

## 5. What the spatial tests show

**One genuine, reproducible gain: correlation.** Across every spatial regime, adding terrain
and atmosphere lifts correlation from ~0.20 to ~0.40 and cuts RMSE from 20.6 to 19.3. The
models are capturing real structure — this is not noise.

**But almost none of it converts to MAE against an honest baseline.** Against A0 the gain is
**0.082 mm/day (0.8%)** under block holdout and **0.053 (0.5%)** under leave-cell-out. On a
target averaging 8.28 mm/day this is not a usable improvement.

**And interpolation dominates.** IDW reaches MAE 5.76–6.38 with correlation 0.71–0.76,
against the best physical model's 9.90 and 0.40. **Interpolating from nearby gauges on the
same day is 36–42% better than every physical model tested.**

That result is not surprising once stated plainly: daily rainfall is produced by a specific
weather system passing over a specific place, and a gauge 10 km away observes that system
directly, while a 2.5° reanalysis and a static DEM can only describe the conditions under
which rain is likely. **Where a nearby gauge exists, nothing here beats reading it.**

The panchayat problem is precisely the case where one does not exist — and for that case the
relevant comparison is against the coarse baseline, where the gain is 0.8%.

---

## 6. Leakage audit

The interaction terms carrying the hypothesis are clean:

| Covariate | r(lat) | r(lon) | r(coarse) | r(target) |
|---|---|---|---|---|
| `upslope_day` | −0.029 | −0.027 | 0.011 | 0.028 |
| `w_orog_day` | −0.028 | −0.028 | 0.010 | 0.027 |
| `qflux_orog` | −0.028 | −0.028 | 0.008 | 0.027 |
| `aspect_cos_day` | −0.048 | −0.031 | 0.009 | 0.048 |
| `curv_day` | −0.039 | 0.006 | 0.001 | −0.002 |

Maximum |r| with a coordinate is **0.048** — far cleaner than the terrain phase, where
`land_fetch` reached **0.856** with longitude. These features cannot act as a spatial lookup.

Static terrain retains the expected geographic correlation (`elev_mean` r(lat) = −0.381,
r(lon) = 0.324) — legitimate, since the Ghats really are in the west, but it is why terrain
must still clear spatial holdout.

The raw atmospheric fields correlate with the coarse field as physics requires
(`pwat` r = 0.518, `q850` r = 0.467, `w500` r = −0.530): moist, ascending days are the rainy
ones in the reanalysis too. That is coherence, not leakage — the coarse field is an input,
not the target.

No banned covariate reached any model; the guard is enforced in code and raises.

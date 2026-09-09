# Karnataka observed-target experiment — results

**Date:** 2026-09-08 · `karnataka-observed-1.0.0`, seed `20260907`
Raw output: `karnataka_observed_run.txt` · JSON: `karnataka_observed_results*.json`
Method: [KARNATAKA_OBSERVED_TARGET_EXPERIMENT.md](KARNATAKA_OBSERVED_TARGET_EXPERIMENT.md)

All MAE / RMSE in mm of annual rainfall. 3,504 stations, 292 IMD cells, year 2023.

---

## 1. Structure available to explain

| | |
|---|---|
| Within-cell deviation std | **328.2 mm** |
| Between-cell std | 769.8 mm |
| Share of variance within cells | **15.4%** |
| Median absolute within-cell deviation | 120.9 mm |

Real, measured, and large. Two gauges in the same 0.25° cell typically differ by ~121 mm.

---

## 2. Spatial block holdout (0.5° blocks, 5 folds) — the primary test

| Model | MAE | RMSE | bias | corr | var expl | vs A2 |
|---|---|---|---|---|---|---|
| A0 coarse only, raw IMD cell | 263.02 | 416.49 | −128.10 | 0.877 | 0.0% | +22.19 |
| A1 coarse + fitted offset | 245.48 | 396.43 | −0.27 | 0.876 | 0.0% | +4.66 |
| **A2 coarse, recalibrated** | **240.82** | 388.43 | −0.60 | 0.876 | 0.0% | **0.00** |
| B + elevation/terrain | 238.50 | 383.86 | +0.83 | 0.879 | 2.3% | −2.33 |
| C + terrain × flow | 234.27 | 379.06 | −1.92 | 0.883 | 4.8% | −6.55 |
| **D + both** | **233.37** | 379.64 | −2.37 | 0.882 | 4.5% | **−7.45** |
| E IDW from training gauges | 236.88 | 392.48 | −2.75 | 0.875 | 11.2% | −3.95 |

- **vs raw coarse (A0): −29.65 mm**
- **vs calibrated coarse (A2): −7.45 mm** ← the fair number
- vs IDW: −3.51 mm (better)
- **Calibration alone accounts for −22.19 mm, i.e. 74.8% of the raw gain.**

**The single most important line in this table is A0 → A2.** Three quarters of the apparent
improvement is a constant bias correction — the IMD grid runs 127 mm wetter than the gauges
beneath it — and contains no spatial information at all. Reported against A0, this
experiment would have looked four times more successful than it is.

## 3. Leave-cell-out — the panchayat case

Predicting stations in 0.25° cells where **no gauge was seen in training**.

| Model | MAE | vs A2 |
|---|---|---|
| A2 coarse, recalibrated | 240.99 | 0.00 |
| B + terrain | 238.88 | −2.11 |
| C + terrain × flow | 235.00 | −5.99 |
| **D + both** | **234.46** | **−6.53** |
| **E IDW from training gauges** | **230.64** | **−10.35** |

**D vs IDW: +3.82 mm — worse.** On the test that most resembles predicting an unmeasured
panchayat, interpolating from nearby gauges beats the physical model.

## 4. Leave-region-out — does one relationship transfer?

| Held out | A2 | D terrain | D vs A2 | E IDW |
|---|---|---|---|---|
| Ghats + coast (836 stations) | 742.71 | 704.01 | **−38.70** | 1187.56 |
| Interior plains (2,668 stations) | 184.99 | 567.99 | **+383.00** | 439.25 |

**This is the decisive failure.** Train on the interior and predict the Ghats: a modest
improvement. Train on the Ghats and predict the interior: **+383 mm worse than doing
nothing** — a 3× degradation.

A single global coefficient set fitted on 836 wet mountain stations extrapolates
catastrophically onto 2,668 dry interior stations. This is the same regime-dependence found
in the gridded phase, now confirmed against real observations: **the orographic response is
not one relationship, and terrain covariates do not carry the information that distinguishes
the regimes.**

(IDW is poor in both directions here because holding out an entire region leaves its nearest
training gauges hundreds of kilometres away. That is expected and is why leave-region-out is
reported as a transfer test, not as an IDW comparison.)

## 5. Permutation test (40 station-level scrambles, block CV)

| Covariate | real MAE | scrambled | diff | p | verdict |
|---|---|---|---|---|---|
| `w_orog` (uplift `V·∇h`) | 233.37 | 233.50 | −0.13 | 0.268 | no signal |
| `upslope` | 233.37 | 233.57 | −0.20 | 0.268 | no signal |
| `aspect_cos` | 233.37 | 233.80 | −0.42 | 0.073 | no signal |
| `aspect_sin` | 233.37 | 233.06 | +0.31 | 0.902 | no signal |
| `slope_mag` | 233.37 | 233.10 | +0.27 | 0.610 | no signal |
| `land_fetch` | 233.37 | 233.32 | +0.05 | 0.585 | no signal |
| **`elev_mean`** | 233.37 | 236.44 | **−3.07** | **0.024** | **real better** |
| **`upwind_rise_100`** | 233.37 | 235.03 | **−1.66** | **0.024** | **real better** |

**Every flow-relative covariate fails.** Scrambling `w_orog`, `upslope`, `aspect_cos`,
`aspect_sin`, `slope_mag` or `land_fetch` across stations does not measurably hurt the
model. The terrain × monsoon-flow hypothesis specifically — the subject of the previous
phase — finds no support against observed gauges either.

Only **plain elevation** and **upwind rise over 100 km** survive. Elevation is the simplest
terrain variable there is, tested and rejected two phases ago against the gridded target.
Its −3.07 mm is 1.3% of MAE.

Note `land_fetch` correlates 0.856 with longitude — close to a coordinate — and it fails
permutation, so it is not carrying the result. That is reassuring rather than otherwise.

## 6. Is the gain broad or concentrated?

| | |
|---|---|
| Stations **helped** by model D | **52.6%** |
| Stations **hurt** by model D | 47.4% |
| Top **1%** of stations account for | **66.0%** of the total MAE gain |
| Top 5% account for | **195.4%** |
| Top 10% account for | 299.6% |

The top 5% of stations contribute nearly **twice** the entire net gain, meaning the other
95% are net negative. The model helps barely more stations than a coin flip, and its
aggregate improvement rests on a handful of sites.

By terrain regime:

| Regime | n | MAE A2 | MAE D | Δ |
|---|---|---|---|---|
| plains, relief < 100 m | 2,735 | 209.99 | 201.59 | **−8.40** |
| low hills, 100–400 m | 721 | 321.71 | 317.32 | −4.39 |
| hills, 400–1000 m | 47 | 792.51 | 795.80 | **+3.28** |
| mountains, ≥ 1000 m | 1 | 336.22 | 197.18 | (n = 1) |

**The gain is in the plains and the loss is in the hills** — backwards for an orographic
hypothesis. And only 48 of 3,504 stations sit above 400 m of relief, so this dataset barely
samples the terrain the hypothesis is about.

## 7. Physical sanity — the observed gauges do show orography

| | windward (`upslope`>0) | leeward (`upslope`<0) | difference |
|---|---|---|---|
| all stations | **+10.3 mm** (n=1,669) | −9.3 mm (n=1,834) | **+19.6 mm** |
| steep only (top 30%) | +11.6 mm (n=526) | −8.1 mm (n=525) | +19.7 mm |

Correct sign, in real gauge data. But **+19.6 mm**, against a within-cell std of 328 mm —
and it does *not* strengthen on steep terrain (+19.7 vs +19.6), which is what genuine
orographic forcing should do. In the gridded experiment the same contrast was **+130 mm**,
rising to **+211 mm** on steep cells.

That the effect is an order of magnitude *smaller* in real observations than in the
interpolated product is itself evidence about what the gridded product's sub-cell structure
was made of.

## 8. Replication across block size

| Block | D vs A2 | best model | best vs A2 | vs IDW |
|---|---|---|---|---|
| **0.25°** | **+0.55 (worse)** | C | −3.72 | **+1.53 worse** |
| **0.5°** | **−7.45** | D | −7.45 | −3.51 better |
| **1.0°** | **−3.54** | D | −3.54 | −46.07 better |

**The result does not replicate.** The gain varies more than twofold with an arbitrary
methodological choice, the best model changes, and at 0.25° blocks model D is **worse than
the calibrated baseline**. The IDW comparison swings from +1.53 worse to −46.07 better.

This is the same instability pattern the previous phase caught with `w_orog` (p = 0.048 at
2°, p = 1.000 at 1° and 0.5°).

---

## 9. Against the predeclared acceptance criteria

| # | Criterion | Verdict |
|---|---|---|
| 1 | Beats coarse-only on spatially held-out stations | **PASS** (−7.45 mm vs A2, 3.1% of MAE) |
| 2 | Survives geographic block holdout | **FAIL** — reverses at 0.25° blocks; leave-region-out +383 mm |
| 3 | Survives permutation | **FAIL** for every flow covariate; only `elev_mean`, `upwind_rise_100` pass |
| 4 | Not carried by a few stations or one region | **FAIL** — top 1% = 66% of gain; only 52.6% helped |
| 5 | No location identity | **PASS** — guard clean; `land_fetch` (r=0.86 with lon) fails permutation anyway |
| 6 | Adds information beyond IDW | **FAIL** — loses by 3.82 mm on leave-cell-out; unstable elsewhere |
| 7 | Physically interpretable | **PARTIAL** — right sign, but 19.6 mm, no steepness dependence, helps plains and hurts hills |

**Two of seven pass. A PASS required all seven.**

---

## 10. The comparison that actually matters

Same features, same estimator, same code — different target.

| | Gridded IMD target | **Observed gauge target** |
|---|---|---|
| Terrain model vs coarse baseline | **+4.79 / +9.87 / +4.57 mm WORSE** | **−7.45 / −3.72 / −3.54 mm BETTER** |
| vs IDW | +3.89 / +14.32 / +3.42 worse — never once better | −3.51 better (block) / +3.82 worse (cell) |
| Windward − leeward | +130.1 mm (+211.0 steep) | +19.6 mm (+19.7 steep) |
| Flow covariates vs permutation | fail, except an unstable `w_orog` | **fail, all of them** |
| Leave-region transfer | fails | **fails (+383 mm)** |

**The sign reversed.** Against the interpolated target, terrain models were consistently
*worse* than doing nothing. Against real gauges they are consistently, if slightly, *better*,
and IDW's total dominance is broken — it now loses one of the two comparisons.

**So the target was part of the problem — and only part.** The gain that appears once the
target is real is small (3%), concentrated in 1% of stations, absent for every flow-relative
covariate, and it does not survive a change of block size or a change of region.

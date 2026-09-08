# Forecast error decomposition — JJAS 2025

**Date:** 2026-09-08 · **Script:** `analysis/error_decomposition_2025.py`
**Results:** `analysis/error_decomposition_2025.json`, `analysis/task4_budget.json`
**Criterion pre-registered before computing:** `analysis/DECISION_CRITERION_PREREGISTERED.md`
(git `eaed791`)

**No model was trained.** Nothing is fitted for prediction. The per-station and per-cell
offsets below are diagnostics that *bound* how much structure exists; they are never used
as predictive features, and every headline figure is out-of-sample.

**Sign convention:** error = `observed − forecast`, so a positive bias means GFS
under-forecasts. (The pilot report used the opposite sign for the same quantity.)

---

## 1. Data used

| | |
|---|---|
| Forecast | NOAA GFS 0.25°, 00 UTC runs, JJAS 2025, `data/sih26074/gfs/jjas2025_cum.npz` — **unchanged**, 122 runs × 7 leads, verified in [GFS_JJAS2025_DECISION.md](../GFS_JJAS2025_DECISION.md) |
| Daily rainfall | `cum[N] − cum[N−1]`, the only non-overlapping construction |
| Observations | KSNDMC / National Water Data Portal daily gauge rainfall, JJAS 2025 — real point gauges, no interpolation, no filling, no synthetic values |
| Gauges | **737** reporting, in **228** distinct 0.25° cells, mean **4.44** gauges per occupied cell-day |
| Station-days (lead 1) | **89,177** |
| Cell-days | **27,588**; of which **22,506** hold ≥2 gauges (84,095 station-days) |
| Observed mean | **9.306 mm/day**, 51.2% dry |
| Forecast mean at gauge cells | **6.845 mm/day** |

Station, block, GP and district codes were used **only** to join and group. None is a
predictor. No reanalysis, no satellite, no interpolated field enters anywhere.

---

## 2. Gauge-day convention — documented nationally, *not* by this dataset

**What is documented.** The Indian daily rainfall convention is unambiguous and consistent
across sources: rainfall is accumulated from 08:30 IST on one day to 08:30 IST on the
next, and IMD reports it as *"realised rainfall during past 24 hours at 0830 hrs IST of
today"* — that is, **a value dated D covers 08:30 IST D−1 → 08:30 IST D**. IARI states the
same rule for its daily weather data. The IMD 0.25° gridded product (Pai et al. 2014) is
built on this convention.

**What is not documented.** The specific resource this project uses — NWDP *Rainfall
(Manual — Daily), Karnataka* — publishes **no data dictionary and no time convention**.
Both the dataset page and the resource page were fetched; each states units (mm), source
agency (Karnataka Water Department) and period, and neither defines the 24-hour window.
KSNDMC's telemetric network is separately described as using an 08:30–08:30 window, but
without stating the date label.

**Therefore no alignment is declared authoritative.** Both are carried through every
calculation below, exactly as instructed. The empirical evidence favours the IMD
convention — but that evidence is *not* used to settle the question, because "one
alignment scores better" is not documentation.

| | Alignment A — "shift 0" | Alignment B — "shift +1" |
|---|---|---|
| Assumption | gauge date D = UTC day D | gauge date D = 24 h ending 08:30 IST on D |
| Observation interval | 00:00 UTC D → 00:00 UTC D+1 | **03:00 UTC D−1 → 03:00 UTC D** |
| Matched GFS accumulation | UTC day D | **UTC day D−1** |
| Overlap with the matched GFS window | 24 / 24 h (by assumption) | **21 / 24 h** |
| Lead-1 corr | 0.450 | **0.505** |
| Lead-1 MAE | 8.812 | **8.379** |

**The decision below is identical under both.** That is the point of carrying them.

---

## 3. Exact temporal mapping

For alignment B (leads generalise as shown):

```
GFS run time      2025-06-30T00:00:00Z      (GRIB section 1 reference time)
lead              1 day  (daily lead N covers UTC day run + (N-1))
GFS valid window  2025-06-30T00:00:00Z -> 2025-07-01T00:00:00Z
gauge date        2025-07-01
gauge window      2025-06-30T03:00:00Z -> 2025-07-01T03:00:00Z   (08:30 IST -> 08:30 IST)
overlap           21 of 24 hours
```

Under alignment A the gauge date would be 2025-06-30 for the same forecast record.

`data/sih26074/gfs/join_jjas2025_lead1.npz` and
`data/sih26074/gfs/join_jjas2025_lead1_provenance.csv` hold all 89,177 joined records
under alignment B with: gauge date, observation interval, GFS run time, GFS valid time,
lead, station code, station coordinates, cell indices, cell centre, observed rainfall,
forecast rainfall.

---

## 4. Lead-1 metrics (task 3C — total error)

| | Alignment A | **Alignment B** |
|---|---|---|
| n station-days | 89,914 | **89,177** |
| MAE | 8.812 | **8.379** |
| RMSE | 19.676 | **18.883** |
| Bias (obs − fc) | +2.446 | **+2.461** |
| Correlation | 0.450 | **0.505** |
| MSE | 387.150 | **356.549** |

GFS under-forecasts Karnataka gauge rainfall by about 2.5 mm/day, on a 9.3 mm/day mean.

---

## 5. Within-cell variability (task 3A)

Cell-days holding ≥2 gauges, alignment B: **84,095 station-days across 22,506 cell-days**.

| Statistic of `gauge − cell-day gauge mean` | Value |
|---|---|
| MAE | **4.156 mm/day** |
| RMSE | 9.426 mm/day |
| Standard deviation | 9.426 mm/day |
| Variance | **88.853 mm²** |
| Mean gauges per cell-day | 4.44 |

(Alignment A: MAE 4.130, variance 88.253 — materially identical.)

**This is not called irreducible.** Whether it can be reduced is precisely the question
sections 7 and 9 answer, and the answer is more interesting than "no".

---

## 6. Systematic cell bias (task 3B)

Per-cell mean of `(cell-day gauge mean − forecast)`, 228 cells, alignment B:

| | |
|---|---|
| Mean bias | **+2.197 mm/day** |
| SD across cells | 6.935 |
| MAE of the cell biases | 3.410 |
| RMSE | 7.260 |
| p10 / median / p90 | −1.678 / **+0.225** / +8.449 |
| Range | −21.25 … +44.45 |
| Cells wet-biased / dry-biased | 126 / 102 |
| corr(cell obs mean, cell fc mean) | 0.839 |

The distribution is strongly right-skewed: the median cell is nearly unbiased (+0.225)
while the mean is +2.197, so the domain-wide under-forecast is driven by a minority of
very wet cells — consistent with the Western Ghats, where a 0.25° cell cannot resolve
orographic enhancement.

**Estimated out-of-sample** (offsets from Jun–Jul, applied to Aug–Sep, so no future
observation informs any correction), a cell-level bias correction removes only
**1.31% of test MSE** (alignment A: 1.60%).

---

## 7. Error decomposition (task 3D)

### 7.1 The decomposition is exact for squared error, and not available for MAE

With `w = y − ȳ` (within-cell deviation) and `m = ȳ − f` (cell-mean error),
`Σᵢ w = 0` within each cell-day and `m` is constant within a cell-day, so the cross term
vanishes identically:

```
MSE_total = MSE_within + MSE_cellmean          cross term = -3.26e-16
```

**MAE does not decompose additively.** No MAE figure below is presented as a component of
another; MAE appears only as a separately computed, non-additive descriptor. The decision
rests on the variance decomposition.

### 7.2 Budget, alignment B (alignment A in parentheses)

| Component | MSE (mm²) | Share of total |
|---|---|---|
| **MSE_total, lead 1** | **356.549** (387.150) | **100.0%** |
| ├ within-cell | 83.789 (83.223) | **23.5%** (21.5%) |
| │ ├ station-persistent, *in-sample* | 10.097 | 2.8% |
| │ └ transient | 73.692 | **20.7%** |
| └ cell-mean | 272.760 (303.927) | **76.5%** (78.5%) |
| ⠀⠀├ systematic cell bias, *in-sample* | 46.398 | 13.0% |
| ⠀⠀└ transient | 226.362 | **63.5%** |

**Three-quarters of the error is the 0.25° forecast being wrong about the cell average on
that day.** That is NWP error. No downscaler addresses it.

### 7.3 In-sample figures are not achievable — the out-of-sample result

The pre-registered quantity `R_oos`: station-persistent offsets estimated on
**2025-06-01…07-31**, evaluated on **2025-08-01…09-30**.

| | Alignment A | **Alignment B** |
|---|---|---|
| Test station-days | 44,957 | 44,957 |
| Test MSE_total | 286.290 | 267.618 |
| Within-cell MSE removed | −5.680 | **−6.029** |
| **R_oos** | **−1.98%** | **−2.25%** |

**Negative.** Applying the persistent offsets learned in June–July makes August–September
*worse*. The in-sample 2.8% is not merely optimistic; it does not transfer at all.

---

## 8. Why it is negative — and why that matters more than the number

A negative `R_oos` could mean "no persistent structure exists" or "structure exists but
does not carry across the season". These have different implications, so they were
separated rather than assumed.

| Diagnostic | Value |
|---|---|
| corr(offset on odd days, offset on even days) | **+0.897** |
| corr(offset Jun–Jul, offset Aug–Sep) | **+0.641** |
| SD of offsets, Jun–Jul → Aug–Sep | **4.503 → 2.467** |
| SD of in-sample offsets | 3.178 mm/day |
| SD expected from sampling noise alone | 0.832 mm/day |

**Persistent per-station structure is unambiguously real.** An interleaved split gives
correlation 0.897, and the offsets are ~4× larger than sampling noise could produce.

**But it is not stationary.** Across the season the correlation falls to 0.641 and, more
damagingly, the *amplitude* collapses by 45%. A correction calibrated in early monsoon
over-corrects in late monsoon — which is why the honest split makes things worse. This is
physically plausible: Karnataka's monsoon shifts from Ghats-dominated in June–July toward
interior and north-east rainfall in September, so a station's standing under- or
over-shoot relative to its neighbours flips with the regime.

**Even the most generous possible split does not rescue it.** Under interleaved odd/even
days — which removes seasonal drift entirely and could never be used operationally, since
it trains on days interleaved with the test days:

| | |
|---|---|
| Within-cell MSE removed | +7.145 |
| **R_oos (best case)** | **+2.27%** |
| MAE before → after | 8.004 → **8.320** (**+0.315 mm/day, worse**) |

The best-case correction improves MSE by 2.27% while making **MAE worse by 0.315 mm/day** —
the same MSE/MAE tension that made GAT+MDN's 1.7% MAE gain coincide with the worst RMSE of
any model tested. On a 51%-dry, right-skewed target, shifting predictions off the
conditional median costs more in MAE than it gains in variance.

---

## 9. The actual opportunity (task 4)

**Question:** given a 0.25° GFS forecast and the actual within-cell gauge variability, how
much predictive signal is theoretically available to a Panchayat-level downscaler?

### Variance of the observations — what any model must explain

| | mm² | Share |
|---|---|---|
| Var(gauge observations) | 453.436 | 100.0% |
| within-cell-day (sub-grid) | 83.789 | **18.5%** |
| between-cell-day (resolved at 0.25°) | 369.647 | **81.5%** |

### Error budget and what is reachable

| Quantity | Value |
|---|---|
| Total lead-1 error (MSE) | **356.549 mm²** (MAE 8.379, RMSE 18.883) |
| Within-cell variance | 83.789 mm² — **23.5%** of error |
| Between-cell variance (observations) | 369.647 mm² — 81.5% of observed variance |
| Systematic cell bias, in-sample | 46.398 mm² — 13.0% |
| Residual after cell-level correction, out-of-sample | cell correction recovers only **1.31%** |
| Fraction of error associated with within-cell variation | **23.5%** |
| **Fraction recoverable out-of-sample, registered split** | **−2.25%** (harmful) |
| **Fraction recoverable, best-case interleaved split** | **+2.27%** (but MAE +0.315 worse) |
| **Fraction reachable by terrain-like static predictors** | **0.103%** |

That last row is the decisive one. A free per-station offset is an **upper bound** on any
static location predictor, because it is at least as expressive as any function of a
station's fixed attributes. Terrain reaches only a fraction of even that bound:

| Persistent offset vs | corr | R² |
|---|---|---|
| elevation relief | +0.213 | 0.045 |
| elevation SD | +0.185 | 0.034 |
| mean elevation | +0.044 | 0.002 |
| slope magnitude | +0.038 | 0.001 |

Best terrain R² of 0.0455 on a best-case ceiling of 2.27% leaves **0.103% of total MSE**
actually reachable by a terrain-driven downscaler. This is independent corroboration of
three earlier phases: terrain features failed leave-region-out at +383 mm, terrain×flow
interactions failed permutation, and `upslope_day` scored worse than its own scramble.

### Is the within-cell variance irreducible?

**No — and it is not claimed to be.** 18.5% of observed variance is genuinely sub-grid, and
a real, strongly persistent per-station component exists (interleaved correlation 0.897).
What the data show is narrower and more damaging:

1. the persistent part is small — 2.8% of error in-sample;
2. it does not survive the season — the registered out-of-sample estimate is **negative**;
3. terrain barely correlates with it — best R² 0.045;
4. exploiting it optimally still **worsens MAE**.

Some other predictor might do better. Nothing in this project has found one, and this
analysis puts a hard ceiling of 2.27% of MSE on *any* static per-location predictor.

---

## 10. Lead 1–7 comparison (task 5)

**Alignment B** (IMD convention):

| lead | horizon | n | MAE | RMSE | bias | corr | fc spatial SD |
|---|---|---|---|---|---|---|---|
| 1 | +0 d | 89,177 | **8.379** | **18.883** | +2.461 | **0.505** | 11.372 |
| 2 | +1 d | 88,440 | 8.502 | 18.961 | +3.213 | 0.494 | 11.522 |
| 3 | +2 d | 87,703 | 8.591 | 19.671 | +3.588 | 0.454 | 11.860 |
| 4 | +3 d | 86,966 | 8.546 | 19.743 | +4.133 | 0.447 | 12.187 |
| 5 | +4 d | 86,229 | 8.517 | 19.699 | +4.056 | 0.463 | 12.414 |
| 6 | +5 d | 85,492 | 8.830 | 19.852 | +3.619 | 0.460 | 12.878 |
| 7 | +6 d | 84,755 | 8.895 | 20.044 | +3.456 | 0.460 | 13.025 |

**Alignment A** for comparison: MAE 8.812, 8.625, 8.684, **8.503**, 8.536, 8.919, 8.952;
corr 0.450, 0.464, 0.440, 0.447, 0.446, 0.431, 0.437.

**Skill now decays sensibly with lead under alignment B and does not under alignment A.**
Under B, lead 1 is best on MAE, RMSE and correlation, and RMSE increases monotonically
across all seven leads. Under A, lead 4 has the lowest MAE and lead 1 is worse than leads
2–5 — a forecast that improves with horizon, which is not physically possible.

This is strong evidence for the IMD convention. It is **corroboration, not
authority** — the convention question stays open pending NWDP documentation, per section 2.

Forecast spatial SD rises with lead (11.37 → 13.03): longer forecasts are noisier, not
smoother.

---

## 11. Limitations

1. **The gauge-day convention is undocumented for this specific dataset.** Section 2. Both
   alignments were carried; the decision is unchanged either way.
2. **One season.** JJAS 2025 only. The seasonal non-stationarity in section 8 is measured
   *within* one monsoon; whether offsets are stable *between* years is untested, and could
   only be tested by acquiring more seasons — which is the decision at issue.
3. **A 0.25° cell versus a point gauge** is a scale mismatch inherent to the question, not
   a flaw in the join.
4. **Gauge network geometry.** 737 gauges in 228 cells is uneven; cells with one gauge
   contribute nothing to the within-cell terms (they are retained in the total, where
   `w = 0` and the decomposition stays exact).
5. **Gauge data are not error-free.** Telemetric gauge failures, clock drift or blockage
   would appear as within-cell variance and would *inflate* the apparent sub-grid signal —
   so this limitation biases against the conclusion drawn, not toward it.
6. **The 08:30 IST window overlaps the matched GFS window by 21 of 24 hours**, so about
   12.5% of each gauge day is attributable to a different forecast day. This adds error to
   every alignment-B figure and cannot be removed without sub-daily gauge data.
7. **`R_oos` bounds static per-location predictors only.** A downscaler using time-varying
   sub-grid predictors is not bounded by it — but no such predictor is available at
   forecast time at Panchayat scale, which is the original problem.

---

## 12. Decision

The pre-registered criterion, fixed before any of these numbers existed:

> **PROCEED if `R_oos` ≥ 10% of MSE_total.**

| Measurement | Value | vs threshold |
|---|---|---|
| `R_oos`, registered split, alignment B | **−2.25%** | fails |
| `R_oos`, registered split, alignment A | **−1.98%** | fails |
| `R_oos`, best-case interleaved split | **+2.27%** | fails |
| Reachable by terrain-like predictors | **0.103%** | fails |

Every variant is below the threshold by a wide margin, under both alignments, and the
registered measurement is negative. There is no reading of this data on which the
criterion is met.

# DO NOT PROCEED — SUB-GRID SIGNAL INSUFFICIENT

**What this means.** Acquiring 2021–2024 would improve the *forecast* dataset, but the
error is not where a downscaler can reach it: **76.5% is the 0.25° forecast being wrong
about the cell average**, and of the 23.5% that is sub-grid, at most 2.27% is recoverable
by any static per-location predictor and only 0.103% by terrain. Four more seasons cannot
change that ratio; they would let it be measured more precisely.

**What this does not mean.** It does not mean Panchayat-level advisories are impossible —
it means *this* route to them (statistical downscaling of a 0.25° deterministic
precipitation forecast onto gauge locations using static predictors) does not have the
signal to work. It does not mean the GFS data path was wasted: it is verified, causal, and
is exactly what made this measurement possible. And it does not mean the gauge network is
uninformative — the within-cell structure is real (interleaved correlation 0.897), just not
stationary and not terrain-explicable.

**What I would recommend instead**, briefly, since the brief asks for a decision and not a
redesign: the largest single term in the budget is cell-mean transient error at 63.5%. That
is a forecast-quality problem, and the accessible levers are a better forecast (ECMWF IFS
open data at 0.25°, verified available from 2024-02-29) or a multi-model combination —
not a finer output grid. Any such proposal should be designed separately.

---

## Status

```
DATA STATUS:          VALID — GFS JJAS 2025 cube unchanged (122 runs, 854 records,
                      sha256-verified); KSNDMC gauge observations unmodified
JOIN STATUS:          REBUILT — 89,177 lead-1 records, both alignments carried,
                      no interpolation, no filling, no synthetic values, no leakage
DECOMPOSITION STATUS: COMPLETE — exact squared-error decomposition (cross term
                      -3.26e-16); MAE reported as non-additive
LEAD SEMANTICS:       CONFIRMED — daily lead N covers UTC day run+(N-1); skill decays
                      monotonically under the IMD-convention alignment, and does not
                      under the naive one
DECISION:             DO NOT PROCEED — SUB-GRID SIGNAL INSUFFICIENT
```

---

**Sources for section 2:**
[IMD rainfall information](https://mausam.imd.gov.in/responsive/rainfallinformation.php) ·
[IMD 24-hour rainfall at 0830 IST](http://imdgeospatial.imd.gov.in/Rainfall/) ·
[IARI daily weather data](https://www.iari.res.in/bms/daily-weather/) ·
[NWDP Rainfall (Manual — Daily), Karnataka](https://nwdp.nwic.gov.in/dataset/rainfall-karnataka-manual-daily) ·
[NWDP resource 656c5b3a](https://nwdp.nwic.gov.in/dataset/rainfall-manual-daily-karnataka/resource/656c5b3a-b6f5-44ee-adeb-710c015037a9) ·
[IMD 0.25° gridded rainfall](https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html)

# ECMWF IFS 0.25° — error decomposition, JJAS 2025

**Date:** 2026-09-08 · Script: `analysis/ecmwf_decomposition_2025.py`
Machine-readable: `analysis/ECMWF_ERROR_DECOMPOSITION_2025.json` ·
Manifest: `ECMWF_JJAS2025_MANIFEST.csv`
Comparison: [ECMWF_GFS_COMPARISON_2025.md](ECMWF_GFS_COMPARISON_2025.md) ·
Semantics: [../docs/ECMWF_SEMANTIC_PROBE.md](../docs/ECMWF_SEMANTIC_PROBE.md)

**No model was trained.** Nothing is fitted for prediction. The station and cell offsets
below are diagnostics that bound how much structure exists.

**The decomposition, join, alignments, split and criterion are imported from
`error_decomposition_2025.py`** — the GFS analysis — rather than reimplemented. The only
thing that changed is the forecast cube. ECMWF cannot be flattered by a redefinition.

---

## 1. Data acquired — a matched slice, not a season

| | |
|---|---|
| Source | `s3://ecmwf-forecasts` (AWS open data), anonymous, no credentials |
| Model | ECMWF IFS operational (`class=od`, `type=fc`, `stream=oper`) |
| Variable | `tp` — total precipitation, **native units metres** |
| **Unit conversion** | **×1000 (m → mm)** — read from the record via ecCodes, never assumed |
| Cycle | 00 UTC only |
| Runs | **122** (2025-06-01 → 2025-09-30), matching the GFS slice exactly |
| Leads | 1–7 (steps 24–168 h) |
| Retained domain | 6.5–38.5 N, 66.5–100.0 E, 129 × 135 at 0.25° — the same IMD axes as GFS |
| Transferred | ~104 MB per lead |
| Packing | `grid_ccsds` (template 5.42), decoded with ecCodes 2.46.3 |

Only `tp` at seven daily steps was fetched. The rest of the ECMWF archive — 85 steps,
157 fields per step — was not touched.

**Accumulation semantics, verified from the records:** `tp` at step N is **cumulative
0 → N hours from the run time** (`statistical_process = 1`, `length_of_time_range = N`),
structurally identical to the GFS `0-N day acc` records. Daily rainfall is therefore built
the same way:

```
daily(lead N) = cum(24N) − cum(24(N−1))          daily(lead 1) = cum(24)
```

Overlapping cumulative records are **never summed**.

**Provenance:** every record carries its S3 key, byte range, `sha256`, GRIB-derived
`run_time`, `valid_time`, `accum_hours`, units and packing. All **122 lead-1 sha256 values
are distinct**. Raw bytes are not retained for all 854 records (~800 MB, mostly ocean); the
key, byte range and checksum re-fetch any of them exactly. The 12 probe records are kept as
offline fixtures.

**Per-record gates, all passing:** `significance_of_reference_time = 1`, `type_of_data = 1`,
`run_time < valid_time`, `accum_hours = lead × 24`, GRIB reference date equals the path
date. A failure raises `DataError` and stops acquisition — nothing is filled.

### 1.1 Cube-level checks on the acquired slice

| Check | Result |
|---|---|
| Runs / records | 122 / **854** (122 × 7 leads), 0 missing, 0 duplicate sha256 |
| Leads within a run identical | **0 of 122 runs**; mean across-lead spread **15.145 mm/day** |
| Same valid day from different runs | **2,506 vintage pairs, 0 bit-identical**; mean **90.29%** of cells differ (minimum 65.43%) |
| Non-finite values | **0** |
| Cumulative minimum | 0.0000 mm |
| Extreme values | 10 cells of 6.37 M exceed 500 mm/day (0.000157%), the largest an offshore event at 20.0 N, 71.5 E on 2025-09-28; Karnataka-window daily maximum 353.2 mm |

**One difference from GFS, reported not clipped.** Differencing the cumulative series
produces **53,923 negative daily cells (0.363%)** across all seven leads, against exactly
**1** for GFS. Every one is tiny: the most negative is **−0.0305 mm**, and **none exceeds
0.05 mm** in magnitude. This is CCSDS packing
quantisation — ECMWF stores `tp` in metres with coarser effective precision than GFS's
complex packing — not a fault in the data. The values are **left in place**; no clipping
rule was applied silently. At 0.007 mm they are ~0.08% of the 9.3 mm/day observed mean and
cannot affect any conclusion here.

---

## 2. Spatial join — regression-tested before any metric was computed

ECMWF's longitude axis **starts at 180° and wraps** (180 … 359.75, 0 … 179.75); GFS starts
at 0 and does not. Index selection is performed on the record's own wrapped axis by exact
match, with an assertion:

```python
if not np.allclose(lat[ii], IMD_LAT) or not np.allclose(lon[jj], IMD_LON):
    raise DataError("ECMWF axes do not coincide with the IMD grid — refusing to resample")
```

**No interpolation, no resampling, no filling.** `test_grib2_min.py` covers the wrap
(index 720 = 0.0°, a Karnataka lookup resolving to 76.0 E / 13.0 N, and that the GFS axis
is unaffected) and was run green before this analysis.

Each gauge maps to the 0.25° cell containing it — 737 reporting gauges across 228 cells,
mean 4.44 gauges per occupied cell-day. Station, GP, block and district codes are used
**only** to join and group; none is a predictor.

---

## 3. Temporal alignment — both carried, IMD convention primary

The NWDP resource publishes no data dictionary and does not document its rainfall-day
convention, so **neither alignment is declared authoritative** — the same position taken in
the GFS analysis, and the same methodology, for comparability.

| | Alignment A — "shift 0" | **Alignment B — "shift +1" (PRIMARY)** |
|---|---|---|
| Assumption | gauge date D = UTC day D | gauge date D = 24 h ending 08:30 IST on D |
| Observation interval | 00:00 UTC D → 00:00 UTC D+1 | **03:00 UTC D−1 → 03:00 UTC D** |
| Matched ECMWF accumulation | UTC day D | **UTC day D−1** |

**The primary ECMWF analysis uses alignment B (IMD convention)**, exactly as the GFS
analysis did. Alignment A is reported in full alongside. **The decision is identical under
both.** The observation definition was not changed.

---

## 4. Lead-1 metrics

| | Alignment A | **Alignment B (primary)** |
|---|---|---|
| Station-days | 89,914 | **89,177** |
| MAE | 8.965 | **8.045** |
| RMSE | 17.864 | **16.396** |
| Bias (obs − fc) | +0.859 | **+0.868** |
| Correlation | 0.542 | **0.644** |
| MSE | 319.114 | **268.830** |
| Observed mean | 9.246 | 9.306 |
| Forecast mean at gauge cells | — | 8.438 |

---

## 5. Exact decomposition

With `w = y − ȳ` (within-cell deviation) and `m = ȳ − f` (cell-mean error), `Σᵢ w = 0`
within each cell-day and `m` is constant there, so the cross term vanishes identically.

**Alignment B (primary) — cross term −1.63e−16:**

| Component | MSE (mm²) | Share |
|---|---|---|
| **MSE_total** | **268.830** | 100.0% |
| ├ within-cell | 83.789 | **31.2%** |
| │ ├ station-persistent (in-sample) | 10.097 | 3.8% |
| │ └ transient | 73.692 | 27.4% |
| └ cell-mean | 185.041 | **68.8%** |
| ⠀⠀├ systematic cell bias (in-sample) | 31.533 | 11.7% |
| ⠀⠀└ transient | 153.508 | **57.1%** |

**Alignment A — cross term +1.46e−15:** MSE_total 319.114; within-cell 83.223 (26.1%);
cell-mean 235.891 (73.9%); persistent 9.981; within-transient 73.242; systematic 31.186;
cell-transient 204.705.

**MAE is NOT additively decomposable.** No MAE figure here is a component of another; MAE
appears only as a separately computed descriptor. The decision rests on the variance
decomposition.

**Within-cell observation spread** (cell-days with ≥2 gauges): 84,095 station-days,
22,506 cell-days, MAE 4.156, RMSE 9.426, SD 9.426, variance 88.853 mm². This is
**within-cell variability not represented by the forecast grid** — never "irreducible".

---

## 6. Cell bias distribution

| | GFS | **ECMWF** |
|---|---|---|
| Mean cell bias | +2.197 | **+0.653** |
| SD across cells | 6.935 | 6.235 |
| RMSE of cell biases | 7.260 | **6.256** |
| p10 / median / p90 | −1.678 / +0.225 / +8.449 | −2.997 / **−1.351** / +8.240 |
| Range | −21.25 … +44.45 | −18.29 … +44.65 |
| corr(cell obs mean, cell fc mean) | 0.839 | **0.910** |
| Wet-biased / dry-biased cells | 126 / 102 | **64 / 164** |

ECMWF represents the between-cell spatial pattern markedly better (0.839 → 0.910) and has
largely removed the domain-wide dry bias. Its median cell is now slightly *over*-forecast
(−1.351) while the wettest cells remain under-forecast (max +44.6), so the positive mean
bias of +0.868 is carried by a minority of very wet cells — the Western Ghats, where a
0.25° cell cannot resolve orographic enhancement.

---

## 7. The pre-registered gate

Criterion, fixed before any of these numbers existed
([DECISION_CRITERION_PREREGISTERED.md](DECISION_CRITERION_PREREGISTERED.md), git `eaed791`),
**not changed after seeing the ECMWF result**:

> **PROCEED if `R_oos` ≥ 10% of MSE_total.**

Station-persistent offsets estimated on **2025-06-01…07-31**, evaluated on
**2025-08-01…09-30**. No parameter is learned on the evaluation period.

| | Alignment A | **Alignment B (primary)** |
|---|---|---|
| Test station-days | 44,957 | 44,957 |
| MSE_total (test) | — | 204.993 |
| Within-cell MSE removed | −5.680 | **−6.029** |
| **`R_oos` (registered)** | **−2.30%** | **−2.94%** |
| `R_oos` (best-case interleaved) | +2.50% | +2.91% |
| MAE change, registered correction | +0.416 (worse) | **+0.453 (worse)** |
| MAE change, best-case correction | +0.144 (worse) | +0.163 (worse) |

**Negative under both alignments.** Every variant is far below the 10% threshold.

---

## 8. Question A vs Question B — kept separate

### Question A: is ECMWF a better forecast of the cell mean? **YES.**

Cell-mean MSE **272.760 → 185.041**, a **32.2% reduction**. Cell-mean transient MSE
226.362 → 153.508, also −32.2%. Correlation 0.505 → 0.644, RMSE 18.883 → 16.396, bias
+2.461 → +0.868 mm/day.

### Question B: does ECMWF supply more predictable within-cell information? **NO — and it cannot.**

```
Within-cell MSE           GFS 83.78886636890807   ECMWF 83.78886636890807
Within-cell persistent    GFS 10.097              ECMWF 10.097
Within-cell transient     GFS 73.692              ECMWF 73.692
Out-of-sample MSE removed GFS -6.0285             ECMWF -6.0285
```

Identical to the last decimal, because `w = y_i − ȳ_(c,t)` **contains no forecast term**.
The forecast enters only through `m = ȳ − f`. The entire sub-grid branch — and the station
structure a static downscaler would exploit — is invariant to the choice of forecast.

**A better forecast makes the downscaling ratio worse.** The recoverable numerator is
fixed while ECMWF shrinks the denominator, so the within-cell share rises 23.5% → 31.2% and
`R_oos` moves from −2.25% to **−2.94%**.

**These two answers must not be merged.** A better cell-mean forecast is a real gain for
the project's baseline; it is not a Panchayat-level downscaling gain.

---

## 9. Station persistence — unchanged, as the algebra requires

| Diagnostic | GFS | ECMWF |
|---|---|---|
| corr(odd days, even days) | +0.8967 | **+0.8967** |
| corr(Jun–Jul, Aug–Sep) | +0.6413 | **+0.6413** |
| Offset SD, all season | 3.178 | 3.178 |
| Offset SD, early → late | 4.503 → 2.467 | 4.503 → 2.467 |
| Sampling-noise SD expectation | 0.832 | 0.832 |
| Median days per station | 121 | 121 |

Persistent per-station structure is **real** — interleaved correlation 0.897, offsets ~3.8×
larger than sampling noise alone could produce. It is **not stationary**: across the season
the amplitude collapses by 45%, so an early-season correction over-corrects later. That is
why the registered out-of-sample result is negative.

Correct wording: **within-cell variability not represented by the forecast grid**, or
**unresolved within-cell variability**. Not "irreducible".

---

## 10. Terrain — same ETOPO features, no new ones introduced

| Persistent offset vs | corr | R² |
|---|---|---|
| elevation relief | +0.2133 | **0.0455** |
| elevation SD | +0.1846 | 0.0341 |
| mean elevation | +0.0444 | 0.0020 |
| slope magnitude | +0.0376 | 0.0014 |

Identical to GFS, for the same structural reason. Best terrain R² of 0.0455 applied to a
best-case ceiling of 2.91% leaves **0.132% of total MSE** reachable by a terrain-driven
downscaler.

**Terrain does not transfer out of sample here**, and no claim of usefulness is made.

---

## 11. Cell-level bias correction — a second, forecast-dependent result

Unlike the within-cell branch, this one *does* depend on the forecast, and it moves the
wrong way:

| Out-of-sample cell-bias correction | GFS | **ECMWF** |
|---|---|---|
| MSE removed | +3.513 | **−16.631** |
| Fraction of test MSE | **+1.31%** | **−8.11%** |

For GFS a per-cell offset was worth a little, because GFS carried a systematic dry bias
(mean +2.197). ECMWF has already removed most of that bias (mean +0.653), so a fitted
per-cell offset is largely noise, and applying it out of sample **hurts substantially**.

The better forecast leaves less for post-hoc calibration to fix — which is what a better
forecast should do, and another reason not to expect statistical correction to rescue this
pathway.

---

## 12. Leads 1–7

| lead | horizon | n | GFS MAE | **ECMWF MAE** | GFS RMSE | **ECMWF RMSE** | GFS corr | **ECMWF corr** | ECMWF bias | ECMWF fc spatial SD |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | +0 d | 89,177 | 8.379 | **8.045** | 18.883 | **16.396** | 0.505 | **0.644** | +0.868 | 11.278 |
| 2 | +1 d | 88,440 | 8.502 | **8.515** | 18.961 | **17.534** | 0.494 | **0.577** | +1.367 | 10.981 |
| 3 | +2 d | 87,703 | 8.591 | **8.802** | 19.671 | **18.295** | 0.454 | **0.525** | +1.444 | 11.109 |
| 4 | +3 d | 86,966 | 8.546 | **8.960** | 19.743 | **18.207** | 0.447 | **0.535** | +1.362 | 11.267 |
| 5 | +4 d | 86,229 | 8.517 | **9.386** | 19.699 | **19.824** | 0.463 | **0.440** | +1.227 | 11.116 |
| 6 | +5 d | 85,492 | 8.830 | **9.896** | 19.852 | **20.570** | 0.460 | **0.408** | +0.792 | 11.209 |
| 7 | +6 d | 84,755 | 8.895 | **9.620** | 20.044 | **19.415** | 0.460 | **0.464** | +1.155 | 11.107 |

**ECMWF skill decays cleanly with lead; GFS's barely does.** ECMWF MAE rises 8.045 → 9.896
and correlation falls 0.644 → 0.408 across leads 1–6, whereas GFS moves only 8.379 → 8.830
and 0.505 → 0.460 over the same range. A forecast whose skill decays with horizon is
behaving like a forecast; GFS's near-flat profile suggests much of its apparent skill was
climatological rather than day-to-day.

**One non-monotonicity, reported not smoothed:** ECMWF lead 7 is slightly *better* than
lead 6 (MAE 9.620 vs 9.896, correlation 0.464 vs 0.408). With 122 runs in a single season
this is within sampling noise, but it is not hidden.

ECMWF is also better than GFS at **every** lead on MAE, RMSE and correlation — the
cell-mean advantage in §8 is not a lead-1 artefact.

**This says nothing about downscaling value.** Lead skill measures the forecast; the gate
in §7 measures what is left for a downscaler, and the two are independent. Lead performance
must not be used as evidence for or against the sub-grid decision.

---

## 13. Limitations

1. **One season.** JJAS 2025 only. The seasonal non-stationarity in §9 is measured *within*
   one monsoon; between-year stability is untested and would need multi-season data — which
   is the decision at issue.
2. **The gauge-day convention is undocumented for this dataset.** Both alignments carried;
   the decision is unchanged either way.
3. **A 0.25° cell versus a point gauge** is a scale mismatch inherent to the question.
4. **ECMWF 0.25° begins 2024-02-29**, so even if the gate had passed, only JJAS 2024 and
   2025 overlap the gauge record — two seasons, not five.
5. **`R_oos` bounds static per-location predictors only.** A downscaler using
   *forecast-dependent* sub-grid predictors is not bounded by the identity in §8. That is a
   different experiment, not the pre-registered one, and this project has already measured
   terrain×flow interactions as failing permutation tests.
6. **Gauge error inflates within-cell variance**, which biases *against* the conclusion
   drawn here, not toward it.
7. **The 08:30 IST window overlaps the matched forecast window by 21 of 24 hours**, adding
   error to every alignment-B figure; it cannot be removed without sub-daily gauge data.

---

## 14. Decision

| Measurement (primary alignment) | Value | vs 10% threshold |
|---|---|---|
| **`R_oos`, registered split** | **−2.94%** | **fails** |
| `R_oos`, alignment A | −2.30% | fails |
| `R_oos`, best-case interleaved | +2.91% | fails |
| Reachable by terrain-like predictors | 0.132% | fails |

# DO NOT PROCEED — ECMWF SUB-GRID SIGNAL INSUFFICIENT

**Do not download 2021–2024. Do not train the model.**

**What this means.** ECMWF is a genuinely better forecast — 32.2% less cell-mean MSE — and
should be preferred over GFS if a 0.25° baseline is ever needed. It does not change the
Panchayat-downscaling picture at all, because the sub-grid term is forecast-invariant.

**What it does not mean.** It does not mean ECMWF is a worse product, that the resolution
problem is solved or unsolved by it, or that Panchayat-level forecasting is impossible. It
means that **swapping the 0.25° forecast source is not a route to sub-grid skill**, and the
experiment has now been run twice with the same structural answer.

**Status:**

| Source | Semantics | Information value |
|---|---|---|
| NOAA GFS 0.25° | **PASS** | **FAIL** (`R_oos` −2.25%) |
| ECMWF IFS 0.25° | **PASS** | **FAIL** (`R_oos` −2.94%) |

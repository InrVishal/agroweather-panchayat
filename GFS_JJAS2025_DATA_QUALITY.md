# GFS JJAS 2025 pilot — data quality report

**Date:** 2026-09-08 · Evidence: `GFS_CAUSALITY_TEST.py`, `test_grib2_min.py`,
`gfs_pilot_analysis.py`, `data/sih26074/gfs/pilot_analysis.json`,
`data/sih26074/gfs/skill_alignment.json`

---

## 1. Counts

| | |
|---|---|
| Expected runs | **122** (2025-06-01 → 2025-09-30, 00 UTC) |
| Acquired | **122** |
| Successfully parsed | **854 / 854** records |
| Missing records | **0** |
| Duplicate records (sha256) | **0** |
| Malformed records | **0** |
| Records per run | 7 for all 122 runs |
| Records per lead | 122 for each of leads 1–7 |
| Transfer size | **594.5 MB** |
| Storage retained | **23.5 MB** cube + 1.46 MB manifest and provenance |

---

## 2. Independent parser verification

The GRIB2 decoder is hand-written (`grib2_min.py`) because no native ecCodes library
exists for Python 3.14 here. A hand-written decoder is a liability unless checked against
something that did not come from the same reasoning, so `test_grib2_min.py` runs 30
assertions — **all passing**. Three matter most.

**Independent implementation.** The NOMADS GRIB filter re-encodes its output with
**simple packing (template 5.0)**; the archive records use **complex packing with
second-order spatial differencing (5.3)**. Different code path here, different encoder at
NCEP, same run and window:

```
NOMADS server-side subset : mean 0.5383  max 5.125   (711 bytes, 5.0)
S3 global record, cropped : mean 0.5383  max 5.125   (526,031 bytes, 5.3)
MAX ABSOLUTE DIFFERENCE   : 0.0000000000 mm      arrays identical: True
```

Tolerance was not needed — the agreement is exact.

**Octet-alignment regression.** NCEP starts each complex-packing header sub-array on an
octet boundary, which the WMO template does not require. The test deliberately reproduces
the unaligned read and asserts it is absurd:

| decode | min | max | mean |
|---|---|---|---|
| unaligned (the original bug) | **−29917.25 mm** | 5.93e10 | 1.75e10 |
| aligned (correct) | **0.00 mm** | 248.69 mm | **2.587 mm/day** |

If anyone removes the alignment, `test_octet_alignment_bug` fails.

**Sign-magnitude scale factors.** GRIB stores the binary scale factor as sign-and-
magnitude. The bytes are `0x8004`; read as two's complement that is −32764 and `2**-32764`
underflows to zero, collapsing the entire field. All four assertions pass.

**Physical plausibility.** Global 24 h field: mean **2.587 mm/day**, 24.3% dry, Sahara
(25 N, 10 E) 0.00 mm, Western Ghats coast (15 N, 74 E) 26.62 mm, interior Karnataka
(14 N, 77.5 E) 0.2 mm against 8.0 mm on the crest at the same latitude.

---

## 3. Temporal checks — all 854 records

| Check | Result |
|---|---|
| Section 1 reference time present | 854 / 854 |
| `significance_of_reference_time == 1` | 854 / 854 |
| `type_of_data == 1` (forecast products) | 854 / 854 |
| `generating_process_type == 2` (forecast, not analysis) | 854 / 854 |
| Every run is the 00 UTC cycle | 854 / 854 — no substitution |
| **`run_time < valid_time`** | 854 / 854, **0 violations** |
| `valid_time − run_time` values | exactly {24, 48, 72, 96, 120, 144, 168} h |
| `valid_time − run_time == lead_days × 24 h` | 854 / 854 |
| GRIB reference date agrees with path date | 854 / 854 |
| `path_fhr == lead_days × 24` | 854 / 854 |

The metadata is authoritative and the path is only ever checked against it.

---

## 4. Accumulation checks

| Check | Result |
|---|---|
| `statistical_process == 1` (accumulation) | 854 / 854 |
| `accum_hours == lead_days × 24` | 854 / 854 |
| Accumulation starts at the run time | 854 / 854 |
| Units | mm on 854 / 854 |
| GRIB messages per retrieved record | 1 on 854 / 854 |

**Records overlap by construction** — all seven of a run start at 00 UTC of the run date.
Daily rainfall is built only by differencing:

| Anti-double-counting check | Result |
|---|---|
| `cumsum(daily)` reproduces the cumulative record | max error **0.000000 mm** |
| Sum of 7 daily values == the 0-7 day record | max error **0.000000 mm** |
| Naive sum of cumulative records (the mistake being guarded) | 192.5 mm vs correct **48.8 mm** |

**One anomaly, reported not clipped.** Exactly **1 of 110,166 daily cells** is negative,
at **−0.0625 mm** — one quantisation unit (2⁻⁴ mm), i.e. the cumulative series is
non-monotone by a single least-significant bit at one point. That is rounding in the
archive, not a data fault. It is left in the data and recorded here; no clipping rule was
applied silently.

---

## 5. Lead checks — the leads genuinely differ

Mean across-lead spread over the India domain: **16.298 mm/day**. Runs with all seven
leads identical: **0 of 122**.

| lead | valid day | mean mm/day | spatial sd | max | dry % |
|---|---|---|---|---|---|
| 1 | run+0 | 6.775 | 11.372 | 422.4 | 20.5 |
| 2 | run+1 | 6.699 | 11.522 | 487.2 | 21.2 |
| 3 | run+2 | 6.786 | 11.860 | 618.1 | 21.4 |
| 4 | run+3 | 6.955 | 12.187 | 433.1 | 21.4 |
| 5 | run+4 | 7.114 | 12.414 | 512.5 | 21.3 |
| 6 | run+5 | 7.251 | 12.878 | 547.9 | 21.1 |
| 7 | run+6 | 7.265 | 13.025 | 677.8 | 21.0 |

Pairwise mean |lead a − lead b| within the same run, mm/day:

|  | L2 | L3 | L4 | L5 | L6 | L7 |
|---|---|---|---|---|---|---|
| **L1** | 5.273 | 6.529 | 6.991 | 7.206 | 7.426 | 7.555 |
| **L2** | | 5.207 | 6.402 | 6.853 | 7.189 | 7.343 |
| **L3** | | | 5.210 | 6.454 | 6.969 | 7.179 |
| **L4** | | | | 5.281 | 6.575 | 7.005 |
| **L5** | | | | | 5.376 | 6.653 |
| **L6** | | | | | | 5.438 |

Differences grow monotonically with separation, as forecast fields must.
**The previous dataset's figure for the same quantity was 0.000000 mm.**

Spatial standard deviation rises with lead (11.37 → 13.03) — longer forecasts are
*noisier*, not smoother. Worth carrying forward, because a downscaler that inherits that
noise will inherit it worst at the leads that matter most for advisories.

---

## 6. Same-valid-day variation across forecast vintages

**2,506 vintage pairs** — the same valid day predicted by two different runs.

| | |
|---|---|
| Bit-identical pairs | **0 of 2,506** |
| Cells differing | mean **84.67%**, minimum **55.92%** |
| MAE between vintages | mean **5.105**, min 1.513, max 9.068 mm/day |
| Correlation between vintages | mean **0.535**, min 0.164 |

Sample:

| valid date | run A | lead A | run B | lead B | MAE | RMSE | corr | cells differ |
|---|---|---|---|---|---|---|---|---|
| 2025-06-02 | 2025-06-02 | 1 | 2025-06-01 | 2 | 2.540 | 6.275 | 0.792 | 80.60% |
| 2025-06-03 | 2025-06-02 | 2 | 2025-06-01 | 3 | 2.161 | 4.309 | 0.746 | 83.07% |
| 2025-06-04 | 2025-06-02 | 3 | 2025-06-01 | 4 | 2.176 | 4.154 | 0.633 | 86.63% |
| 2025-06-03 | 2025-06-03 | 1 | 2025-06-01 | 3 | 2.522 | 4.918 | 0.647 | 84.82% |

A later run disagreeing with an earlier one about the same day is exactly what a genuine
forecast archive must show, and exactly what the previous dataset could not.

---

## 7. Grid alignment and units

| Check | Result |
|---|---|
| Every record 1440 × 721 at 0.25° | 854 / 854 |
| One spatial domain across the manifest | `6.5..38.5N 66.5..100.0E 0.25deg 129x135` |
| Retained latitudes match the IMD grid | exact |
| Retained longitudes match the IMD grid | exact |
| Latitude strictly ascending after the flip | yes |
| Spacing exactly 0.25° on both axes | yes |
| Non-finite values in the cube | **0** |
| Cumulative precipitation non-negative | min **0.0000** |
| Physical magnitude (7-day cumulative) | max **1099.6 mm** |

Resampling was neither performed nor needed — see
[GFS_JJAS2025_ACQUISITION.md](GFS_JJAS2025_ACQUISITION.md) §5.

---

## 8. Temporal leakage

**None found.** Operational rule declared in advance: *an advisory issued at 06:00 UTC on
day D may use only runs with reference time ≤ D 00:00 UTC*, the 00 UTC run being published
around 03:30–05:00 UTC.

- Runs used after their issue time: **0 of 854**
- Runs selected by fixed rule, never by which scores best after the fact
- Daily lead N covers UTC day `run_date + (N−1)`; **lead 1 is the run's own day** and is
  partly elapsed at issue time. Leads 2–7 — **732 of 854 rows** — are fully prospective.

That lead-1 caveat is stated rather than buried: a lead-1 daily total from the 00 UTC run
is a same-UTC-day forecast, causally valid but not a *next-day* forecast.

---

## 9. Raw forecast skill against real gauges — and a day-alignment finding

Target: **KSNDMC / National Water Data Portal daily gauge rainfall, JJAS 2025** — 89,914
station-days, 737 reporting gauges, all 122 days. The locally held IMD gridded product
contains annual and JJAS **sums for 1901–2024 only**, with no daily 2025 field, so it
cannot serve as a daily target here. That is a limitation, not a substitution.

No model, no calibration, no fitting — this is the raw forecast field sampled at the
gauge's own 0.25° cell.

**Day alignment was tested rather than assumed**, and the as-acquired alignment is
probably wrong:

| shift (obs day − forecast valid day) | MAE | RMSE | corr |
|---|---|---|---|
| −1 | 9.741 | 21.161 | 0.354 |
| **0 — as acquired** | 8.812 | 19.676 | 0.450 |
| **+1** | **8.379** | **18.883** | **0.505** |

Skill by lead under both alignments:

| lead | horizon | MAE (shift 0) | corr (shift 0) | **MAE (shift +1)** | **corr (shift +1)** |
|---|---|---|---|---|---|
| 1 | +0 d | 8.812 | 0.450 | **8.379** | **0.505** |
| 2 | +1 d | 8.625 | 0.464 | 8.502 | 0.494 |
| 3 | +2 d | 8.684 | 0.440 | 8.591 | 0.454 |
| 4 | +3 d | **8.503** | 0.447 | 8.546 | 0.447 |
| 5 | +4 d | 8.536 | 0.446 | 8.517 | 0.463 |
| 6 | +5 d | 8.919 | 0.431 | 8.830 | 0.460 |
| 7 | +6 d | 8.952 | 0.437 | 8.895 | 0.460 |

The decisive evidence is not the improvement itself but the **shape**. Under the
as-acquired alignment, lead 4 has the lowest MAE and lead 1 is worse than leads 2–5 —
physically implausible, since a forecast cannot reliably improve with horizon. Under
shift +1, lead 1 becomes the best on both MAE and correlation and skill decays with
horizon, as it must.

The explanation is the standard Indian rain-day convention: a gauge reading dated D is the
24 hours **ending** 08:30 IST on D, i.e. 03:00 UTC on D−1 to 03:00 UTC on D — overlapping
mostly UTC day **D−1**. GFS accumulates 00 UTC to 00 UTC.

**This has not been applied to the data.** It changes the observation join, so it is
reported for a decision rather than silently adopted, and it must be confirmed against the
NWDP data dictionary before training pairs are built. Both alignments are preserved in
`data/sih26074/gfs/skill_alignment.json`. Note this affects the **observation join only** —
it says nothing about the forecast records, whose times are unambiguous in the GRIB.

**Sub-grid variability at 0.25°.** Within a single 0.25° cell on a single day, gauges
disagree with their own cell mean by **4.130 mm/day** on average (84,790 station-days in
cells holding ≥2 gauges). Against a lead-1 MAE of 8.379, a large share of the error is
sub-grid — i.e. not addressable by the 0.25° forecast field itself, however skilful.

> **Correction (2026-09-08).** An earlier version of this line called that share
> *irreducible*. That was not established here and the word has been withdrawn. Whether
> sub-grid variability can be reduced by a downscaler is a separate question, answered in
> [analysis/FORECAST_ERROR_DECOMPOSITION_2025.md](analysis/FORECAST_ERROR_DECOMPOSITION_2025.md):
> the sub-grid share is **23.5% of lead-1 MSE**, a real persistent per-station component
> exists (interleaved correlation 0.897), but at most **2.27%** of total MSE is recoverable
> out-of-sample by any static per-location predictor and only **0.103%** by terrain.

**No skill claim is made here.** Correlation ~0.5 against point gauges, negative bias of
2.4–4.1 mm/day (GFS under-forecasts relative to Karnataka gauges), and a scale mismatch
that inflates every error. This section establishes that the ingestion path produces a
field that behaves like a forecast — not that the forecast is accurate.

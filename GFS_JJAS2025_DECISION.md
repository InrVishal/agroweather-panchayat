# GFS JJAS 2025 pilot — decision

**Date:** 2026-09-08 · Companions:
[GFS_JJAS2025_ACQUISITION.md](GFS_JJAS2025_ACQUISITION.md) ·
[GFS_JJAS2025_DATA_QUALITY.md](GFS_JJAS2025_DATA_QUALITY.md) ·
`GFS_JJAS2025_MANIFEST.csv` · `GFS_CAUSALITY_TEST.py` · `test_grib2_min.py`

---

## 1. The twelve PASS requirements

| # | Requirement | Evidence | |
|---|---|---|---|
| 1 | All required JJAS 2025 runs acquired | 122 / 122 runs, 854 / 854 records, 0 missing | **✓** |
| 2 | GRIB metadata gives initialization time | section 1 reference time, significance 1, on 854 / 854 | **✓** |
| 3 | Valid time and accumulation period correct | `valid − run == lead × 24 h` and `accum_hours == lead × 24` on 854 / 854 | **✓** |
| 4 | Leads genuinely differ | pairwise 5.207–7.555 mm/day; 0 of 122 runs identical | **✓** |
| 5 | Same valid day differs across vintages | 2,506 pairs, **0 bit-identical**, 84.67% of cells differ | **✓** |
| 6 | No temporal leakage | 0 violations of the declared 06:00 UTC issue rule | **✓** |
| 7 | APCP accumulation semantics verified | `statistical_process == 1`, starts at run time, mm, on 854 / 854 | **✓** |
| 8 | Grid alignment verified | exact lattice coincidence; **no resampling performed** | **✓** |
| 9 | Independent parsing check passes | bit-identical to NCEP's own subsetter across packing templates | **✓** |
| 10 | No duplicate accumulation introduced | `cumsum(daily)` reproduces cumulative to **0.000000 mm** | **✓** |
| 11 | Manifest complete | 854 rows × 35 columns, 0 duplicate sha256 | **✓** |
| 12 | All automated causality tests pass | 10 / 10 gate groups, 0 failures | **✓** |

---

## 2. Decision

# PASS — FORECAST DATA PATH VERIFIED

---

## 3. What this PASS means, and what it does not

**It means:** we now possess a verified quantitative forecast-field input with explicit
initialization and valid times, both read from the GRIB records themselves.

**It does not mean we can forecast Panchayat rainfall.** The field is 0.25°. Within one
0.25° cell on one day, gauges disagree with their own cell mean by **4.130 mm/day**. That
gap is the project's actual problem and this pilot does not touch it.

> **Follow-up (2026-09-08).** The recommended next experiment in §6 was carried out:
> [analysis/FORECAST_ERROR_DECOMPOSITION_2025.md](analysis/FORECAST_ERROR_DECOMPOSITION_2025.md).
> Its verdict is **DO NOT PROCEED — SUB-GRID SIGNAL INSUFFICIENT**, so the multi-season
> acquisition contemplated below should not be started. This pilot's PASS stands: it is a
> verdict on the *data path*, which is sound. The decomposition is a verdict on the
> *scientific opportunity*, which is not.

**It does not mean the GFS forecast is accurate.** Against Karnataka gauges: correlation
~0.5, MAE 8.4–8.9 mm/day on a 9.25 mm/day mean, and a negative bias of 2.4–4.1 mm/day.

**It does not mean the residual architecture works.** No model was trained, and the
GAT+MDN result stands where it was: a plain ridge beat it, its RMSE and correlation were
the worst of any model tested, and the node-shuffle control failed at −0.21 mm. Correct
forecast data removes an excuse, not a result.

---

## 4. Two findings that must travel with the data

**4.1 The observation day-join is probably off by one.** Tested rather than assumed. Under
the as-acquired alignment lead 4 has the lowest MAE and lead 1 is worse than leads 2–5 —
a forecast cannot improve with horizon, so the shape is wrong. Shifting the gauge day by
+1 makes lead 1 best (MAE 8.379, corr 0.505) and skill decay monotonically, consistent
with the Indian convention that a reading dated D covers the 24 h ending 08:30 IST on D.

**Not applied.** It changes the observation join, so it is a decision, not a silent fix,
and it should be confirmed against the NWDP data dictionary. It concerns the **gauge
join only** — the forecast records' own times are unambiguous.

**4.2 Lead-1 is a same-UTC-day forecast.** Daily lead N covers UTC day `run_date + (N−1)`,
so lead 1 is the run's own day and is partly elapsed at a 06:00 UTC issue time. It is
causally valid but is not a next-day forecast. Leads 2–7 (732 of 854 rows) are fully
prospective. Any report quoting "day-1 skill" must say which of these it means.

---

## 5. Requested summary

| | |
|---|---|
| Acquisition | 122 / 122 runs, 854 / 854 records, 0 failed, 0 duplicates, 0 missing |
| Causality | `run_time < valid_time` on 854 / 854; run time from GRIB §1; path checked against metadata, never used as a source; 0 leakage violations |
| Same-day vintage | 2,506 pairs, 0 bit-identical, 84.67% of cells differ, mean MAE 5.105 mm/day |
| Lead difference | pairwise 5.207–7.555 mm/day, monotone in separation; 0 of 122 runs with identical leads |
| Spatial alignment | exact 0.25° lattice coincidence with the IMD grid; index selection + latitude flip only; no interpolation, no wrap |
| APCP semantics | cumulative from run time, overlapping by construction; daily built by differencing; double-count guard exact to 0.000000 mm |
| Cost | **594.5 MB** transferred, **23.5 MB** retained (+1.46 MB manifest and provenance) |
| **Decision** | **PASS — FORECAST DATA PATH VERIFIED** |

---

## 6. Recommended next experiment — one, not several

**Do not download the remaining four seasons yet, and do not train anything.**

The pilot proved the *path*. It did not prove that the path is worth 2.3 GB more, because
one number in §9 of the data-quality report changes the arithmetic of the whole project:
**half the gauge-scale error is sub-grid variability at 0.25°.**

The single next experiment should be:

> **Resolve the day-alignment question, then measure how much of the remaining gauge-scale
> error is reducible at all** — using JJAS 2025 alone, which is already on disk.

Concretely: confirm the rain-day convention against the NWDP documentation; rebuild the
join under the confirmed convention; then decompose the lead-1 error into (a) the
within-cell component measured here, (b) systematic cell-level bias, and (c) the remainder
actually available to a downscaler.

That is a measurement, not a model, and it costs nothing further to acquire. If (c) turns
out to be small, no amount of additional seasons or architecture will help, and the
project should know that before spending either. If (c) is substantial, the case for
acquiring 2021–2024 is quantitative rather than assumed.

The design of that experiment should be settled separately, as instructed.

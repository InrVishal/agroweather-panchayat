# Forecast source investigation — SIH26074

**Date:** 2026-09-08 · **Status of previous forecast dataset:** INVALID (see
[GAT_MDN_TRAINING_RESULTS.md](GAT_MDN_TRAINING_RESULTS.md) §1)
**Evidence:** `data/forecast_probe/` · **Decoder:** `grib2_min.py` · **Probe:** `gfs_probe.py`

Every claim below was produced by a live request made today. Nothing is quoted from
documentation without a matching measurement.

---

## 1. What the previous dataset got wrong, stated as a requirement

`training_pairs_real.npz` failed because `issue_date` was **computed** as
`valid_date − lead + 1` and attached as a label to a forecast that was never re-fetched
from that run. All seven leads therefore hold byte-identical values.

So the test a source must pass is not "does it have a lead column" but:

> **Does the source itself tell us when the model was run?**

A source that only lets us *derive* the run time from the valid time reproduces exactly
the failure we are trying to correct.

---

## 2. Decision table

| Source | Real forecast? | Run time available? | Lead available? | Historical years | Credentials | Karnataka subset | Decision |
|---|---|---|---|---|---|---|---|
| **NOAA GFS 0.25° — AWS `noaa-gfs-bdp-pds`** | **yes** | **yes — GRIB2 §1 reference time** | **yes — GRIB2 §4** | **2021-03-23 → present** (verified) | **none** | record byte-range, crop locally | **SELECTED** |
| NOAA GFS — NOMADS GRIB filter | yes | yes (same GRIB) | yes | **last ~10 days only** (verified: −8 d OK, −15 d HTTP 403) | none | **true server-side subset, 711 B** | live use only |
| NOAA GFS — NOMADS OPeNDAP | — | — | — | — | — | — | **RETIRED** (SCN 25-81) |
| ECMWF open data — AWS `ecmwf-forecasts` | yes | yes (GRIB2 + `.index`) | yes (`step`) | 0.4° from **2023-01-18**; 0.25° from **2024-02-29** (verified) | none | index byte-range, crop locally | viable **second choice** |
| ECMWF MARS / TIGGE | yes | yes | yes | deep | **required** | — | not pursued — brief asks for credential-free |
| Open-Meteo **Previous Runs API** | yes | **no — only an N-day offset** | yes (1–7, genuinely distinct) | **2024-01-18 → present** (bisected) | none | native point API | **conditional / cross-check only** |
| Open-Meteo **Historical Forecast API** (the one used before) | yes, but stitched | **no** | **no — one series, no leads** | 2016 → | none | native point API | **REJECTED — cause of the current failure** |
| ERA5 / NCEP R1 reanalysis | **no — analysis, not forecast** | n/a | n/a | deep | — | — | **excluded by the brief** |

---

## 3. NOAA GFS — the required findings

| Question | Answer, as measured |
|---|---|
| Available years | `gfs.20210323/00/atmos/…f024` is the **earliest** 0.25° pgrb2 on S3 (bisected). Verified present at 2021-06-01, 2022-07-10, 2023-07-10, 2024-07-10, 2025-07-10, 2026-08-20 |
| Initialization times | **00, 06, 12, 18 UTC** — all four cycle directories present |
| Lead times | f000…f384. **All seven day-accumulations (`0-1 day` … `0-7 day`) present** at 2021-06-15, 2024-07-10 and 2025-07-10 |
| Precipitation variable | `APCP:surface` — GRIB discipline 0, category 1, number 8; **units mm** (kg m⁻²) |
| Spatial resolution | 0.25° × 0.25°, 1440 × 721, 90 N→90 S, 0 → 359.75 E (read from GRIB §3) |
| File format | GRIB2, complex packing with 2nd-order spatial differencing (template **5.3**), no bitmap |
| Public access | anonymous HTTPS; no key, no account, no request signing |
| Programmatic download | yes — `.idx` sidecar gives the byte offset of every record; HTTP `Range` returns **HTTP 206** |
| Server-side subsetting | **not on S3.** Record-level only: one APCP record = the whole globe, 0.53–0.81 MB |
| Karnataka-only retrieval | not from the archive. The NOMADS filter does it (711 B vs 526 KB, **740×**) but keeps only ~10 days |

### 3.1 The GRIB metadata, read from the bytes

`eccodes` has no native library for Python 3.14 on this machine, so `grib2_min.py` was
written to parse the format directly. That is the stricter option anyway: the brief says
*"Do not assume the file name implies the run time."*

Record `gfs.20240710/00/atmos/gfs.t00z.pgrb2.0p25.f024`, `:APCP:surface:0-1 day acc fcst:`,
bytes 429908928–430435094, **sha256 `5e39ea34…3de7ba0f`**:

```
Section 1  significance_of_reference_time = 1   ("start of forecast")
           REFERENCE TIME                 = 2024-07-10T00:00:00Z   <-- the model run time
           type_of_data                   = 1   ("forecast products")
Section 3  1440 x 721, 0.25 deg, lat1 90.0  lon1 0.0  lat2 -90.0  lon2 359.75
Section 4  template 4.8, category 1 number 8 (APCP)
           generating_process_type        = 2   ("forecast")
           forecast_time                  = 0 hours   (start of the accumulation window)
           statistical_process            = 1   ("accumulation")
           length_of_time_range           = 24 hours
           END OF OVERALL TIME INTERVAL   = 2024-07-11T00:00:00Z   <-- the valid time
```

**The run time and the valid time are both stated in the file. Neither is inferred.**
The filename was never trusted; `gfs.20240710/00/` merely agrees with what §1 says.

### 3.2 The decoder was independently verified

A hand-written decoder is a liability unless it is checked against something that did not
come from the same reasoning. Two checks were run.

**Physical check.** Global field: min 0.00, max 248.69 mm, **mean 2.587 mm/day**, 24.3%
dry. Sahara (25 N, 10 E) 0.00 mm; Western Ghats coast (15 N, 74 E) 26.62 mm; interior
Karnataka (14 N, 77.5 E) 0.2 mm against 8.0 mm on the Ghats crest at the same latitude.

**Independent-implementation check.** The NOMADS filter re-encodes its output with
**simple packing (template 5.0)** — a different code path in this decoder and a different
encoder at NCEP. Same run (2026-09-05 00Z, f024), same window:

```
NOMADS server-side subset : mean 0.5383  max 5.125   (711 bytes, template 5.0)
S3 global record, cropped : mean 0.5383  max 5.125   (526,031 bytes, template 5.3)
MAX ABSOLUTE DIFFERENCE   : 0.0000000000 mm      arrays identical: True
```

One real bug was found and fixed by this process: NCEP starts each complex-packing header
sub-array on an **octet boundary**, which the WMO template does not require. Without that
alignment the packed values are read six bits early and the field reconstructs to
min −29917 mm. The wrong version was physically absurd, which is how it was caught — the
same "a result that looks impossible is a bug hypothesis first" rule that caught the IDW
self-inclusion leak.

### 3.3 Acceptance test — PASSED

```
        REAL RUN 2025-07-05 00Z                REAL RUN 2025-07-06 00Z
        (GRIB §1 reference_time)               (GRIB §1 reference_time)
             |                                      |
   +1d -> valid 2025-07-06   5.38 mm       +1d -> valid 2025-07-07   4.73 mm
   +2d -> valid 2025-07-07   3.24 mm       +2d -> valid 2025-07-08   2.73 mm
   +3d -> valid 2025-07-08   2.66 mm       +3d -> valid 2025-07-09   3.98 mm
                    (Karnataka-window mean, mm/day)
```

- **Leads within one run are different fields.** 5.38 / 3.24 / 2.66 — not the duplication
  that invalidated the previous dataset.
- **Runs are distinguishable.** Valid day 2025-07-07 is 3.24 mm seen from the 07-05 run
  and 4.73 mm seen from the 07-06 run. A later run disagrees with an earlier one about the
  same day, which is what a forecast archive must do and what the previous file could not.
- Every `reference_time` printed above was read from the record, not from the path.

---

## 4. ECMWF — a genuine open archive exists, and it is shorter

The brief asked whether a historical open ECMWF forecast archive exists without
credentials. **It does**, contrary to the common assumption that ECMWF forecasts require
MARS access.

`s3://ecmwf-forecasts` is anonymous and holds `YYYYMMDD/HHz/{ifs,aifs-single,aifs-ens}/…`,
with a JSON-lines `.index` beside every GRIB giving `_offset` and `_length` per field —
the same byte-range trick as GFS. For 2025-07-05 00Z step 24 the `tp` record is
**819,092 bytes at offset 13,358,331**, carrying `date 20250705`, `time 0000`, `step 24`,
`class od`, `type fc`.

The limit is depth:

| Resolution | Earliest date | Method |
|---|---|---|
| 0.4° (`0p4-beta`) | **2023-01-18** | earliest prefix in the bucket |
| **0.25° (`ifs/0p25/oper`)** | **2024-02-29** | bisected |

`data.ecmwf.int` itself answered HTTP 429 (rate-limited) on most probes and 404 beyond
~20 days, so the S3 mirror is the usable path.

**Why it is second, not first:** 0.25° ECMWF starts 2024-02-29, so it cannot reach JJAS
2021–2023. GFS covers all five seasons at the same resolution. ECMWF is the natural
cross-check for 2024–2025, and IFS precipitation is generally the stronger forecast — but
this phase needs the years first.

---

## 5. Open-Meteo — real leads, but the run time is never stated

The brief allowed Open-Meteo only if its run semantics can be **independently verified**,
so no bulk download was made. A point probe at Alur (12.9758 N, 76.0047 E) was run instead;
raw responses are in `data/forecast_probe/openmeteo/`.

**What passes.** The Previous Runs API exposes `precipitation_previous_day1…7` (hourly
only — the daily equivalents return HTTP 400). Over JJAS 2025, 122 days:

- mean spread across the seven leads: **3.49 mm/day**
- days on which all seven leads are identical: **11 / 122** (dry days)
- pairwise identical-day rate: 20–36%, as expected for a mostly-dry variable

So these are genuinely different forecasts, not the duplication in the current file.
Coverage was bisected to **run date 2024-01-18** and is internally consistent: lead 1 first
appears on valid 2024-01-19, lead 3 on 2024-01-21, lead 7 on 2024-01-25 — one archive
start, seen through seven offsets.

**What fails.** The response contains `latitude, longitude, generationtime_ms,
utc_offset_seconds, timezone, elevation, hourly_units, hourly` — **and no model run time at
any level.** The run is identified only as "N days before the valid day". The
initialisation hour is never stated, and `best_match` does not say which model produced a
given value.

That is precisely the defect being corrected. Reconstructing `issue_date` from
`valid_date − N` is the operation that invalidated the last dataset; it would be no more
defensible for being one step better documented.

**Verdict: UNSUITABLE as the primary source for the declared lead-time experiment.**
Usable only as an independent cross-check of GFS values for 2024 onward, and only if
labelled as such.

For completeness, the **Historical Forecast API** used to build the current file returns a
single stitched best-estimate series with no lead dimension at all. It was never capable of
supporting a lead-time experiment; the seven leads in `training_pairs_real.npz` could not
have come from it, because it only ever returns one.

---

## 6. What was checked and rejected

- **ERA5, NCEP/NCAR R1** — same-time analyses, not forecasts. Excluded by the brief, and
  by the causality rule in [DATA_LEAKAGE_AUDIT.md](DATA_LEAKAGE_AUDIT.md) §2.1. The NCEP R1
  fields already in this project stay where they are: labelled *historical atmospheric
  state*, never forecast inputs.
- **NOMADS OPeNDAP** (`nomads.ncep.noaa.gov/dods/gfs_0p25`) — returns a retirement notice
  citing Service Change Notice 25-81. Any recipe depending on it is dead.
- **IMD block forecasts** — no public archive was found. Nothing in this plan may be called
  an IMD block forecast; see §7.

---

## 7. Naming rule, carried into every downstream report

GFS is a global grid. Aggregating it to Karnataka blocks through real gauge coordinates and
real `Block Code` membership is legitimate, and it must be called:

> **"real NWP forecast (NOAA GFS 0.25°) aggregated to block level"**

It is **never** "IMD block forecast". No IMD-issued block product is being used, and the
project has already been burned once by a label that outran the data.

---

## 8. Decision

**SOURCE VERIFIED — READY FOR ACQUISITION**

**NOAA GFS 0.25° (`s3://noaa-gfs-bdp-pds`), APCP surface day-accumulations, 00 UTC cycle.**

| Criterion | Status |
|---|---|
| Real forecast, not analysis | GRIB §1 `type_of_data = 1`, §4 `generating_process_type = 2` |
| Run time direct from source | GRIB §1 reference time, significance 1 |
| Lead time direct from source | GRIB §4 forecast time + accumulation interval |
| `valid = run + lead` | 2024-07-10T00Z + 24 h = 2024-07-11T00Z, both stated in the record |
| Leads distinct | 5.38 / 3.24 / 2.66 mm from one run |
| Runs distinguishable | 3.24 vs 4.73 mm for the same valid day |
| Covers the gauge record | 2021-03-23 → present, all five JJAS seasons |
| No credentials | anonymous HTTPS |
| Decoder verified | bit-identical to NCEP's own subsetter |

Acquisition plan: [FORECAST_ACQUISITION_PLAN.md](FORECAST_ACQUISITION_PLAN.md).
**No bulk download has been executed.**

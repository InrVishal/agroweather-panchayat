# Forecast acquisition plan — NOAA GFS 0.25°

**Date:** 2026-09-08 · Source selected in
[FORECAST_SOURCE_INVESTIGATION.md](FORECAST_SOURCE_INVESTIGATION.md)
**Status: NOT EXECUTED.** This document is the specification. No bulk download has run.

---

## 1. What will be acquired

| | |
|---|---|
| Source | `s3://noaa-gfs-bdp-pds` (NOAA Open Data Dissemination), anonymous HTTPS |
| Model | NCEP GFS, global, 0.25° |
| Cycle | **00 UTC only** |
| Records | `APCP:surface:0-N day acc fcst` for N = 1…7, from `f024, f048, … f168` |
| Variable | total precipitation, GRIB discipline 0 / category 1 / number 8, **mm** |
| Grid | 1440 × 721, 0.25°, read from GRIB §3 per record — never assumed |
| Window kept | 11.5–18.5 N, 74.0–78.75 E → **29 × 20 cells** (gauge bbox 11.67–18.37 N, 74.20–78.52 E, padded) |
| Seasons | JJAS (1 Jun – 30 Sep) |
| Years | **2021, 2022, 2023, 2024, 2025** — the intersection of GFS 0.25° (from 2021-03-23) and the gauge record |

### Why the 00 UTC cycle only

The gauge observations are daily totals. The `0-N day acc` records from the 00 UTC run
close on 00 UTC boundaries, so one record difference gives one forecast day aligned to a
calendar day. Adding 06/12/18 quadruples the volume and introduces a day-boundary mismatch
that would have to be modelled rather than measured. If the 00 UTC to IST offset (05:30)
turns out to matter, it is a declared, documented offset — not a silent one.

### Daily rainfall from cumulative records

GFS publishes cumulative accumulations from the run time, not per-day buckets:

```
rain(lead day N) = APCP[0-N day acc] − APCP[0-(N−1) day acc]        N = 2…7
rain(lead day 1) = APCP[0-1 day acc]
```

Both operands are quantised at 2⁻⁴ mm, so the difference carries at most 0.0625 mm of
quantisation error. Verified present for all seven N at 2021-06-15, 2024-07-10 and
2025-07-10.

**Negative differences must be counted and reported, not clipped silently.** A cumulative
series should be monotone; if it is not, that is a finding about the data, and it belongs
in the acquisition report before any clipping rule is applied.

---

## 2. Cost — measured, not estimated

Per-record sizes were read from the `.idx` sidecars, so these are actual byte counts.

| | |
|---|---|
| One run, 7 lead-day records | 0.53 + 0.62 + 0.67 + 0.72 + 0.75 + 0.78 + 0.80 = **4.87 MB** |
| JJAS = 122 days × 5 seasons | **610 runs** |
| **Total transfer** | **610 × 4.87 MB = 2.90 GB** |
| **Retained on disk** (Karnataka window, float32) | **9.9 MB** |

2.90 GB is a one-off transfer, no credentials, no egress charge on the NODD bucket. The
99.7% discarded is the price of there being no server-side spatial subsetting on the
archive — the NOMADS filter that would avoid it keeps only ~10 days.

If this needs to be smaller, the honest reduction is **fewer years, not fewer checks**:
JJAS 2024–2025 alone is 244 runs = **1.16 GB**.

### Cost-control sequence — the first six steps are already done

| Step | Status |
|---|---|
| 1. test one file/run | done — `gfs.20240710/00/…f024` |
| 2. verify metadata | done — GRIB §1/§3/§4 parsed, [investigation §3.1](FORECAST_SOURCE_INVESTIGATION.md) |
| 3. verify precipitation field | done — global mean 2.587 mm/day, Sahara 0.00, Ghats 26.6 |
| 4. verify run time | done — §1 reference time 2024-07-10T00:00:00Z, significance 1 |
| 5. verify lead time | done — §4 accumulation 24 h ending 2024-07-11T00:00:00Z |
| 6. test Karnataka subset | done — 29 × 20 window, bit-identical to the NOMADS subset |
| 7. estimate total size | done — 2.90 GB above |
| **8. bulk acquisition** | **NOT STARTED — awaiting go-ahead** |

---

## 3. Provenance — one record per fetched GRIB record

Written to `data/sih26074/gfs/provenance.jsonl`, one line per record, before any derived
product is built:

```json
{"source": "NOAA Open Data Dissemination",
 "url": "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.20240710/00/atmos/gfs.t00z.pgrb2.0p25.f024",
 "byte_range": "429908928-430435094",
 "idx_line": "596:429908928:d=2024071000:APCP:surface:0-1 day acc fcst:",
 "model": "NCEP GFS 0.25 deg",
 "run_time": "2024-07-10T00:00:00Z",
 "valid_time": "2024-07-11T00:00:00Z",
 "lead_hours": 24,
 "variable": "APCP surface (discipline 0, category 1, number 8)",
 "units": "mm",
 "spatial_resolution": "0.25 deg x 0.25 deg",
 "accumulation_hours": 24,
 "retrieval_date": "2026-09-08T00:00:00Z",
 "sha256": "5e39ea34d8503daf9ca52ff188b362e5743cc0e1f7e0dbe3a72fb38d3de7ba0f"}
```

`run_time`, `valid_time`, `lead_hours`, `units` and `spatial_resolution` are **read out of
the GRIB record**, not out of the key. The key is recorded separately so the two can be
compared: **if the path and the GRIB disagree, the record is rejected, not reconciled.**

Raw bytes are not kept for all 610 runs (2.9 GB of mostly ocean). What is kept is
immutable and sufficient to re-fetch any record exactly: bucket key, byte range, and
sha256 of the retrieved bytes. Two full raw records are kept as fixtures
(`data/forecast_probe/gfs/`) so the decoder can be re-verified without network access.

---

## 4. Block aggregation

```
GFS 0.25 deg APCP  ->  bilinear/nearest sample at real gauge (lat, lon)
                   ->  group by real Block Code from the government topology
                   ->  mean over the gauges in the block
                   ->  block_fc_precip
```

Rules carried from the leakage audit:

- The aggregation runs over **forecast values only**. No observation enters
  `block_fc_precip` — that was checked before and stays checked.
- `station_code`, `gp_code`, `block_code` are used for **joining and grouping only**, never
  as model inputs. The banned-feature guard in
  [DATA_LEAKAGE_AUDIT.md](DATA_LEAKAGE_AUDIT.md) §3 already raises on violation.
- Blocks with fewer than 2 gauges are flagged; results reported with and without them.
- Every report says **"real NWP forecast (NOAA GFS 0.25°) aggregated to block level"**.
  Never "IMD block forecast".

At 0.25°, gauges within the same cell receive the same forecast value. That is a property
of the source and must be reported — it is the same coarse-resolution limit the earlier
phases measured, not something the aggregation fixes.

---

## 5. Gates the new dataset must pass before any model sees it

Written as assertions in the build script, each failing loudly:

| Gate | Rejects |
|---|---|
| `run_time` present in every row and read from GRIB §1 | the previous failure |
| `valid_time == run_time + lead_hours`, both from the record | back-computed dates |
| `run_time < valid_time` strictly | causality violation |
| **max spread of `fc_precip` across leads > 0 on most station-dates** | the duplication that invalidated `training_pairs_real.npz` |
| **the same valid day from two different runs must differ** | a stitched series relabelled as leads |
| row count == station-dates × leads actually fetched | silent 7× inflation |
| `n_years`, `n_stations`, `n_rows` in provenance == measured from the array | the provenance/data mismatch found in the last audit |

The fourth and fifth gates are new. They exist because the last dataset passed a causality
check that was **formally satisfied and substantively wrong**, and nothing then in place
would have caught it.

---

## 6. What this does and does not unlock

**Unlocked:** JJAS 2021–2025 with real run times and real leads — so the **temporal** and
**spatiotemporal** holdouts that `VALIDATION_PROTOCOL.md` calls decisive, and which could
not be run at all on the current file, become executable. Per-lead skill decay becomes a
real measurement instead of seven identical columns.

**Not unlocked:** none of this makes GAT+MDN work. On the data that *could* be evaluated, a
plain ridge beat it in both regimes, its RMSE and correlation were the worst of any model
tested, and the node-shuffle control failed at −0.21 mm. A correct forecast dataset removes
the excuse, not the result. The architecture question stays open and stays separate.

**Superseded:** `training_pairs_real.npz`, `training_pairs_provenance.json` and the 178 MB
`forecast_cache/`. They are **not deleted** — they are the evidence for the audit. The new
dataset must be written to a new path, and `MODEL_RESULTS.md` / `MODEL_LEAKAGE_AUDIT.md`
remain quarantined and uncited.

---

## 7. Next action

Awaiting go-ahead to execute §1 under the cost envelope in §2 (2.90 GB, ~610 runs).
Suggested first step is a **single-season pilot (JJAS 2025, 122 runs, 0.58 GB)**, run end to
end through §5's gates, before committing to all five seasons.

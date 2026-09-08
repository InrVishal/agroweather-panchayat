# ECMWF IFS open data — forecast-semantic probe

**Date:** 2026-09-08 · Script: `ecmwf_semantic_probe.py` ·
Evidence: `data/forecast_probe/ecmwf/` (12 raw GRIB records, `probe_provenance.json`,
`probe_verdict.json`, `probe_log.txt`)

**This is a tiny pilot, not an acquisition.** 3 run dates × 4 steps = **12 records,
11.1 MB**. It answers one question only: does this source expose genuine forecast-run
semantics? It says **nothing** about whether ECMWF carries more usable sub-grid
information than GFS — that requires the same error decomposition, which has not been run.

---

## 1. What was probed

| | |
|---|---|
| Source | `s3://ecmwf-forecasts` (AWS open data), anonymous HTTPS, no credentials |
| Path | `YYYYMMDD/00z/ifs/0p25/oper/YYYYMMDD000000-{step}h-oper-fc.grib2` |
| Access | JSON-lines `.index` sidecar gives `_offset`/`_length` per field → HTTP Range |
| Runs | 2025-07-05, 2025-07-06, 2025-07-07 (00 UTC) |
| Steps | 24, 48, 72, 96 h |
| Variable | `tp` — total precipitation |
| Locations | 3 real Karnataka points: Alur (12.9758 N, 76.0047 E), Ghats crest (13.5 N, 75.0 E), interior plateau (15.0 N, 77.5 E) |
| Transferred | **11.1 MB** (819–1033 kB per record) |

---

## 2. Record metadata, read from the bytes

Example — run 2025-07-05, step 24 h, sha256 `c5444c6c…d9dcf600`,
bytes 13,358,331–14,177,422:

| Field | Value | Read from |
|---|---|---|
| Centre | `ecmf` | GRIB §1 |
| Data type | `fc` (forecast) | GRIB §1 |
| **Reference time (run)** | **2025-07-05T00:00:00Z** | **GRIB §1, significance = 1 "start of forecast"** |
| Product template | 4.8 (accumulation over an interval) | GRIB §4 |
| Statistical process | 1 (accumulation) | GRIB §4 |
| **Accumulation length** | **24 h** | GRIB §4 |
| **Interval end (valid)** | **2025-07-06T00:00:00Z** | GRIB §4 |
| Step / step type | 24, `accum` | ecCodes |
| **Units** | **m (metres)** — multiply by 1000 for mm | ecCodes |
| Grid | 1440 × 721, 0.25° × 0.25° | GRIB §3 |
| Longitude origin | **180.0**, wrapping to 179.75 | GRIB §3 |
| Packing | `grid_ccsds` (template **5.42**) | GRIB §5 |

**Two independent parsers.** The hand-written `grib2_min.py` reads sections 1/3/4/5, and
**ecCodes 2.46.3** reads the same message; the probe asserts they agree on the run time
before using any values. ECMWF uses CCSDS/AEC compression, which the hand-written reader
does not implement, so **values come from ecCodes** while the temporal metadata is
confirmed by both.

> ecCodes was made available by pointing `ECCODES_HOME` at the binary that ships inside
> the `ecmwflibs` wheel (`eccodes_setup.py`). This also produced a third independent check
> of the hand-written GFS decoder: **bit-identical, max difference 0.0000000000 mm.**

---

## 3. Acceptance test

### 3.1 Leads within one run differ — **PASS**

Mean |step(k+1) − step(k)| over the global field, native units (m):

| run | 24→48 h | 48→72 h | 72→96 h | any identical |
|---|---|---|---|---|
| 2025-07-05 | 0.002731 | 0.002666 | 0.002646 | **False** |
| 2025-07-06 | 0.002612 | 0.002663 | 0.002633 | **False** |
| 2025-07-07 | 0.002660 | 0.002728 | 0.002744 | **False** |

### 3.2 Same valid time from different runs differs — **PASS**

| valid time | run A | step A | run B | step B | mean abs diff | cells differing |
|---|---|---|---|---|---|---|
| 2025-07-07 00:00 | 2025-07-05 | 48 | 2025-07-06 | 24 | 0.003251 | **90.04%** |
| 2025-07-08 00:00 | 2025-07-05 | 72 | 2025-07-06 | 48 | 0.003920 | 92.16% |
| 2025-07-08 00:00 | 2025-07-05 | 72 | 2025-07-07 | 24 | 0.005968 | 92.69% |
| 2025-07-09 00:00 | 2025-07-05 | 96 | 2025-07-06 | 72 | 0.004625 | 92.96% |
| 2025-07-09 00:00 | 2025-07-05 | 96 | 2025-07-07 | 48 | 0.006640 | 93.67% |
| 2025-07-08 00:00 | 2025-07-06 | 48 | 2025-07-07 | 24 | 0.003296 | 89.50% |
| 2025-07-09 00:00 | 2025-07-06 | 72 | 2025-07-07 | 48 | 0.003972 | 91.66% |
| 2025-07-10 00:00 | 2025-07-06 | 96 | 2025-07-07 | 72 | 0.004664 | 93.08% |

**Zero bit-identical pairs.** Disagreement grows with vintage separation, as it must.

### 3.3 Run time comes from the record — **PASS**

- GRIB reference date equals the path date on **12 / 12** records — the path is *checked
  against* the metadata, never used to supply it.
- `significance_of_reference_time = 1` and `type_of_data = 1` on **12 / 12**: these are
  forecast products, not analyses.
- **No back-computed issue date.** Nothing is derived from `valid_date − lead`.
- **No reanalysis substitution.** `class = od`, `type = fc`, `stream = oper`.

---

## 4. A real bug this probe caught

The first run of the point sampler reported implausible values. Cause: **ECMWF's longitude
axis starts at 180° and wraps** (180 … 359.75, 0 … 179.75), whereas NCEP GFS starts at 0
and does not wrap. Looking up 76° E on the unwrapped ECMWF axis selected column 0 — 180° E,
in the Pacific.

Fixed by wrapping longitudes into [0, 360) in `grib2_min.grid()`, which is a no-op for GFS.
A regression test now asserts the wrap, that index 720 is 0.0°, and that a Karnataka lookup
resolves to 76.0 E / 13.0 N.

**After the fix** — cumulative `tp` converted to mm:

| run | step | Alur (H) | Ghats crest | Interior plateau |
|---|---|---|---|---|
| 2025-07-05 | 24 h | 4.082 | **81.451** | 1.030 |
| 2025-07-05 | 96 h | 10.651 | 153.641 | 1.511 |
| 2025-07-06 | 24 h | 4.990 | 34.279 | 0.595 |
| 2025-07-07 | 24 h | 2.747 | 19.516 | 0.183 |

The Ghats crest receives 20–80× the interior plateau, which is the expected July orographic
contrast — a physical sanity check the wrong indexing failed.

Daily rainfall at Alur, built as `cum[step] − cum[step−24]` (never by summing cumulative
records):

| run | day 1 | day 2 | day 3 | day 4 |
|---|---|---|---|---|
| 2025-07-05 | 4.082 | 2.419 | 2.563 | 1.587 |
| 2025-07-06 | 4.990 | 2.075 | 1.328 | 0.870 |
| 2025-07-07 | 2.747 | 2.388 | 1.640 | 4.379 |

---

## 5. Verdict

# SOURCE STATUS: VERIFIED — READY FOR ERROR DECOMPOSITION

| Criterion | Result |
|---|---|
| Real forecast, not analysis | `class=od type=fc stream=oper`, `type_of_data=1` |
| Run time direct from the record | GRIB §1 reference time, significance 1 |
| Lead direct from the record | GRIB §4 step + accumulation interval |
| `valid = run + lead` | 2025-07-05T00Z + 24 h = 2025-07-06T00Z, both stated |
| Leads genuinely differ | 0 identical pairs across 3 runs |
| Vintages genuinely differ | 0 identical of 8 pairs; 89.5–93.7% of cells differ |
| No back-computed issue date | nothing derived from `valid_date` |
| No reanalysis substitution | operational forecast stream |
| Independent parsing | ecCodes + hand-written parser agree on run time |
| Credentials | none |

---

## 6. What this does **not** establish

- **Not that ECMWF is better than GFS for this problem.** It is the **same 0.25°
  resolution**. The hypothesis is *better model quality*, aimed at the 63.5% cell-mean
  transient term — and it is a hypothesis, untested.
- **Not that acquisition should begin.** The gate is the error decomposition on the same
  protocol as JJAS 2025.
- **Coverage is shorter:** ECMWF 0.25° starts **2024-02-29**, so JJAS 2021–2023 are
  unreachable. Overlap with the gauge record is JJAS 2024 and 2025 only.
- **Operational friction:** the bucket rate-limits (HTTP 503 SlowDown), so acquisition must
  be sequential with backoff, not parallel as GFS allowed.
- **Units differ from GFS:** ECMWF `tp` is in **metres**, GFS `APCP` in mm. A missing ×1000
  would be a factor-1000 error; the conversion must be read from the record, never assumed.

**No bulk download has been performed. No model has been trained.**

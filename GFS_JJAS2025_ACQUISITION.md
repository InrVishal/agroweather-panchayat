# GFS JJAS 2025 pilot — acquisition record

**Date:** 2026-09-08 · **Version:** `gfs-jjas2025-pilot-1.0.0`
**Script:** `acquire_gfs_jjas2025.py` · **Manifest:** `GFS_JJAS2025_MANIFEST.csv` (854 rows)
**Provenance:** `data/sih26074/gfs/provenance.jsonl` · **Data:** `data/sih26074/gfs/jjas2025_cum.npz`
**Source verified in:** [FORECAST_SOURCE_INVESTIGATION.md](FORECAST_SOURCE_INVESTIGATION.md)

---

## 1. What was acquired

| | |
|---|---|
| Source | `s3://noaa-gfs-bdp-pds` (NOAA Open Data Dissemination), anonymous HTTPS, no credentials |
| Model | NCEP GFS, global, 0.25° |
| Cycle | **00 UTC only** — verified on all 854 records, never substituted |
| Period | 2025-06-01 → 2025-09-30 (JJAS), **122 runs** |
| Records | `APCP:surface:0-N day acc fcst`, N = 1…7, from `f024 … f168` |
| Variable | total precipitation, discipline 0 / category 1 / number 8, **mm** |
| Retained domain | 6.5–38.5 N, 66.5–100.0 E, **129 × 135 at 0.25°** — the exact IMD analysis grid |

| Metric | Value |
|---|---|
| Runs expected | **122** |
| Runs acquired | **122** |
| Records expected (122 × 7) | **854** |
| Records acquired and parsed | **854** |
| Records failed | **0** |
| Missing runs | **none** |
| Duplicate records (by sha256) | **0** |
| **Transferred** | **594.5 MB** (mean 0.696 MB/record) |
| **Retained** | **23.5 MB** cube + 0.49 MB manifest + 0.97 MB provenance |

Predicted transfer in the plan was 4.87 MB/run from the `.idx` sizes; measured
594.5 / 122 = **4.87 MB/run**. The estimate was exact.

---

## 2. One interruption, and why retrying it was not "filling"

The first attempt stopped at run **2025-06-09** with
`RemoteDisconnected('Remote end closed connection without response')` — S3 closing a
connection under six parallel workers. The script did what the plan required: it wrote
`jjas2025_FAILURE.json` and raised, rather than skipping the run.

A transport failure is not missing data, so the fix was bounded retries (5 attempts,
exponential backoff) that **re-request the same byte range and re-verify it**. The
distinction is enforced in code, not by convention:

```python
class DataError(RuntimeError):
    """A genuine problem with the archive contents. Never retried, never filled."""
```

`DataError` — a missing `.idx`, a record absent from the index, a non-206 response, a
short read, or a grid that does not coincide with the IMD axes — still stops the pilot
outright. Only `requests.RequestException` is retried. The completed run needed no
`DataError` path: 854 of 854 records arrived intact.

---

## 3. Metadata is read from the bytes, and the path is checked against it

Every temporal field in the manifest comes from the GRIB message:

| Manifest field | GRIB origin |
|---|---|
| `run_time` | section 1 reference time (significance 1, "start of forecast") |
| `accum_start` | section 1 reference time |
| `accum_end` | section 4 end of overall time interval |
| `accum_hours` | section 4 length of time range |
| `statistical_process` | section 4 (1 = accumulation) |
| `ni, nj, di, dj` | section 3 |

The S3 key is stored **separately** as `key`, `path_run_date` and `path_fhr`, and compared:

```
grib_ref_matches_path == 1  on 854 / 854 records
path_fhr == lead_days * 24  on 854 / 854 records
```

The direction of authority matters. The path never supplies a value; it is only ever
checked against one. Had the two disagreed the record would have been rejected, not
reconciled — which is precisely what the previous dataset failed to do when it wrote a
back-computed `issue_date` as though it were sourced.

---

## 4. Cumulative records, and the one admissible way to make daily rainfall

GFS publishes accumulations **from the run time**, so the seven records of a run overlap
completely — every one starts at 00 UTC of the run date:

```
lead 1  APCP 0-1 day acc   run 00Z -> run+1 00Z
lead 2  APCP 0-2 day acc   run 00Z -> run+2 00Z
...
lead 7  APCP 0-7 day acc   run 00Z -> run+7 00Z
```

Daily rainfall is therefore built by **differencing, never summing**:

```
rain(lead N) = cum[N] - cum[N-1]        rain(lead 1) = cum[1]
```

`daily lead N` covers UTC day `run_date + (N-1)`. Both directions are asserted in
`GFS_CAUSALITY_TEST.py` gate 8, and the guard is shown to be meaningful: naively summing
the cumulative records gives a domain mean of **192.5 mm** against the correct **48.8 mm**
— a fourfold double count that the gate would catch.

The cube on disk stores the **cumulative** fields, unaltered, with the differencing rule
recorded inside the file:

```
note: "cumulative APCP from run time; leads OVERLAP -- daily = cum[N] - cum[N-1]"
```

---

## 5. Grid alignment — no resampling was performed or needed

The plan required that alignment be inspected rather than assumed. It was, and the result
removes the question entirely.

| Property | GFS 0.25° | IMD 0.25° analysis grid |
|---|---|---|
| Longitude convention | 0 → 359.75 E | 66.5 → 100.0 E |
| Latitude ordering | **descending**, 90 N → 90 S | **ascending**, 6.5 → 38.5 N |
| Spacing | 0.25° | 0.25° |
| Cell centres | multiples of 0.25° | multiples of 0.25° |

Both lattices place cell centres on the same multiples of 0.25°, so **every IMD latitude
and longitude is exactly a GFS latitude and longitude** (asserted in
`test_grib2_min.py` test 5). The transformation is therefore:

1. select the 129 latitude indices and 135 longitude indices that match,
2. reverse the latitude axis (GFS descends, IMD ascends).

**No interpolation. No resampling. No wrap** — the India domain lies wholly inside
66.5–100 E, well away from the 0/360 seam. Zero numerical effect, and no opportunity to
manufacture false precision. The acquisition script refuses to continue if the coincidence
ever fails:

```python
if not np.allclose(lat[ii], IMD_LAT) or not np.allclose(lon[jj], IMD_LON):
    raise DataError("GFS axes do not coincide with the IMD grid -- refusing to resample")
```

**Naming.** This is a **0.25° quantitative forecast field** — the coarse forecast
component. It is not Panchayat-scale, and aggregating it to blocks (later, not here) must
be called *"real NWP forecast (NOAA GFS 0.25°) aggregated to block level"*, never an IMD
block forecast.

---

## 6. Manifest schema

`GFS_JJAS2025_MANIFEST.csv`, one row per record, 854 rows, 35 columns:

```
run_time, key, url, byte_start, byte_end, idx_line, record_bytes, sha256,
grib_messages, apcp_records, param, units, domain,
lead_days, lead_hours, accum_start, accum_end, accum_hours,
valid_date, valid_time, path_run_date, path_fhr, grib_ref_matches_path,
statistical_process, generating_process_type, type_of_data,
significance_of_reference_time, ni, nj, di, dj,
cum_min, cum_max, cum_mean, retrieval_date, version
```

`data/sih26074/gfs/provenance.jsonl` carries the same rows as JSON lines. Raw GRIB bytes
were not kept for all 854 records (594 MB, mostly ocean); the bucket key, byte range and
**sha256 of the retrieved bytes** are sufficient to re-fetch and re-verify any record
exactly. Two full raw records are retained as offline fixtures in
`data/forecast_probe/gfs/` so the decoder can be re-verified without network access.

# Grid processing — how raw daily NetCDF became annual and JJAS

Companion to [IMD_GRID_DATASET.md](IMD_GRID_DATASET.md) (provenance) and
[GRID_RESOLUTION_FINDINGS.md](GRID_RESOLUTION_FINDINGS.md) (results).
Implemented in [prepare_imd_grid.py](prepare_imd_grid.py) and [prepare_dem.py](prepare_dem.py).

**The raw yearly NetCDF files are written once, checksummed, and thereafter only read.**
Nothing overwrites them. All derived products go to `data/imd_grid/`.

---

## 1. Pipeline

```
POST RF25=<year> -> IMD_RF25_<year>.nc   (124 files, 3.16 GB, SHA-256 each)
        |
        |  verify against published spec  -- hard error on any mismatch
        v
   daily grid 365|366 x 129 x 135, mm, missing = -999.0
        |
        |  reduce: sum valid days only; carry the valid-day count
        v
   annual_sum, jjas_sum, annual_valid, jjas_valid   [124 x 129 x 135]
        |
        v
   data/imd_grid/imd_grid_annual.npz   (4.6 MB)
```

One year of daily data (25.5 MB) is in memory at a time. The full record is never
materialised as a single ~3 GB array.

---

## 2. Verification before use

Each file is checked against the published specification **before any value is read**.
A mismatch raises; nothing is silently coerced.

| Check | Requirement |
|---|---|
| Grid shape | 129 lat × 135 lon |
| Latitude | 6.5 → 38.5, ascending, evenly spaced 0.25° |
| Longitude | 66.5 → 100.0, ascending, evenly spaced 0.25° |
| Units | `units == "mm"` |
| Missing code | `missing_value == -999.0` |
| Time origin | CF `time_origin` in 1900 |
| Time coverage | every step falls in the expected year |
| Duplicate dates | none |
| Step count | 366 in leap years, else 365 |
| Day continuity | consecutive ordinals, no gaps |

Calendar months are derived **from the CF time axis**, not assumed from array position.

### Result across all 124 files

Every file passed. Observed: 45,291 time steps, 31 leap years, years 1901–2024
continuous with no duplicates, coordinates strictly ascending with no duplicates.

---

## 3. Missing-day handling — the rule that matters most

A day is **valid** when `RAINFALL > -998.0` (the documented no-data code is `-999.0`).

> **Missing days are excluded from the sum. They are never replaced by zero.**

Zero-filling would convert an unobserved period into a spuriously dry year, which at
annual aggregation is indistinguishable from a real drought. Instead each sum is stored
with its **count of valid days**, so completeness is a downstream decision that stays
reversible.

**Inclusion rule** (applied identically in every experiment):

```
usable cell-year  <=>  missing annual days <= 5  of 365/366   (<= ~1.4%)
                  and  missing JJAS   days <= 2  of 122
```

### Observed missingness

| | |
|---|---|
| Mean missing days per land cell-year | **0.00** |
| Median / maximum | 0 / **1** |
| Cell-years with zero missing days | **99.99%** |
| Cell-years exceeding the threshold | **0.000%** |
| Overall missing-data fraction | **0.0000%** |
| Usable cell-years | **615,536 of 615,536 (100.00%)** |

The threshold excludes nothing. It is stated because it must be fixed *before* looking
at results, not because it did any work here.

---

## 4. JJAS

```
jjas_sum = sum of valid daily rainfall in calendar months 6, 7, 8, 9
```

Same validity rule, same exclusion of missing days, months from the CF time axis. This
reproduces the frozen model's `monsoon_sum_JJAS_mm` feature at grid resolution.

Consistency check: **JJAS > annual in 0 cell-years** — impossible by construction, and
confirmed rather than assumed.

---

## 5. Data-quality anomalies — reported, not silently cleaned

### 5.1 Negatives — none

0 negative daily values (excluding the −999 code) across all 124 years.
0 negative annual totals.

### 5.2 Extreme high values — **real, retained**

40 cell-years exceed 12,000 mm. The maximum is **20,754 mm at 25.25 °N, 91.25 °E in
1974**, with neighbouring cells at 19,186 / 16,689 / 15,496 mm the same year.

Those coordinates are **Cherrapunji / Mawsynram in the Khasi Hills** — the wettest place
on Earth — and 1974 is that station's record year. This is not an outlier to be trimmed;
it is the dataset correctly capturing the extreme it is famous for, and it is a good
independent sign that the acquisition and orientation are right. **Retained, unmodified.**

### 5.3 Exactly-zero annual totals — **partly real, partly artifact**

4,245 land cell-years (0.69%) record exactly 0 mm, spread across 163 distinct cells and
across all decades. Two clearly different populations:

| Population | Cells | Pattern | Interpretation | Action |
|---|---|---|---|---|
| Arid but observed | ~98 | zero in **1–5** years; long-run mean ≈ 400–450 mm; located 22–23 °N, 68.5–68.75 °E (**Kutch / Saurashtra coast**) | genuine rainless years in an arid region | **retained** |
| Structurally unobserved | 24 | zero in **>100 of 124** years, with a handful of large values; located 22–22.75 °N, 92.75–93 °E and similar frontier cells (**Mizoram / Bangladesh / Myanmar border**), also 24.25 °N 91.5 °E and 29.5 °N 96.25 °E | inside the interpolation domain but effectively no gauge behind them | **excluded** |

**Exclusion rule, stated before it was applied to any model:**

> A cell is excluded if its **median annual rainfall over 1901–2024 is exactly 0 mm**.

A cell whose *typical* year records no rain at all is not a dry cell; it is an unobserved
one. The rule removes **24 cells of 4,964 (0.48%)**, leaving **4,940**. It does not touch
genuinely arid cells — Kutch has occasional rainless years but a median near 400 mm, so
it is retained in full.

Usable cell-years after exclusion: **612,560**.

This is a judgement call and it is disclosed as one. Rerunning with the cells left in
does not change the direction of any conclusion in the findings; it adds a small amount
of artifact variance that would, if anything, flatter the downscaler.

---

## 6. Elevation

`prepare_dem.py`, ETOPO 2022 60 arc-second, subset to the India window over OPeNDAP.
Per 0.25° IMD cell, computed over land samples only (`z > 0`), median 224 samples per
cell:

`elev_mean`, `elev_std`, `elev_min`, `elev_max`, `elev_relief = max − min`, `land_frac`.

Observed: 11,943 cells with land elevation; mean elevation 0 – 5,956 m; within-cell std
0 – 1,365 m (median 101 m); within-cell relief median 483 m, max 6,016 m.
Full-window elevation range −5,228 … **8,157 m**.

**Cells with no above-sea-level sample are recorded as missing, not filled.** No
elevation value is fabricated, estimated, or fetched from an unrecorded API.

### An orientation error that was caught, and how

The first DEM run produced a maximum elevation of **699 m** across a window that contains
the Himalaya, and found land in only **26 of 17,415** cells. The file is named
`ETOPO_2022_v1_60s_N90W180_surface.nc`, so the latitude axis was assumed to descend from
+90. It does not — the coordinate variable **ascends from −90**, and the window had
quietly pulled the southern Indian Ocean.

The fix was not just new indices. `prepare_dem.py` now **downloads the latitude and
longitude coordinate variables for the same index window and asserts they match**, plus a
sanity check that the window actually spans India. A reconstructed coordinate axis is an
assumption; a fetched one is evidence. After the fix the window verifies at
6.0083–39.0083 °N, 66.0083–100.5083 °E and the peak reads 8,157 m.

Worth recording because the failure was silent: nothing errored, and a model trained on
it would have produced clean-looking, entirely meaningless elevation coefficients.

---

## 7. Reproducing

```
py prepare_imd_grid.py --start 1901 --end 2024
py prepare_dem.py
py GRID_RESOLUTION_TEST.py
py GRID_RESIDUAL_TEST.py --coarse-deg 2.0 --n-perm 20
py GRID_RESIDUAL_TEST.py --coarse-deg 1.0 --n-perm 20 --out grid_residual_results_1deg.json
```

| | |
|---|---|
| Pipeline version | `imd-grid-prep-1.0.0` |
| DEM version | `etopo2022-60s-india-1.0.0` |
| Experiment version | `grid-residual-1.0.0` |
| Seed | `20260907` |
| Python / NumPy / SciPy | 3.14.0 / 2.4.2 / 1.17.0 |
| Raw acquisition | 2026-09-07T17:34:07Z, 124 files, 3.16 GB |
| Checksums | `data/imd_grid/checksums.json`, `data/imd_grid/dem_provenance.json` |

No new package was installed. NetCDF is read with `scipy.io.netcdf_file`; the OPeNDAP
`.dods` payload is parsed directly.

Raw yearly files live outside the repository (`--raw-dir`, default `raw_imd_grid`) and
are exactly reproducible from the recorded checksums.

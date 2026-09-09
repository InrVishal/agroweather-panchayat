# IMD 0.25° gridded rainfall — dataset provenance

Acquisition record for the official IMD high-resolution gridded rainfall dataset used
in `GRID_RESOLUTION_FINDINGS.md`. No third-party mirror was used; every byte came from
the IMD Pune portal. No credentials were requested or required.

---

## Primary dataset

```
Provider            : India Meteorological Department (IMD), Pune
                      Climate Research & Services / Climate Monitoring & Prediction Group
Dataset             : High Spatial Resolution Daily Gridded Rainfall, 0.25° x 0.25°
Official page       : https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html
Download mechanism  : HTTP POST to https://www.imdpune.gov.in/cmpg/Griddata/RF25.php
                      form field  RF25=<year>,  one NetCDF file per year
Spatial resolution  : 0.25 degree (~27.6 km N-S, ~25.8 km E-W at 22°N)
Grid                : 135 longitude x 129 latitude = 17,415 points
Extent              : 66.5°E .. 100.0°E,  6.5°N .. 38.5°N
Temporal resolution : daily
Period acquired     : 1901 - 2024  (124 files)
Units               : mm  (variable RAINFALL, attribute units = "mm")
Missing value       : -999.0  (both missing_value and _FillValue)
Format              : NetCDF classic (CDF-1), variables LONGITUDE, LATITUDE, TIME, RAINFALL
Time axis           : "days since 1900-12-31 00:00:00", CF-1.0
Producer note       : file history shows FERRET conversion from the native .grd binaries
License / terms     : IMD disclaimer — "India Meteorological Department cannot guarantee
                      that the data are correct in all circumstances"; IMD accepts no
                      liability for errors or losses arising from use.
                      **Citation required: Pai et al. (2014).**
Downloaded          : 2026-09-07
Reader              : scipy.io.netcdf_file (no new dependency added)
```

**Per-file SHA-256 checksums for all 124 files: `data/imd_grid/checksums.json`**, together
with byte size, day count, and the download timestamp. That file is the authoritative
acquisition record; the summary below is a convenience.

### Citation

> Pai D.S., Latha Sridhar, Rajeevan M., Sreejith O.P., Satbhai N.S. and Mukhopadhyay B.,
> 2014: Development of a new high spatial resolution (0.25° X 0.25°) long period (1901-2010)
> daily gridded rainfall data set over India and its comparison with existing data sets
> over the region. *MAUSAM*, 65, 1, 1-18.

---

## Secondary dataset — elevation

Elevation is **not** part of the IMD product. It was acquired separately, because the
residual model needs a physically meaningful fine-scale covariate and none existed in
this repository.

```
Provider            : NOAA National Centers for Environmental Information (NCEI)
Dataset             : ETOPO 2022 v1, 60 arc-second surface elevation
Official endpoint   : https://www.ngdc.noaa.gov/thredds/dodsC/global/ETOPO2022/60s/
                      60s_surface_elev_netcdf/ETOPO_2022_v1_60s_N90W180_surface.nc
Access method       : THREDDS OPeNDAP array subset (India window only, ~16 MB
                      transferred instead of the ~900 MB global grid)
Native resolution   : 60 arc-second (~1.85 km) -> 15 x 15 = 225 samples per IMD cell
Window              : lat 6.0°N .. 39.0°N, lon 66.0°E .. 100.5°E  (1981 x 2071)
Units               : metres
Vertical datum      : EGM2008 (EPSG:3855)
Horizontal CRS      : WGS 84 (EPSG:4326)
Fill value          : -99999.0
License             : U.S. Government work, NOAA NCEI — public domain
Downloaded          : 2026-09-07
```

SHA-256 of the retrieved payload, the exact index window, and the full metadata are in
`data/imd_grid/dem_provenance.json`.

**No elevation value is fabricated, estimated, or interpolated from an API.** Cells with
no above-sea-level sample are recorded as missing, not filled.

---

## Transformations applied

Every step is implemented in `prepare_imd_grid.py` and `prepare_dem.py`; both are
deterministic and re-runnable. **The raw yearly NetCDF files are never modified or
overwritten** — they are written once, checksummed, and only read thereafter.

### Rainfall: daily → annual and JJAS

For each year, `prepare_imd_grid.py`:

1. Downloads `IMD_RF25_<year>.nc` (skipped if already present) and computes its SHA-256.
2. **Verifies the file against the published specification before use** — grid shape
   129 × 135, latitude and longitude ascending and evenly spaced at 0.25°, exact extent,
   `units == "mm"`, `missing_value == -999.0`, CF time origin in 1900. Any mismatch is a
   hard error; nothing is silently coerced.
3. Derives the calendar month of every time step **from the CF time axis**, not assumed
   from position, and checks: all steps fall in the expected year, no duplicate dates,
   365/366 steps as the calendar requires, and strict day-by-day continuity.
4. Marks a day valid when `RAINFALL > -998.0`.
5. Sums valid days only. **Missing days are excluded from the sum, never replaced by
   zero** — zero-filling would turn an unobserved year into a spuriously dry one.
6. Stores alongside each sum the *count of valid days*, so a completeness threshold can
   be applied downstream rather than being baked in irreversibly.
7. Records data-quality probes: negative non-missing daily values, and the maximum daily
   value.

JJAS is the sum over calendar months 6, 7, 8, 9, matching the frozen model's
`monsoon_sum_JJAS_mm` feature, computed by the same rule.

Only one year of daily data (25.5 MB) is ever held in memory, so the 124-year record is
processed without building a ~3 GB array.

**Completeness rule, applied in the analysis rather than in the reduction:** a cell-year
is usable if it has **≤ 5 missing days of 365/366** and **≤ 2 missing JJAS days of 122**.
The rule is applied identically everywhere and the excluded fraction is reported.

### Elevation: 60 arc-second → per IMD cell

`prepare_dem.py` reconstructs the DEM coordinates from the documented geotransform
(rather than trusting an assumed orientation), bins every sample into its 0.25° IMD cell,
and computes over **land samples only** (`z > 0`): `elev_mean`, `elev_std`, `elev_min`,
`elev_max`, `elev_relief = max − min`, and `land_frac`.

`elev_relief` and `elev_std` are the within-cell terrain-variation measures. They exist
because reducing a 700 km² cell to a single elevation discards exactly the orographic
detail a downscaler would need.

---

## Outputs

| File | Contents |
|---|---|
| `data/imd_grid/imd_grid_annual.npz` | `lat`, `lon`, `years`, `annual_sum`, `jjas_sum`, `annual_valid`, `jjas_valid`, `days_in_year`, pipeline version, source URL, missing code |
| `data/imd_grid/checksums.json` | per-year filename, bytes, SHA-256, day count, QC probes, download timestamp, Python/NumPy versions |
| `data/imd_grid/imd_grid_dem.npz` | per-cell `elev_mean`, `elev_std`, `elev_min`, `elev_max`, `elev_relief`, `land_frac` |
| `data/imd_grid/dem_provenance.json` | DEM source, window, SHA-256, datum, licence |

Raw yearly NetCDF files are kept outside the repository (default `--raw-dir`, overridable);
they total ~3.1 GB and are exactly reproducible from the recorded checksums.

### Reproduce

```
py prepare_imd_grid.py --start 1901 --end 2024
py prepare_dem.py
py GRID_RESOLUTION_TEST.py
py GRID_RESIDUAL_TEST.py --coarse-deg 2.0
```

Pipeline version `imd-grid-prep-1.0.0`; DEM version `etopo2022-60s-india-1.0.0`;
experiment version `grid-residual-1.0.0`; seed `20260907`.

---

## Relationship to the frozen baseline

This dataset is **additive**. `train_model.py`, `residual_test.py`, `resolution_test.py`
and `model_artifacts.npz` are untouched, and the 36-subdivision metrics remain
**86.8099 / 123.9227 / 199.6597**. The gridded work writes only to `data/imd_grid/` and
to its own `GRID_*` files.

# KSNDMC observed-station dataset

**Date:** 2026-09-08 · Built by `prepare_ksndmc.py` (`ksndmc-obs-prep-1.0.0`)
Provenance: `data/ksndmc/ksndmc_provenance.json`

---

## 1. Was the rainfall actually obtained?

**Yes.** The observational audit concluded that a written request to KSNDMC was the critical
path. Searching the official and open-data routes first — as Phase 1 requires — turned up a
**public-domain station-level file requiring no request**.

| | |
|---|---|
| Publisher | Karnataka State Natural Disaster Monitoring Centre (KSNDMC) |
| Distributor | Open City data portal (`data.opencity.in`), CKAN |
| Licence | **Other (Public Domain)** |
| Resource | "Karnataka Annual Rainfall in All Stations in 2023" |
| Retrieved | 2026-09-08 |
| Size | 215,003 bytes, 5,266 data rows |
| SHA-256 | `3d498834741a244413101414400b7a7780cd9ac64d916c46db1068c0944d969c` |
| Raw file | `data/ksndmc/raw/ka_all_stations_2023.csv` (preserved unmodified) |

Companion location file, from the same publisher:

| | |
|---|---|
| Resource | "Karnataka — Telemetric Rain Gauges Locations" (KML) |
| Licence | Other (Public Domain) |
| Size | 3,470,021 bytes, **5,929 placemarks** |
| SHA-256 | `0221e12654777f84f6035ceb35609809…` (full value in provenance JSON) |

**No rainfall value was fabricated, interpolated or substituted.** Stations that fail the
join or QC are dropped and counted, never imputed.

---

## 2. Schema

### Rainfall CSV
```
DISTRICT, TALUK, STATION, TOTAL_RAIN (mm)
BAGALKOTE,BADAMI,ADAGAL (GP),356
```
- 30 districts, 176 taluks, 5,266 stations.
- `(GP)` marks a gram-panchayat gauge; unsuffixed names are hobli/taluk sites.
- Units: **millimetres, annual total, calendar year 2023**.
- **No coordinates. No station ID. No date. No QC flag. No commissioning date.**

### Location KML
Each `<Placemark>` carries `OBJECTID`, **`KGISCode`** (a stable Karnataka GIS identifier),
`KGISTM_RainGauge_LocationID`, `DepartmentCode`, **`TM_RainGauge_LocationName`**,
`KGISVillageID`, and a point coordinate.
- **No district or taluk field** — which is what makes the join lossy.

### Fields requested by the brief, and whether they exist

| Field | Present |
|---|---|
| Daily rainfall | **No** — annual totals only |
| Station ID | In KML (`KGISCode`); **not** in the rainfall file |
| Station name | Yes, both |
| Latitude / longitude | KML only |
| Date | **No** — the year is implicit in the resource |
| Rainfall (mm) | Yes |
| QC flags | **No** |
| Commissioning date | **No** |
| Decommissioning date | **No** |

The last three absences are the reason [KSNDMC_QC.md](KSNDMC_QC.md) has to *infer*
partial-year reporting from the values themselves.

---

## 3. Period: what was searched for, and what exists

The brief asks for 2014–2025, or the longest verified period available. Searched:

| Source | Result |
|---|---|
| Open City / KSNDMC, 2020–2025 | **Only 2023 is station-level.** 2020–2022 and 2024–2025 are district / taluk / hobli aggregates |
| KSNDMC annual report PDFs 2020–2024 (5 files, 535 pages) | Downloaded and scanned; **no station-level tables** |
| `ksndmc.org` report pages | Reachable, but redirect to the site home; no data endpoint found |
| National Water Data Portal — "Rainfall (Manual — Daily), Karnataka Water Department" | **Rejected**, see below |

### Why the NWDP daily dataset was rejected

It looked ideal — daily, 1991–2020, with latitude/longitude and LGD codes, open licence.
Downloaded (7,161,054 bytes, SHA-256 `bee52ae4eb7f4d4f…`) and inspected:

- **85 distinct stations**, not thousands → **47 km mean spacing, coarser than the 0.25°
  grid it would have to refine.**
- 48,783 rows over 29 years — a median of **497 records per station**, roughly 25 days per
  year. Dates jump irregularly, so the file records rainfall *events*, not a complete daily
  series.
- Consequently **annual totals cannot be computed**: a missing date cannot be distinguished
  from a dry day, and summing would silently treat "not observed" as zero — which the
  project has explicitly refused to do since `prepare_imd_grid.py`.

Rejected on both counts. **The single year of dense observations was preferred over thirty
years of sparse, incomplete ones.**

**Final period: calendar year 2023, one year.** Every consequence is recorded in
[KARNATAKA_OBSERVED_TARGET_PLAN.md](KARNATAKA_OBSERVED_TARGET_PLAN.md) §6.

---

## 4. Join

No shared stable key exists: the rainfall file has names, the KML has names plus KGIS codes
but no district. The join is therefore on **normalised station name** (uppercase, `(GP)` /
`(Hobli)` suffix removed, non-alphanumerics stripped).

| Outcome | n | % |
|---|---|---|
| Unique name match → coordinates assigned | **4,028** | 76.5% |
| **Ambiguous** — name matches >1 gauge | 686 | 13.0% |
| **Unmatched** — no gauge of that name | 552 | 10.5% |

Ambiguous names were **dropped, not guessed**: candidates for the same name sit a **median
141.6 km apart** (90th percentile 332.5 km), and only 4 of 347 ambiguous names have all
candidates within 5 km. Without a district field in the KML they cannot be resolved, and
picking one would assign real rainfall to the wrong terrain.

---

## 5. Final dataset

`data/ksndmc/ksndmc_stations_2023.npz` — **3,504 stations** after QC.

| | |
|---|---|
| IMD 0.25° cells covered | **292** |
| Gauges per cell | median **11**, and 248 cells have ≥5 |
| Observed rainfall | **102 – 4,976 mm**, median 522 |
| Coarse baseline available | 3,504 / 3,504 (IMD 2023, all 365 days valid) |

### The structure that matters

| | |
|---|---|
| **Within-cell deviation std** | **328.2 mm** |
| Between-cell std of cell means | 769.8 mm |
| Share of variance **within** cells | **15.4%** |
| Median absolute within-cell deviation | 120.9 mm |

**This is measured within-cell rainfall variation.** It is exactly the quantity the IMD
gridded product cannot contain — built from ≤4 gauges up to 167 km away, it has no way to
represent a 328 mm spread among gauges 5 km apart inside one cell.

### Covariates

Computed by `T.build_fields` — **the identical formulas from the failed experiment** — on
the 30 arc-second DEM, then sampled at each station:

`elev_mean`, `elev_std`, `elev_relief`, `slope_mag`, `laplacian`,
`aspect_cos`, `aspect_sin`, `upslope`, `w_orog`, `curv_flow`,
`upwind_rise_50`, `upwind_rise_100`, `land_fetch`.

`elev_std` and `elev_relief` are computed in a ±2.8 km window around each station rather
than per 0.25° cell, so they describe the terrain a gauge actually sits in.

### DEM acquisition checks (all passed)

| Check | Result |
|---|---|
| Latitude axis ascending (the ETOPO trap from `prepare_dem.py`) | Pass |
| Window start latitude ≈ 10.0 °N | 10.004 |
| Window start longitude ≈ 68.0 °E | 68.004 |
| Elevation range plausible | −4,696 … **2,526 m** |
| Max elevation > 1,000 m (Ghats present) | Pass |
| Monsoon flow westerly over the window | **100.0%** of cells |

Source: NOAA NCEI **ETOPO 2022, 30 arc-second** surface elevation, THREDDS OPeNDAP subset,
1200 × 1380 = 1,656,000 points. SHA-256 in the provenance JSON.

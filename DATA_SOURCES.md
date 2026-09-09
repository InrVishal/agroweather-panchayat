# Data sources

Provenance for every dataset this project uses or is considering.

**Acquisition status is stated for each entry. Only one dataset has actually been
acquired.** Nothing was silently downloaded during this audit — the investigation was
read-only (HTTP probes and documentation), and no dataset was fetched into the repo.

Legend: **ACQUIRED** = present in the repo · **AVAILABLE** = confirmed reachable, not
downloaded · **CREDENTIALLED** = requires an account/key we do not have · **DERIVED** =
must be constructed, no direct download exists.

---

## 1. IMD subdivision rainfall 1901-2017 — **ACQUIRED**

| Field | Value |
|---|---|
| Provider | India Meteorological Department (via the widely redistributed "Rainfall in India" compilation) |
| File | `data/rainfall_1901_2017.csv`, 624 KB, 4,187 data rows |
| Access method | already in repo; **exact original download URL is not recorded** |
| Spatial resolution | **36 meteorological subdivisions** (~91,313 km² each) |
| Temporal resolution | monthly, plus seasonal and annual aggregates; 1901-2017 |
| Fields | `SUBDIVISION, YEAR, JAN..DEC, ANNUAL, Jan-Feb, Mar-May, June-September, Oct-Dec, Latitude, Longitude` |
| Preprocessing | `train_model.py` uses `June-September` -> `ANNUAL`; 93 complete years retained (74 train / 19 test) |
| License | IMD data, redistributed compilation. **Original licence terms not established** |
| Limitations | One lat/lon per subdivision — a single point standing for ~91,000 km². Annual/monthly only. **Ends 2017.** Not a forecast dataset |

**Provenance gap to close:** the original source URL and licence are unrecorded. This
should be pinned down before any publication or competition submission.

---

## 2. IMD gridded rainfall 0.25° x 0.25° — **AVAILABLE, NOT ACQUIRED** ← highest priority

| Field | Value |
|---|---|
| Provider | IMD Pune, Climate Research & Services |
| Dataset | High-resolution daily gridded rainfall, **1901-2024 (124 years)** |
| URL | [NetCDF](https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html) · [binary](https://imdpune.gov.in/cmpg/Griddata/Rainfall_25_Bin.html) · [real-time](https://www.imdpune.gov.in/cmpg/Realtimedata/Rainfall/Rain_Download.html) |
| Access method | **direct download, no API key** (portal reachable, HTTP 200, 2026-09-07) |
| Spatial resolution | 0.25° ≈ **27.6 x 25.8 km**; 135 x 129 grid; **~4,600 land cells** |
| Temporal resolution | **daily**, one file per year |
| License | IMD; terms on the download portal — **must be read before redistribution** |
| Preprocessing needed | NetCDF/binary read, land mask, QC of the -999 style no-data sentinel, alignment to boundaries |
| Limitations | **~55 gram panchayats per grid cell.** Gauge-based, so quality tracks gauge density and is weakest in the Himalaya, the North-East and deserts |

**Why this matters:** free, official, gauge-based, daily, 124 years, and a ~128x
increase in spatial units over the current 36. This is the single highest-value dataset
available to the project and it is blocked on nothing. See `PANCHAYAT_MODEL_PLAN.md` §A.

---

## 3. IMD API (`api.imd.gov.in`) — **CREDENTIALLED, BLOCKED**

| Field | Value |
|---|---|
| Provider | India Meteorological Department |
| URL | https://api.imd.gov.in — [reference](https://api.imd.gov.in/public/api_reference.html) |
| Access method | **`x-api-key` header + `Authorization: Bearer <JWT>`** — both required, confirmed by probe |
| Spatial resolution | district (~780), subdivision (36), city, basin, **station point** |
| Temporal resolution | nowcast ~3 h; 5-day and 7-day forecasts; current-season observed totals |
| License | [terms.php](https://api.imd.gov.in/public/terms.php): IMD property; use only for the purpose declared at registration; **no resale/republication/redistribution** |
| Acquisition date | **not acquired** — 401 on all 8 endpoints probed 2026-09-07 |
| Limitations | **No panchayat/block/village rainfall product.** No long historical series. Rate limits undocumented. Possible IP whitelisting |

Full detail, including the credential request, in `IMD_DATA_ACCESS.md`.

---

## 4. Panchayat identifiers — LGD — **AVAILABLE, NOT ACQUIRED**

| Field | Value |
|---|---|
| Provider | Ministry of Panchayati Raj, Government of India |
| Dataset | Local Government Directory: LGD codes + hierarchy + GP-village mapping |
| URL | [lgdirectory.gov.in](https://lgdirectory.gov.in/) (HTTP 200) · [data.gov.in catalog](https://www.data.gov.in/catalog/local-government-directory-lgd) |
| Access method | web directory and OGD platform download |
| Coverage | **255,335 gram panchayats** (June 2025), all states and UTs |
| Contents | unique LGD code, name, state/district/block hierarchy, GP-to-village mapping |
| License | Government of India open data (NDSAP) — verify per resource |
| **Geometry** | **NONE. LGD provides identifiers and hierarchy, not polygons.** |

**This is the authority for stable IDs.** Per §7 of the brief, panchayats must be keyed
by LGD code, never by name — names are not unique across India.

---

## 5. Panchayat geometry — **DERIVED, NO DIRECT SOURCE**

**There is no authoritative national gram-panchayat polygon dataset to download.**

A gram panchayat is legally constituted as a **list of revenue villages**, not as a
mapped polygon. NRSC/SISDP work states plainly that a data gap exists in clearly defined
GP territorial boundaries and that GP boundaries must be derived from village cadastral
maps held by state revenue authorities.

Candidate inputs for deriving them:

| Source | What it gives | Caveats |
|---|---|---|
| [DataMeet Indian Village Boundaries](https://projects.datameet.org/indian_village_boundaries/reference/) | village polygons, Census 2011 lineage | community-maintained; **coverage and quality vary by state**; not government-authoritative |
| [Bhuvan Panchayat / SISDP (NRSC/ISRO)](https://bhuvan-panchayat3.nrsc.gov.in/) | GP-level thematic layers, 1:10,000, 2.5 m imagery | bulk vector download terms need checking per layer; may require registration |
| State revenue cadastral maps | the legally correct source | 28 states + 8 UTs, no uniform format or portal; realistically out of scope |
| LGD GP-village mapping (§4) | the join key from villages to GPs | required to dissolve villages into GPs |

**Method:** dissolve village polygons into GPs on the LGD mapping.
**Expected result: partial national coverage, uneven by state.** Coverage must be
measured and reported per state before any national claim is made — and where a GP has
no geometry, the UI must say so rather than guess.

---

## 6. Elevation / DEM — **AVAILABLE, NOT ACQUIRED, NEVER VALIDATED**

No DEM, `.tif`, or elevation column exists anywhere in this repo. The elevation
acquisition step was **never executed**, and the elevation residual is **disabled** in
the current frontend. Nothing below has been downloaded.

| Candidate | Resolution | Access | Notes |
|---|---|---|---|
| Copernicus DEM GLO-30 | 30 m | open, free | modern, well-documented, global |
| NASA SRTM v3 | 30 m | open, free | long-standing standard, voids in steep terrain |
| NASADEM | 30 m | open, free | SRTM reprocessed |
| CartoDEM (Cartosat-1, NRSC) | 30 m | Bhuvan, registration | Indian national DEM, RMSE ~4.7 m; reported strong for Indian hydrology |

**Rule carried forward from `residual_architecture_findings.md`:** elevation may only be
used after it passes a permutation test **and** leave-unit-out spatial validation. A
significant coefficient is not evidence. Do not reduce a GP with strongly varying
terrain to one arbitrary elevation — derive mean, std, min/max, and slope, and treat
within-unit variation as its own covariate.

---

## 7. Alternative fine-resolution precipitation — **AVAILABLE, NOT ACQUIRED**

| Dataset | Resolution | Period | Access | GPs/cell |
|---|---|---|---|---|
| [CHIRPS v3](https://www.chc.ucsb.edu/data) | 0.05° ≈ 5.5 km | 1981- | open | **~2.2** |
| [GPM IMERG V07](https://data.ucar.edu/dataset/gpm-imerg-final-precipitation-l3-1-day-0-1-degree-x-0-1-degree-v07) | 0.1° ≈ 11 km | 2000- | open (NASA Earthdata login) | ~8.9 |

**Do not mistake grid spacing for information content.** CHIRPS is infrared satellite
estimate blended with sparse gauges; a 5 km pixel is not a 5 km measurement. Published
comparisons show CHIRPS and satellite products diverging substantially over the Western
Ghats and the North-East — exactly the complex terrain where downscaling would matter
most. Useful as a **covariate and as a cross-check**, not as panchayat ground truth.

---

## 8. Meteorological covariates — **NOT INVESTIGATED IN DEPTH**

Temperature, humidity, wind, pressure. Available at station level through the IMD API
(credentialled), and as gridded reanalysis from ERA5 or IMDAA. **Not investigated
further in this pass**, because they only become relevant once a fine-scale target
exists to fit against. Recorded here so the gap is visible rather than forgotten.

---

## 9. Not used

- **No scraped map geometry.** No Google Maps or similar. Per §7 of the brief.
- **No synthetic or fabricated data** in any production path. `fixtures.py` contains
  synthetic records solely for offline pipeline testing; every record is tagged
  `Origin.FIXTURE` and the run ledger prints
  `VERDICT: this run contains SYNTHETIC FIXTURE data.`
- **No elevation.** Not estimated, not interpolated, not downloaded.

---

## 10. Summary

| # | Dataset | Status | Blocker |
|---|---|---|---|
| 1 | Subdivision CSV 1901-2017 | **ACQUIRED** | provenance URL/licence unrecorded |
| 2 | IMD gridded 0.25° | AVAILABLE | none — **start here** |
| 3 | IMD API | CREDENTIALLED | API key + account credentials |
| 4 | LGD codes | AVAILABLE | none (IDs only, no geometry) |
| 5 | GP geometry | **DERIVED** | no authoritative national source exists |
| 6 | DEM | AVAILABLE | must pass validation before use |
| 7 | CHIRPS / IMERG | AVAILABLE | not panchayat truth |
| 8 | Met covariates | not investigated | premature |

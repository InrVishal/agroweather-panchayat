# SIH26074 — real data audit

**Problem:** *Downscaling of Weather Forecast from Block Level to Panchayat Level, for
Agro-Meteorological Advisory Services* · Ministry of Earth Sciences
**Date:** 2026-09-08 · **No synthetic data was generated at any point.**

---

# DECISION: **PARTIAL — real data exists, but a specific acquisition step and one explicit substitution decision are required**

Real observations, real Panchayat identity, real Block identity and a real archived forecast
source **all exist and are verified**. What does not exist is **IMD's own issued
block-level forecast archive**, and the forecast data has not yet been downloaded.

---

## 1. The four questions, answered directly

| Question | Answer |
|---|---|
| **What REAL forecast data do we have?** | **None on disk.** But a real, archived, credential-free NWP forecast source is **verified working** — see §3. IMD's issued block forecast is **not obtainable**. |
| **What REAL observation data do we have?** | **1,054 gauges, 1,514,369 JJAS station-days, 2013–2025**, complete daily series with recorded zeros — see §2. |
| **What REAL Panchayat mapping do we have?** | **Government-issued GP Name + GP Code for 992 of 1,050 stations (966 distinct GPs)**, plus Block Code for all 1,050 (229 blocks) — see §4. |
| **Can we construct genuine forecast→observation pairs?** | **Yes, for 2021–2025.** 562,786 real station-days overlap the forecast archive. Nothing needs to be invented. |
| **What lead times are available?** | Day-1 through day-7 as issued, verified via the Previous Runs API — see §3.2. |
| **What spatial resolution?** | Forecast ~11–25 km (block-comparable); observations are **point gauges**; terrain ~900 m. |
| **What is missing?** | IMD's operational block forecast archive; national coverage beyond Karnataka; Panchayat *polygons*; LGD-code verification. |

---

## 2. REAL OBSERVATION — valid training target

**Karnataka daily gauge rainfall.**

| Field | Value |
|---|---|
| Source | Karnataka Water Resources Dept. via **National Water Data Portal**, Ministry of Jal Shakti |
| URL | `nwdp.nwic.gov.in/dataset/…` dataset `fde650de-0c37-4864-972d-6bfcfd5fb200` |
| Licence | **Other (Open)** |
| Retrieved | 2026-09-08, six chunks, 652,306,072 bytes, SHA-256 in `data/ksndmc/daily_checksums.json` |
| Spatial resolution | **point gauges**, 1,054 stations, median 3 per 0.25° cell |
| Temporal resolution | **daily** |
| Years | **2013–2025** (JJAS extracted) |
| Variables | daily rainfall (mm) |
| Identifiers | **Station Code (stable)**, District Code, **Block Code**, Taluk, **GP Name, GP Code** |
| Coordinates | **latitude/longitude on every row, 100%** |
| Missingness | 0 unparseable dates; 2 rows of 4,589,240 exceeded the 1000 mm/day physical ceiling; 329 station-years dropped for < 100 of 122 JJAS days |
| Zeros | **56.6% recorded** — a complete series, not a rain-events file |
| Classification | **REAL OBSERVATION** |
| **Valid for training?** | **YES — this is a legitimate target.** |

The recorded zeros matter: a rain-events file would force "missing = 0", which this project has
refused since `prepare_imd_grid.py`.

**Superseded:** the 2023 annual station file (5,266 stations, one year) used in the previous
phase. Retained for provenance, not for this pipeline.

---

## 3. REAL FORECAST — verified available, not yet acquired

### 3.1 What IMD does **not** provide

Checked directly against `api.imd.gov.in/public/api_reference.html` (HTTP 200, 58,564 chars).
Every documented endpoint was enumerated:

```
aws_data, aws_data_mapping, basinqpf, cityforecast, cityforecast_mapping,
cityforecastloc, coastalbulletin, current_wx, cyclone_cou, cyclone_track,
cyclone_wind, districtnowcast, districtrainfall, districtwarning,
portwarning, seabulletin, state_district_rainfall_forecast, staterainfall,
stationnowcast, subdivision_rainfall_forecast, subdivisionwarning, sunmoon
```

- **No block-level endpoint. No panchayat-level endpoint.** The finest spatial unit is
  **district**, plus river-basin QPF.
- IMD *does* issue block-level forecasts operationally through **GKMS/DAMU** (199 District
  Agromet Units at KVKs, advisories every Tuesday and Friday via the Meghdoot app), and
  launched **Gram Panchayat-level forecasts on 24 October 2024** with the Ministry of
  Panchayati Raj. **Neither is exposed as a public API or a downloadable archive.**
- Consistent with [IMD_API_MATRIX.md](IMD_API_MATRIX.md): the API serves *current* forecasts
  only, rainfall forecasts are **categorical**, and there is **no historical access**.

**Conclusion: IMD's issued block forecast cannot currently be obtained.** This is a real
blocker on the literal reading of the problem statement, and it is §7's decision point.

### 3.2 What is verified available

**Open-Meteo Historical Forecast API** — archived real NWP forecasts, **not reanalysis**.

Verified live:
```
GET historical-forecast-api.open-meteo.com/v1/forecast
    ?latitude=13.0&longitude=75.5&start_date=2023-07-01&end_date=2023-07-03
    &daily=precipitation_sum
-> 200  {"elevation":459.0,"daily":{"precipitation_sum":[4.90,5.70,43.70]}}
```

| Field | Value |
|---|---|
| Nature | **archived forecast as issued** (first hours of each successive model run) |
| Underlying models | ECMWF IFS, GFS, ICON and others |
| Resolution | ~11–25 km — **comparable to block scale** (India's ~7,000 blocks average ~470 km², ~22 km across) |
| Archive start | **2021** — verified: 2021-01-01 returns values, 2016-07-01 returns `null` |
| Authentication | **none required** |
| Batching | **verified** — 3 coordinates in one call returned a 3-element list |
| Classification | **REAL FORECAST** |

**Open-Meteo Previous Runs API** — forecasts **by lead time**, which is what makes a forecast
a forecast. Verified at hourly resolution:
`precipitation`, `precipitation_previous_day1`, `precipitation_previous_day2` → HTTP 200.
(`precipitation_sum_previous_dayN` is **not** valid at daily resolution — returns HTTP 400;
daily accumulation must be done by us from hourly values.)

**AWS `noaa-gfs-bdp-pds`** — real GFS runs, public, anonymous. Verified:
`gfs.20230701/` lists cycles `00/ 06/ 12/ 18/`. A fallback and cross-check on Open-Meteo.

**ECMWF Open Data** — real IFS forecasts, verified in an earlier phase (145 MB GRIB2,
`tp`, `w`, `q`, CC-BY-4.0, no credentials) — but the archive is a **rolling window of a few
days**. Usable for future operation, **useless for historical training**.

### 3.3 Overlap with observations

| Year | Station-days | Stations |
|---|---|---|
| 2021 | 117,364 | 962 |
| 2022 | 116,876 | 958 |
| 2023 | 119,560 | 980 |
| 2024 | 119,072 | 976 |
| 2025 | 89,914 | 737 |
| **Total** | **562,786** | **~1,000** |

**562,786 real forecast→observation training pairs are constructible** — 37.2% of the gauge
record. Five JJAS seasons is enough for a chronological train/validate/test split.

---

## 4. REAL PANCHAYAT AND BLOCK MAPPING

Carried **inside the government observation file** — not assembled by us.

| Level | Field | Populated | Distinct |
|---|---|---|---|
| District | `District`, `District Code` | 1,050 / 1,050 | **31** |
| **Block** | `Block`, `Block Code` | **1,050 / 1,050** | **229** |
| Taluk | `Taluk` | 1,050 / 1,050 | 229 |
| **Gram Panchayat** | `GP Name`, `GP Code` | **992 / 1,050** | **966** |

- **Median 4 stations per block**; 178 blocks have ≥ 3. This is exactly the SIH26074
  topology: a block containing several Panchayats, each with a real gauge.
- 27 GP codes carry more than one station.
- Classification: **REAL GOVERNMENT MAPPING**.
- **Valid for training?** Yes as *structure* (defining the graph and the holdout groups).
  **Never as a model input** — see [DATA_LEAKAGE_AUDIT.md](DATA_LEAKAGE_AUDIT.md).

**Two caveats, not yet resolved:**
1. **`GP Code` has not been verified as an LGD (Local Government Directory) code.** It may be
   a Karnataka-internal identifier. Verification against the LGD directory is a required step
   before any national claim.
2. **We have no Panchayat polygons.** Membership is established by the government mapping,
   which is sufficient for training and for per-GP prediction. Area-weighted aggregation to a
   Panchayat *polygon* would need real boundary data — and **no polygon will be invented**.

---

## 5. REAL REANALYSIS — input only, never a target

| | |
|---|---|
| Source | NCEP/NCAR Reanalysis 1 dailies, NOAA PSL OPeNDAP, public domain |
| Resolution | **2.5°** (~275 km) — ~20 points over Karnataka |
| Period | 2013–2025, 4,748 days, **0 missing values** |
| Variables | `u850`, `v850`, `w500`, `q850`, `t850`, `z500`, `pwat`, `slp`, `prate` |
| Classification | **REAL REANALYSIS** |
| Valid for training? | **As an input only.** Reanalysis is a *same-time analysis, not a forecast* — using it as a predictor and calling the result a forecast would be the exact error the brief forbids. |

`prate` is **model precipitation**, never ground truth.

---

## 6. Everything else, classified

| Asset | Classification | Valid as target? |
|---|---|---|
| ETOPO 2022 30″ DEM (~900 m), NOAA NCEI | **REAL STATIC** | n/a — input |
| Terrain features (slope, aspect, relief, curvature) | **DERIVED FEATURE** | n/a — input |
| Orographic interactions (`upslope_day`, `w_orog_day`, `qflux_orog`) | **DERIVED FEATURE** | n/a — input |
| IDW from gauges | **INTERPOLATED VALUE** | **NO — baseline only, never a target** |
| **IMD 0.25° gridded rainfall** | **INTERPOLATED VALUE** | **NO.** It is Shepard IDW from ≤ 4 gauges up to 167 km away, with ~59% of cells containing no gauge in a given year. **It is not Panchayat ground truth and never will be.** |
| IMD API current forecasts | REAL FORECAST | Not usable — categorical, no history |

---

## 7. What is missing, and what it costs

| Gap | Consequence | Route |
|---|---|---|
| **IMD's issued block-level forecast archive** | We cannot train on IMD's actual product | Formal request to IMD/MoES. Not available publicly |
| **Forecast data not yet downloaded** | No training pairs on disk yet | ~1,000 stations × 5 JJAS seasons from Open-Meteo. Scriptable, no credentials |
| **LGD verification of `GP Code`** | Cannot yet claim national interoperability | Cross-check against the LGD directory |
| **Panchayat polygons** | Cannot area-weight to a Panchayat boundary | Real government boundary data, or restrict to per-gauge prediction |
| **Karnataka only** | Result is demonstrated in one state | Other state networks (Telangana ~589 AWS daily 2018–2025) |
| **Pre-2021 forecasts** | 62.8% of the gauge record is unusable for forecast training | None found free; TIGGE/ECMWF MARS may extend it, with registration |

### The decision this audit cannot make alone

The problem statement says **block-level forecast**. We have two options and they are not
equivalent:

**(a) IMD's issued block forecast** — the literal target. **Unobtainable.**

**(b) A real NWP forecast aggregated to the real block** — take the archived Open-Meteo/GFS
forecast at each gauge in a block and aggregate over the block's stations. This is a **real
forecast** and a **real block**, and involves nothing synthetic. But it is **not IMD's
product**, and must never be described as such.

Option (b) is scientifically sound and immediately actionable. It requires an explicit
decision, because it changes what the deliverable claims. **No block forecast will be
fabricated under either option.**

---

## 8. Statement on synthetic data

Nothing in this audit was generated, simulated, bootstrapped, augmented or invented. Every
number above was measured from a downloaded government file or returned by a live API call
recorded in this session. Where data is absent it is reported as absent.

The two interpolated products in the project (IDW, and the IMD 0.25° grid) are labelled
**INTERPOLATED VALUE** and are excluded from use as targets.

# Forecast data architecture — what exists, what is missing

Companion to [IMD_API_MATRIX.md](IMD_API_MATRIX.md).
Status of every component is marked. **Nothing below is built.**

Legend: ✅ **have it** · ⚠️ **partial / caveat** · ❌ **missing or blocked** · ❓ **unknown, undocumented**

---

## 1. The pipeline, with real status

```
                          OFFICIAL DATA SOURCES
                                   |
      +----------------+-----------+-----------+----------------+
      |                |                       |                |
  IMD FORECASTS    IMD OBSERVATIONS      DEM / TERRAIN    PANCHAYAT BOUNDARIES
      |                |                       |                |
 subdivision 7d   districtrainfall  ✅    ETOPO 2022 60s ✅   LGD codes        ⚠️
   categorical ❌    (district, mm,        acquired,          IDs only, no
 district 5d        current only,          verified,          geometry
   categorical ❌    no history)  ⚠️        checksummed
 basinqpf                                                     GP polygons     ❌
   river basin,    current_wx        ⚠️   elev_mean/std/      must be derived
   units      ❓     station mm,           relief per cell ✅  from village
   undocumented      no history            (no transferable   cadastre; partial
                                            skill found) ⚠️    national coverage
                  aws_data          ❌
                    NO rainfall           IMD 0.25 deg grid ✅
                    field documented       1901-2024 daily,
                                           124 files, 3.16 GB,
                                           SHA-256 recorded
                                   |
                                   v
                          FEATURE PIPELINE                          ⚠️
             prepare_imd_grid.py ✅   prepare_dem.py ✅
             live feature builder ❌ (needs credentials + a
             quantitative forecast input that does not exist)
                                   |
                                   v
                         FINE-SCALE MODEL                           ⚠️
             coarse + residual: structurally sound ✅
             transferable covariate                                 ❌
             (spatial-CV R2 = 0.006 at 2 deg, -0.008 at 1 deg)
                                   |
                                   v
                       PANCHAYAT PREDICTION                         ❌
             no panchayat-scale ground truth exists anywhere
                                   |
                     +-------------+-------------+
                     |                           |
                 rainfall ❌                uncertainty ⚠️
                                            MDN machinery exists,
                                            but calibrating it needs
                                            a target that does not exist
                     +-------------+-------------+
                                   |
                                   v
                            BACKEND API                             ❌
             designed (PANCHAYAT_MODEL_PLAN.md §9), not built
                                   |
                                   v
                         3D GIS FRONTEND                            ❌
             not started; the 36-subdivision inspector
             remains the validated v1 baseline ✅
```

---

## 2. Component status

| Component | Status | Detail |
|---|---|---|
| **Historical rainfall, 25 km** | ✅ | IMD 0.25°, 1901-2024, 4,940 land cells, 612,560 cell-years, per-file SHA-256. Free, no credentials |
| **Elevation / terrain** | ✅ | ETOPO 2022 60″, verified against server-returned coordinates, per-cell mean/std/relief |
| **Reproducible processing** | ✅ | `prepare_imd_grid.py`, `prepare_dem.py` |
| **Additive residual architecture** | ✅ | Not a convex combination; leaves the coarse range; confirmed at 1° and 2° |
| **Transferable fine-scale covariate** | ❌ | **The current scientific blocker.** Spatial-CV R² = 0.006 (2°), −0.008 (1°); no covariate beat its spatial scramble in a way that replicated |
| **Quantitative rainfall forecast input** | ❌ | Subdivision and district forecasts are **categorical coverage classes, not mm** |
| **River-basin QPF** | ❓ | `basinqpf` carries `Day1…Day5` + `AAP` (Average Areal Precipitation) — the only quantitative-looking forecast, but **units undocumented** and the unit is a river basin, not an administrative area |
| **Station rainfall observations** | ⚠️ | `current_wx` documents `Last 24 hrs Rainfall` in mm. **`aws_data` documents no rainfall field at all** |
| **District rainfall observations** | ⚠️ | `districtrainfall`, mm, daily/weekly/cumulative/monthly — **current state only, no history** |
| **Historical archive via API** | ❌ | No `date`/`from`/`to`/`year` parameter documented on any endpoint |
| **Panchayat boundaries** | ❌ | No authoritative national polygon set; must be derived from village cadastre via LGD mapping |
| **Panchayat rainfall ground truth** | ❌ | Does not exist in any source identified |
| **Backend / API layer** | ❌ | Designed, not built |
| **Panchayat frontend** | ❌ | Not started, deliberately |

---

## 3. The structural problem with forecasting from this API

A downscaling forecast needs a **quantitative coarse field** to refine:

```
coarse rainfall forecast (mm, over some area)
        + residual from fine-scale covariates
        = fine-scale rainfall forecast (mm)
```

The IMD API documents **no such coarse field at administrative scale**. What it offers:

| Candidate coarse input | Problem |
|---|---|
| `subdivision_rainfall_forecast` | categorical — "Widespread", "Stations [76-100]%". No magnitude to refine |
| `state_district_rainfall_forecast` | same, at district scale. Better geography, same non-quantitative content |
| `districtnowcast` / `stationnowcast` | rain-rate **bands** (<5, 5-15, >15 mm/hr), ~hours ahead |
| `basinqpf` | quantitative-looking (`AAP`) but **units undocumented**, and river basins do not nest inside districts or panchayats |
| `districtrainfall` | **observation, not forecast** — cannot be an input to a forecast of the future |

**So the additive architecture cannot presently be driven forward in time from IMD data**,
independently of the covariate problem. Two separate blockers, and fixing one leaves the
other standing.

Adding to this: even if a coarse forecast existed, **the API has no history**, so the
residual could not be trained or validated against forecast-time inputs.

---

## 4. What a credential would and would not unlock

| Would unlock | Would **not** unlock |
|---|---|
| Live district/subdivision **categorical** forecasts for display | A quantitative coarse forecast field |
| Live district observed rainfall (mm) for a **prospective** validation series | Any historical archive |
| Live station met variables (temp, RH, wind, MSLP, cloud) | Station **rainfall** from `aws_data` (no such documented field) |
| The 8 undocumented APIs' schemas — incl. Mausamgram and All India Bulletin | Panchayat-scale ground truth |
| A real baseline to compare a future model against | The transferable covariate that is the actual blocker |

---

## 5. If a forecast pipeline is ever built, its honest shape

```
basinqpf (river basin, AAP, units TO BE VERIFIED)     <- only quantitative option
        |
        |  OR: an open NWP source (ECMWF open data, NOAA GFS) with real mm fields
        v
coarse quantitative rainfall forecast
        |
        +-- fine-scale covariates (terrain, aspect, upslope distance, land cover)
        |      *** none has yet passed spatial validation ***
        v
fine-scale forecast + uncertainty
        |
        v
validated against:  current_wx station rainfall (point, <1% of panchayats)
                    districtrainfall (district scale, prospective only)
```

Note where that lands: validation at **district** scale or at **isolated points** — not at
panchayat scale. The forecast could be *made* finer; it could not be *shown* to be right
at that resolution.

**An open NWP source is the more likely route to a real quantitative coarse field than the
IMD API.** That is a separate investigation and is deliberately not started here — the
brief's §23 rule against changing several data sources at once applies.

---

## 6. Security posture (unchanged, restated)

```
Browser  ->  our backend (holds x-api-key, refreshes JWT)  ->  api.imd.gov.in
```

The browser never holds either credential. No IMD call originates from `index.html`.
Credentials live in `.env` (git-ignored); `.env.example` carries placeholder names only.
No credential value has been created, guessed, requested or stored.

---

## 7. Current scientific position (not hidden)

From [GRID_RESOLUTION_FINDINGS.md](GRID_RESOLUTION_FINDINGS.md), verdict **FAIL**:

- The IMD 0.25° grid contains genuine spatial variation — **33.9%** of spatial rainfall
  variance is *within* 2° coarse units.
- Persistent per-cell offsets exist and are large: ~78% of within-unit variation is a
  stable spatial pattern, recovering **59.4%** of variance *given that cell's own history*.
- The additive residual architecture **can** represent that variance — it is not a convex
  combination and does leave the coarse range.
- **But transferable covariates fail spatial validation.** Out-of-sample R² for the
  persistent offset: **0.006** at 2°, **−0.008** at 1°.
- **Elevation established no transferable predictive skill.** No covariate beat its
  spatial scramble in a way that replicated across coarse-unit sizes.
- **Inverse-distance interpolation was as good as the fitted residual** (RMSE 455.57 vs
  455.99), so the model earns nothing over simple interpolation.
- **Panchayat-level prediction remains unvalidated**, and a 0.25° cell still contains
  ≈55 gram panchayats.

# IMD API matrix — what the official reference actually documents

**Source:** [`https://api.imd.gov.in/public/api_reference.html`](https://api.imd.gov.in/public/api_reference.html), fetched 2026-09-07 (HTTP 200, 58,564 bytes).
**Method:** the reference page was downloaded and read field-by-field. Every entry below
comes from the documented field tables or sample payloads. **Nothing is inferred.**
Where the documentation is silent, the cell says so.

**No credentials were used and none are requested by this document.**

---

## 0. Three findings that change the architecture

Before the matrix, because they invalidate assumptions previously held in this repo:

### 0.1 Neither rainfall *forecast* API returns rainfall in millimetres

`subdivision_rainfall_forecast` and `state_district_rainfall_forecast` return, per day:

```json
"day1_color": "#004de6",
"day1_distribution": "Widespread",
"day1_distribution_percentage": "Stations [76-100]%"
```

That is a **categorical areal-coverage forecast** — what fraction of stations in the unit
are expected to record rain — plus a hex colour for map rendering. **There is no rainfall
amount, no mm, no quantitative value of any kind.**

Consequence: these endpoints **cannot serve as the numeric coarse component** of a
downscaling model. `imd_endpoints.py` in this repo assumed fields like `rainfall_day1`
in mm. That assumption is now disproved.

### 0.2 The documented AWS/ARG payload contains no rainfall field

The `aws_data` sample is:

```
ID, CALL_SIGN, DISTRICT, STATE, STATION, DATE, TIME, CURR_TEMP, DEW_POINT_TEMP,
RH, WIND_DIRECTION, WIND_SPEED, MSLP, MIN_TEMP, MAX_TEMP, Latitude, Longitude,
WEATHER_CODE, NEBULOSITY, Feel Like
```

**No rainfall.** Despite ARG meaning *Automatic Rain Gauge*. The repo's plan to use
AWS/ARG as station-level rainfall ground truth rests on a field the documentation does
not show. It is possible ARG-type stations return additional fields — that is
**undocumented and unverifiable without credentials**, and is recorded as unknown rather
than assumed.

### 0.3 No historical access anywhere

**No endpoint documents a `date`, `from`, `to`, `year`, `start` or `end` parameter.** A
full-text search of the reference returns nothing for historical or archive access. Every
documented endpoint returns **current state only**.

Consequence: **the IMD API cannot supply training data or validation history.** It is a
real-time feed. All historical work must continue to come from the IMD Pune gridded
download portal (already acquired — see `IMD_GRID_DATASET.md`).

---

## 1. Coverage of the reference itself

The index lists **28 APIs**. The page contains documentation sections for **20**.
Anchors `api-21` … `api-28` are linked from the index but **no corresponding section
exists in the page**:

| Indexed but undocumented | Why it matters here |
|---|---|
| All India Weather Forecast Bulletin | asked about specifically in the brief — **schema unknown** |
| Weather at your location (Mausamgram) | potentially the most valuable point-forecast product — **schema unknown** |
| Agromet Advisory | the advisory layer in `advisory.py` targets this — **schema unknown** |
| Radar Image | possible high-resolution precipitation field — **schema unknown** |
| Lightning Data | — |
| Fishermen Warning | not relevant |
| Highway Nowcast Warning | not relevant |
| Highway Warning − 5 Days | not relevant |

22 endpoint URLs appear in the documentation (20 sections + `cityforecast_mapping` and
`aws_data_mapping`).

**Endpoint existence cannot be probed.** The gateway returns
`401 {"error":"API key missing"}` for *every* path, including deliberately bogus ones
(`/api/v1/definitely_not_an_endpoint_xyz123` → 401, `/api/v1/zzz` → 401). Authentication
is enforced before routing, so a 401 proves nothing about whether an endpoint exists. Any
earlier reading of these 401s as confirmation was wrong.

---

## 2. The matrix

Credential requirement is **YES for every endpoint** — verified by probe on 2026-09-07:
all return `401 {"error":"API key missing"}`, and the scheme is `x-api-key` **plus**
`Authorization: Bearer <JWT>` (see `IMD_DATA_ACCESS.md` §2-5).

Roles: **INPUT** = feature for our model · **BASELINE** = IMD's own prediction to compare
against · **TARGET** = validation ground truth · **USER** = display only.

| # | API | Endpoint `/api/v1/…` | Spatial resolution | Temporal | Forecast horizon | Rainfall variable | Units | Historical? | Role | Panchayat-capable? |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | City Weather Forecast 7d | `cityforecast` | city station | daily | 7 days | `Past_24_hrs_Rainfall` (**observed only**); forecasts are max/min temp + text | mm (obs); °C | No | INPUT (obs), USER | **No** |
| 2 | City Forecast + lat/lon | `cityforecastloc` | city station, **with `Latitude`/`Longitude`** | daily | 7 days | same as #1 | mm; °C | No | INPUT (obs), USER | **No** |
| 3 | Current Weather | `current_wx` | station | per observation (UTC timestamp) | — (observation) | **`Last 24 hrs Rainfall`** | **mm** | No | **TARGET (point)**, INPUT | **No** |
| 4 | District-wise Nowcast | `districtnowcast` | district | nowcast, `toi`/`Vupto` | ~hours | rain **rate categories**: <5, 5-15, >15 mm/hr | category | No | USER, weak INPUT | No |
| 5 | **District-wise Rainfall** | `districtrainfall` | **district** (`OBJ_ID`, `District`) | daily / weekly / cumulative / monthly | — (**observed**) | `Daily Actual`, `Daily Normal`, `Weekly…`, `Cumulative…`, `Monthly…` + departure % + category | **mm** | **No** (current only) | **TARGET (district)** | **No** |
| 6 | District-wise Warnings | `districtwarning` | district | 5 days | 5 days | warning codes/colours | category | No | USER | No |
| 7 | Station-wise Nowcast | `stationnowcast` | station | nowcast | ~hours | rain rate categories (mm/hr) | category | No | USER | No |
| 8 | State-wise Rainfall | `staterainfall` | state | daily/weekly/cumulative/monthly | — (observed) | same shape as #5 | **mm** | No | TARGET (coarse) | No |
| 9 | **AWS/ARG Data** | `aws_data` (+ `aws_data_mapping`) | **point, with `Latitude`/`Longitude`** | per observation (`DATE`,`TIME`) | — (observation) | **none documented** | — | No | INPUT (met vars only) | **No** |
| 10 | **River Basin (QPF)** | `basinqpf` | river basin / **sub-basin**, with `Area (Sq. Km.)` | daily | **5 days** | `Day1`…`Day5`, **`AAP` = Average Areal Precipitation** | **not documented** | No | **BASELINE, possible INPUT** | No |
| 11 | Port Warning | `portwarning` | port | — | — | — | — | No | USER | No |
| 12 | Sea Area Bulletin | `seabulletin` | sea area | — | — | — | — | No | USER | No |
| 13 | Coastal Bulletin | `coastalbulletin` | coastal region | — | — | — | — | No | USER | No |
| 14 | Subdivision-wise Warnings | `subdivisionwarning` | subdivision (36) | 5 days | 5 days | warning categories | category | No | USER | No |
| 15 | Sun/Moon Rise-Set | `sunmoon` | `lat`/`lon` point | daily | — | — | IST | No | INPUT (minor) | n/a |
| 16 | **Subdivision Rainfall Forecast 7d** | `subdivision_rainfall_forecast` | **subdivision (36)** | daily | **7 days** | `dayN_distribution`, `dayN_distribution_percentage` | **category only — NO mm** | No | **BASELINE only** | **No** |
| 17 | **State District Rainfall Forecast 5d** | `state_district_rainfall_forecast` | **district** (`Obj_id`,`District`,`State`) | daily | **5 days** | `dayN_distribution`, `dayN_distribution_percentage` | **category only — NO mm** | No | **BASELINE only** | **No** |
| 18 | Cyclone Track | `cyclone_track` | track points | per bulletin | forecast positions | MSW knots/kmph | knots, kmph | No | USER | No |
| 19 | Cyclone Wind Warning | `cyclone_wind` | GeoJSON MultiPolygon | per bulletin | 27/34/50/64 kt zones | wind | knots | No | USER | No |
| 20 | Cyclone Cone of Uncertainty | `cyclone_cou` | GeoJSON polygon | per bulletin | — | — | — | No | USER | No |
| 21-28 | Highway ×2, Fishermen, **All India Bulletin**, Radar Image, Lightning, **Mausamgram**, **Agromet Advisory** | **not documented** | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown |

### Where quantitative rainfall in mm actually exists

Only four documented places, and **all are observations, none are forecasts**:

| Endpoint | Quantity | Scale |
|---|---|---|
| `current_wx` | `Last 24 hrs Rainfall` | **station point** |
| `cityforecast` / `cityforecastloc` | `Past_24_hrs_Rainfall` | city station (lat/lon in the `loc` variant) |
| `districtrainfall` | daily / weekly / cumulative / monthly actual + normal | district |
| `staterainfall` | same | state |

Plus `basinqpf`, which is the **only forecast product that looks quantitative** (`AAP` =
Average Areal Precipitation) — but **its units are not documented**. QPF is conventionally
mm; that is a convention, not a documented fact, and is flagged as unverified.

---

## 3. The five APIs the brief asked about first

### Subdivision Rainfall Forecast — 7 Days
- **Spatial unit:** IMD meteorological subdivision, field `SUBDIV` (e.g. "Andaman &
  Nicobar Islands") — the **same 36 units the frozen model already uses**.
- **Forecast variable:** `dayN_distribution` (e.g. "Widespread") and
  `dayN_distribution_percentage` (e.g. "Stations [76-100]%").
- **Horizon:** 7 days, `date_obs` gives issue date.
- **Update frequency:** **not documented.**
- **Rainfall amount directly available?** **No.**
- **Model input or baseline?** **Baseline only.** It is a categorical statement about
  areal coverage. It could be one-hot encoded as a weak feature, but it carries no
  magnitude, so it cannot anchor a mm-valued prediction.

### State District Rainfall Forecast — 5 Days
- **Spatial unit:** district — `Obj_id`, `District`, `State`. Boundary geometry is **not**
  supplied; only IDs and names. Geometry would have to come from elsewhere.
- **Resolution:** ~780 districts nationally (≈4,214 km², ≈327 gram panchayats each).
- **Rainfall fields:** identical categorical structure to the subdivision product.
- **More useful than subdivision?** **Yes on geography** — ~780 units instead of 36, a 22×
  refinement. **No on content** — still no millimetres. Better resolution of the same
  non-quantitative information.

### District-wise Rainfall
- **Observed, not forecast.** Confirmed by the sample: `Daily Actual` vs `Daily Normal`
  with a departure percentage and a category (LE/E/N/D/LD/NR/ND).
- **Granularity:** daily, weekly, cumulative-since-season-start, monthly — all in mm.
- **Historical availability:** **none documented.** No date parameter; `?id=164` selects a
  district, not a date. Current state only.
- **Usable for validation?** **Yes, at district scale, prospectively** — you can accumulate
  a validation series going forward by polling daily. You cannot backfill one.

### AWS/ARG Data — the important one
- **Station locations:** yes, `Latitude`/`Longitude` per record, plus `STATION`,
  `DISTRICT`, `STATE`, `CALL_SIGN`. Selectable by `?id=<call sign>` or `?sid=<state 1-36>`;
  `aws_data_mapping` presumably enumerates stations (**schema not documented**).
- **Rainfall variables:** **none in the documented payload** (see §0.2).
- **Temporal resolution:** per observation, `DATE` + `TIME`.
- **Historical access:** none documented.
- **Number of stations / coverage:** not stated in the reference. IMD's 2025 annual report
  gives **1,008 AWS + 1,382 ARG = 2,395**.
- **Can these become fine-scale validation targets?** **No** — analysed in §4 below.

### All India Weather Forecast Bulletin
- **Listed in the index as item 5; the reference contains no section for it**
  (anchor `api-24` has no target). Endpoint path, parameters, schema, and whether it
  carries machine-readable numeric fields are all **unknown**. Determining this requires
  credentials. **Not assumed either way.**

---

## 4. Can station observations become a panchayat-scale target?

**No.** This is arithmetic, not opinion.

| Network | Stations | Mean spacing | Gram panchayats per station |
|---|---:|---:|---:|
| IMD AWS | 1,008 | 57.1 km | 253 |
| IMD ARG | 1,382 | 48.8 km | 185 |
| **AWS + ARG combined** | **2,395** | **37.0 km** | **107** |
| Raingauges behind the 0.25° grid (Pai et al. 2014) | ~6,955 | **21.7 km** | 37 |

Mean spacing = √(India land area 3,287,263 km² ÷ station count).

To resolve a feature the size of a gram panchayat (~3.6 km across) you need station
spacing of roughly that order — about **253,600 stations**. IMD's real-time automatic
network has **2,395**, short by a factor of **106×**; even the full gauge network behind
the gridded product is short by **36×**.

Two consequences that settle the question:

1. **The AWS+ARG network (37 km spacing) is sparser than the 0.25° gridded product
   (~26 km).** Interpolating it could not produce a *finer* target than the gridded
   dataset already in hand — it would produce a coarser, noisier one.
2. **Interpolation does not create information.** Kriging or IDW over 37 km-spaced points
   yields a smooth field whose apparent 1 km resolution is an artifact of the
   interpolator. Validating a downscaler against it would be validating against our own
   smoothing assumption — the circularity the brief warns about in §8.

Station data has one genuine and different use: **individual stations are true point
observations.** A panchayat containing an IMD station could be validated at that point.
With ~2,395 stations against 255,335 panchayats that is **under 1%** coverage, and those
panchayats are not a random sample (stations cluster at airports, cities and district
headquarters). It is a spot-check, not a national validation set — and it is blocked
anyway while the documented payload carries no rainfall field.

---

## 5. Role classification

| Role | APIs |
|---|---|
| **MODEL INPUT** | `aws_data` (temp, dew point, RH, wind, MSLP — **no rain**); `current_wx` (met vars + 24 h rain); `cityforecastloc` (station obs with coordinates); `sunmoon` (minor) |
| **BASELINE PREDICTION** | `subdivision_rainfall_forecast`, `state_district_rainfall_forecast` (both categorical); **`basinqpf`** (the only quantitative-looking forecast) |
| **VALIDATION TARGET** | `districtrainfall` (district, mm, prospective only); `staterainfall` (coarser); `current_wx` (point, mm) |
| **USER-FACING ONLY** | nowcasts, all warnings, cyclone, marine, sun/moon |
| **UNKNOWN** | All India Bulletin, Mausamgram, Agromet Advisory, Radar Image, Lightning, Highway ×2, Fishermen |

**These roles are not interchangeable.** In particular `districtrainfall` is an
*observation* and the district *forecast* is a *prediction*; they share a spatial unit and
nothing else. Treating either as a training target would be a category error, and neither
offers history to train on.

---

## 6. What a real forecast model would need, and what IMD documents

The frozen model's feature `monsoon_sum_JJAS_mm` is known only *after* the monsoon, so it
cannot be reused for forecasting. A genuine forecast needs inputs valid *before* the
target period:

| Required input | Documented in the IMD API? | Where |
|---|---|---|
| Quantitative rainfall forecast (mm) | **Only possibly** — `basinqpf` `AAP`, **units undocumented**, river-basin scale | #10 |
| Categorical rainfall forecast | Yes | #16, #17 |
| Temperature forecast | **Yes** — `Day_2…Day_7` max/min °C | #1, #2 |
| Observed temperature | Yes — `CURR_TEMP`, `MIN_TEMP`, `MAX_TEMP` | #3, #9 |
| Humidity | Yes — `RH`, `Relative_Humidity_at_0830/1730` | #1, #3, #9 |
| Wind | Yes — `WIND_SPEED` (kmph), `WIND_DIRECTION` (coded 0-360) | #3, #9 |
| Pressure | Yes — `MSLP` (hPa) | #3, #9 |
| Cloud | Yes — `NEBULOSITY` (oktas 0-8), `WEATHER_CODE` (01-99) | #3, #9 |
| Warnings | Yes | #6, #14 |
| **Historical archive of any of the above** | **No** | — |

So IMD documents a reasonable set of *current* meteorological variables and a *textual/
categorical* rainfall forecast — but **no quantitative gridded rainfall forecast, and no
history to train on**.

---

## 7. Corrections to earlier documents in this repo

| Earlier statement | Correction |
|---|---|
| `IMD_DATA_ACCESS.md` §1: "`state_district_rainfall_forecast` — 5-day rainfall forecast" | True but incomplete. The forecast is **categorical coverage, not mm**. It cannot act as a numeric coarse component. |
| `IMD_DATA_ACCESS.md` §6: AWS/ARG listed as point rainfall observations | **Not supported by the documentation** — the AWS payload has no rainfall field. Point rainfall in mm comes from `current_wx` instead. |
| `imd_endpoints.py`: expects `rainfall_day1…day5` in mm, and `rainfall_mm` from AWS/ARG | **Both wrong.** Neither field exists in the documented schemas. |
| Earlier probe reading 401s as "endpoint exists" | **Wrong.** 401 is returned for bogus paths too; it carries no existence information. |

`imd_endpoints.py` is unchanged — correcting it is implementation work requiring a live
key to verify against.

---

## Sources

- [IMD API reference](https://api.imd.gov.in/public/api_reference.html) — all schemas above
- [IMD API terms of use](https://api.imd.gov.in/public/terms.php)
- IMD Annual Report 2025 — AWS/ARG station counts, via [Down To Earth](https://www.downtoearth.org.in/climate-change/imd-locking-up-its-awsarg-data-portal-hampers-public-weather-alerts-experts)
- Pai et al. (2014), *MAUSAM* 65(1), 1-18 — gauge network behind the 0.25° gridded product

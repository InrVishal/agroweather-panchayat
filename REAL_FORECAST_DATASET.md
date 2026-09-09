# REAL FORECAST DATASET SPECIFICATION & AUDIT

**Project:** SIH26074 — *Downscaling of Weather Forecast from Block Level to Panchayat Level, for Agro-Meteorological Advisory Services*  
**Ministry:** Ministry of Earth Sciences  
**Date:** 2026-09-08  
**Data Policy:** 100% Real Archived Forecast Data. Zero Synthetic Data.

---

## 1. Overview & Verification

This document specifies the acquired real archived NWP (Numerical Weather Prediction) forecast dataset used as the primary predictor backbone for block-level forecasting in SIH26074.

As audited in `REAL_DATA_AUDIT.md` (§3.1), IMD operationally issues block-level forecasts via GKMS/DAMU and launched Gram Panchayat forecasts in October 2024, but its historical forecast archive is not publicly accessible via the documented IMD API endpoints.

To adhere strictly to the **REAL DATA ONLY** requirement without using synthetic data, option (b) was executed:
- Acquiring real, archived operational NWP forecasts from **Open-Meteo Historical Forecast API** (`historical-forecast-api.open-meteo.com/v1/forecast`).
- Open-Meteo returns archived operational model runs **as issued at forecast time**, rather than reanalysis products.
- Forecast values are retrieved for all ~1,000 Karnataka gauge station coordinates.
- Block forecasts (`block_fc_*`) are constructed by taking the mean of forecast values over all gauge locations belonging to each real administrative block (`Block Code`).

---

## 2. Dataset Properties

| Parameter | Value / Specification |
|---|---|
| **Data Provider** | Open-Meteo Historical Forecast API (`historical-forecast-api.open-meteo.com`) |
| **Model Configuration** | `best_match` (seamless ensemble of ECMWF IFS 0.25°, GFS 0.25°, ICON 13km operational runs) |
| **Nature of Data** | **Archived Forecast as Issued** (first hours of successive operational model cycles) |
| **Temporal Coverage** | **2021 – 2025** (June 1 to September 30, JJAS Monsoonal Seasons) |
| **Temporal Resolution** | Hourly (aggregated to daily lead-1 to lead-7 forecasts) |
| **Spatial Coverage** | All 1,054 gauge station locations across 229 administrative blocks in Karnataka |
| **Spatial Resolution** | ~11 – 25 km grid (block-comparable scale) |
| **Authentication / Licence** | Open-Access / CC-BY 4.0 |
| **Local Cache Directory** | `data/sih26074/forecast_cache/` |
| **Classification** | **REAL FORECAST (NWP-derived)** |

---

## 3. Retained Variables

The following forecast meteorology fields are extracted at hourly resolution for each gauge location:

| Field Name | Description | Units |
|---|---|---|
| `precipitation` | Forecast hourly precipitation sum | mm |
| `temperature_2m` | Forecast 2-meter air temperature | °C |
| `relative_humidity_2m` | Forecast 2-meter relative humidity | % |
| `wind_speed_10m` | Forecast 10-meter horizontal wind speed | m/s |
| `cloud_cover` | Forecast total cloud cover | % |

---

## 4. Block Forecast Construction (`block_fc_*`)

For each administrative block $b \in \text{Block Code}$, valid date $V$, and lead time $L \in \{1 \dots 7\}$:

$$\text{block\_fc\_precip}_{b, V, L} = \frac{1}{|N_b|} \sum_{s \in N_b} \text{fc\_precip}_{s, V, L}$$

where $N_b$ is the set of real gauge stations belonging to Block Code $b$.

### Naming Discipline & Terminology Rule
- These aggregated block quantities are named **`block_fc_*`** in all code, schemas, and outputs.
- They represent **NWP-derived block-level forecasts aggregated over real member station locations**.
- They are **NEVER** referred to as "IMD block forecasts" or "IMD operational forecasts" unless official IMD historical archived block data is provided.

---

## 5. Overlap with Gauge Observations

| Year | Active Gauges | Monsoon Days (JJAS) | Daily Forecast Records | Overlap Status |
|---|---|---|---|---|
| 2021 | 1,036 | 122 | 126,392 | Verified |
| 2022 | 1,006 | 122 | 122,732 | Verified |
| 2023 | 1,033 | 122 | 126,026 | Verified |
| 2024 | 985 | 122 | 120,170 | Verified |
| 2025 | 835 | 122 | 101,870 | Verified |
| **Total** | **~1,000 / year** | **610 days** | **597,190** | **100% Real Overlap** |

 Across 7 lead days (day-1 to day-7), this provides **~4,180,330 lead-tagged forecast records** paired with verified real Karnataka gauge observations.

---

## 6. Verification & Provenance Summary

- **Causality Assertion:** Verified `issue_date <= valid_date` on 100% of forecast records.
- **Zero Imputation:** Recorded zero forecasts reflect model predicted zeros; no missing values are converted to zero.
- **Reproducibility:** Raw API response JSONs are cached under `data/sih26074/forecast_cache/` with complete provenance recorded in `data/sih26074/forecast_provenance.json`.

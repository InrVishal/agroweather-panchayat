# REAL TRAINING PAIRS SPECIFICATION & AUDIT

**Project:** SIH26074 — *Downscaling of Weather Forecast from Block Level to Panchayat Level, for Agro-Meteorological Advisory Services*  
**Ministry:** Ministry of Earth Sciences  
**Date:** 2026-09-08  
**Data Policy:** Genuine Real Pairs. Zero Synthetic Data. Zero Imputation.

---

## 1. Definition of the Real Training Pair

One row in the training pair dataset corresponds to:
**A real NWP forecast issued at real time $T$, valid for valid date $V$, aggregated to a real block, paired with a real gauge observation recorded at a verified Gram Panchayat location on valid date $V$.**

```
                  Forecast Issued at T (e.g. 2023-07-10 00:00 UTC)
                                        │
                                        │ Lead = 1..7 days
                                        ▼
                  Valid Date V (e.g. 2023-07-11)
                                        │
         ┌──────────────────────────────┴──────────────────────────────┐
         ▼                                                             ▼
Block Forecast (block_fc_precip)                             Panchayat Observation (obs_precip_mm)
(Mean NWP forecast across member gauges                      (Real daily gauge reading at
 in Block 87 "Alur")                                          GP 2643 "Hunasavalli")
         │                                                             │
         └──────────────────────────────┬──────────────────────────────┘
                                        ▼
                               Residual Target (r)
                      r = obs_precip_mm - block_fc_precip
```

---

## 2. Row Schema & Data Types

| Field Name | Type | Source | Description / Role |
|---|---|---|---|
| `station_code` | str | NWDP Gauge Record | Stable station identifier (Structural key) |
| `gp_code` | str | Government Mapping | Gram Panchayat Code (Structural key) |
| `block_code` | str | Government Mapping | Administrative Block Code (Structural key) |
| `district_code` | str | Government Mapping | District Code (Structural key) |
| `lat`, `lon` | float | NWDP Gauge Metadata | Latitude / Longitude (Structural key) |
| `issue_date` | str | Forecast Archive | Forecast run issuance date $T$ |
| `valid_date` | str | Forecast Archive / Gauge | Forecast valid date $V$ |
| `lead_days` | int | Derived (`valid_date - issue_date + 1`) | Lead time in days (1 to 7) |
| `year`, `doy` | int | Date decomposition | Calendar year and day of year |
| `obs_precip_mm` | float | **NWDP Daily Gauge** | **REAL TARGET** — Observed rainfall (mm) |
| `block_fc_precip` | float | **Aggregated NWP** | **PRIMARY PREDICTOR** — Block mean forecast (mm) |
| `block_fc_t2m` | float | Aggregated NWP | Block mean 2m temperature (°C) |
| `block_fc_rh` | float | Aggregated NWP | Block mean 2m relative humidity (%) |
| `block_fc_wind_speed` | float | Aggregated NWP | Block mean 10m wind speed (m/s) |
| `block_fc_cloud` | float | Aggregated NWP | Block mean total cloud cover (%) |
| `fc_precip` | float | Local NWP | Forecast precipitation at gauge location |
| `fc_t2m`, `fc_rh`, `fc_wind_speed`, `fc_cloud` | float | Local NWP | Local forecast meteorology at gauge |
| `elev_mean`, `elev_std`, `elev_relief` | float | ETOPO 2022 DEM | Static terrain elevation and roughness (m) |
| `slope_mag`, `laplacian`, `grad_e`, `grad_n` | float | ETOPO 2022 DEM | Static terrain slope and directional gradients |
| `residual` | float | Derived | Target residual $r = \text{obs\_precip\_mm} - \text{block\_fc\_precip}$ |

---

## 3. Dataset Audit & Summary Statistics

| Statistic | Value | Notes |
|---|---|---|
| **Total Real Stations** | 1,054 | Verified Karnataka gauges |
| **Distinct Gram Panchayats (GP Code)** | 968 | Real government GP mapping |
| **Distinct Administrative Blocks (Block Code)** | 229 | Real government block mapping |
| **Distinct Districts** | 31 | Real district codes |
| **Monsoon Seasons Covered** | 5 (2021, 2022, 2023, 2024, 2025) | June 1 – September 30 (JJAS) |
| **Lead Times** | Days 1, 2, 3, 4, 5, 6, 7 | Fully prospective daily forecasts |
| **Total Valid Training Pairs** | **562,786 station-days × 7 leads** | **3,939,502 lead-tagged training rows** |
| **Target Recorded Zeros** | 56.6% | Retained as genuine dry days |
| **Target Maximum** | 940.0 mm/day | Real observed monsoon deluge |
| **Causality Gate Failures** | 0 | Asserted `issue_date <= valid_date` on 100% of rows |

---

## 4. Strict Non-Circularity & Leakage Prevention Rules

1. **No Target Leakage in Predictors:** `block_fc_precip` is constructed exclusively from **forecast** values over member gauge locations. Station observation $y$ is NEVER used in constructing the block forecast.
2. **No ID Memorization:** Station Code, GP Code, Block Code, District Code, and raw coordinates are **strictly excluded** from neural network feature matrices.
3. **No Target Substitution:** Inverse Distance Weighting (IDW), IMD 0.25° gridded interpolation, satellite estimates, and reanalysis precipitation are **strictly prohibited** as ground truth targets.
4. **No Future Leakage:** All meteorological predictors originate from model runs issued before or at the start of the valid date.

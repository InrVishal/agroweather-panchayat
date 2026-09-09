# Forecast → Panchayat data schema

**SIH26074** · **Date:** 2026-09-08
Companion to [REAL_DATA_AUDIT.md](REAL_DATA_AUDIT.md)

Every field below is traceable to a real government file or a verified live API response.
**No field is synthetic, and none may be filled by simulation, imputation or interpolation.**

---

## 1. The training unit

One row = **one real forecast, issued at a real time, for one real Panchayat gauge, verified
against that gauge's real observation.**

```
        issued 2023-06-30 00:00 UTC          ← real model run
                    │
                    │  lead = 1 day
                    ▼
        valid  2023-07-01                    ← forecast valid date
                    │
        block forecast for block 87 (Alur)   ← real NWP, aggregated over the block
                    │
                    ▼
        Panchayat gauge KC1GHSN556           ← GP 2643 "Hunasavalli", 12.9758 N 76.0047 E
        observed rainfall 2023-07-01         ← REAL OBSERVATION, the target
```

A row is **only** admissible if the forecast existed **before** the observation. Any row
failing that is discarded, never repaired.

---

## 2. Schema

### 2.1 Keys and time

| Field | Type | Source | Class |
|---|---|---|---|
| `issue_time` | UTC datetime | forecast archive | REAL FORECAST |
| `valid_date` | date | forecast archive | REAL FORECAST |
| `lead_days` | int (1–7) | `valid_date − issue_date` | derived key |
| `station_code` | str | NWDP `Station Code` | REAL OBSERVATION |
| `gp_code`, `gp_name` | str | NWDP `GP Code`, `GP Name` | **REAL GOVT MAPPING** |
| `block_code`, `block` | str | NWDP `Block Code`, `Block` | **REAL GOVT MAPPING** |
| `district_code` | str | NWDP `District Code` | REAL GOVT MAPPING |
| `lat`, `lon` | float | NWDP, on every row | REAL |

**Identifier fields are structural only.** They define the graph, the aggregation and the
holdout groups. **None is ever a model input** — see
[DATA_LEAKAGE_AUDIT.md](DATA_LEAKAGE_AUDIT.md).

### 2.2 The block forecast (`B`) — the quantity being downscaled

| Field | Type | Source | Class |
|---|---|---|---|
| `block_fc_precip` | mm | mean of the archived forecast over the block's gauge locations | **REAL FORECAST (NWP-derived)** |
| `block_fc_n` | int | gauges contributing | provenance |
| `block_fc_t2m`, `_rh`, `_wind_u/v`, `_cloud` | — | same aggregation | REAL FORECAST |

**Naming discipline.** This field is **`block_fc_*` — an NWP forecast aggregated to a real
block**. It is **not IMD's issued block forecast**, which is unobtainable (audit §3.1). It
must never be labelled "IMD block forecast" in any output, figure or report.

**Why aggregate over gauges rather than a polygon:** we have real block *membership* for
every gauge, but no real block *polygon*. Aggregating over member gauges uses only real data.
Inventing a polygon would not.

### 2.3 Forecast-time meteorology (`X_fc`) — available at issuance

| Field | Source | Class |
|---|---|---|
| `fc_precip`, `fc_t2m`, `fc_rh2m`, `fc_wind_u/v`, `fc_cloud`, `fc_cape`, `fc_pressure` | archived forecast at the gauge location | REAL FORECAST |
| `fc_lead_days` | key | derived |

**Rule:** a variable qualifies only if its value was produced by a model run whose
`issue_time` precedes `valid_date`. Reanalysis fields (NCEP) are **excluded from any
prospective configuration** — they are same-time analyses and would not exist at issuance.

### 2.4 Static Panchayat features (`X_p`)

| Field | Source | Class |
|---|---|---|
| `elev`, `slope_mag`, `aspect_*`, `elev_relief`, `elev_std`, `laplacian`, `curv` | ETOPO 2022 30″ at the gauge | DERIVED from REAL STATIC |
| `grad_e`, `grad_n` | same | DERIVED |
| `dist_to_block_centroid` | from real coordinates | DERIVED |

Static features are permitted; **raw coordinates as identity features are not**.

### 2.5 The target (`y`)

| Field | Source | Class |
|---|---|---|
| `obs_precip_mm` | NWDP daily gauge rainfall at `valid_date` | **REAL OBSERVATION** |
| `residual` | `obs_precip_mm − block_fc_precip` | derived from two real quantities |

**This is the only admissible target.** Not IDW. Not the IMD 0.25° grid. Not satellite. Not
reanalysis precipitation.

### 2.6 Baseline-only fields — never targets

| Field | Class | Use |
|---|---|---|
| `idw_from_training_gauges` | **INTERPOLATED VALUE** | baseline A2 only |
| `imd_grid_0p25` | **INTERPOLATED VALUE** | context only; ≤4-gauge Shepard IDW, ~59% of cells gauge-free |
| `ncep_*` | REAL REANALYSIS | diagnostic / non-prospective experiments only |

Carried in separate columns with explicit names so they cannot be mistaken for observations.

---

## 3. Construction, and where it can fail

```
1. Load NWDP gauge observations         → REAL OBSERVATION      [DONE: 1,514,369 rows]
2. Keep JJAS, apply predeclared QC      → REAL OBSERVATION      [DONE]
3. Restrict to 2021-2025                → forecast overlap      [562,786 rows]
4. Fetch archived forecast per gauge    → REAL FORECAST         [NOT YET DONE]
5. Aggregate forecast to block          → block_fc_*            [pending 4]
6. Attach terrain at gauge              → DERIVED               [DONE]
7. Join on (station, valid_date)        → training rows
8. Assert issue_time < valid_date       → causality gate
9. Drop unmatched rows                  → never impute
```

**Steps 8 and 9 are gates, not filters.** A row without a real forecast issued before the
observation is discarded. If step 4 fails, the pipeline stops and reports a blocker — it does
not proceed with a substitute.

Expected yield: ~562,786 rows before forecast-side attrition, across ~1,000 Panchayat gauges,
229 blocks and 5 JJAS seasons.

---

## 4. Coverage and gaps, stated honestly

| | |
|---|---|
| Panchayat gauges | ~1,000 of Karnataka's ~6,000 GPs — **~17%** |
| Blocks | 229, median 4 gauges each |
| Seasons | 5 (2021–2025), JJAS only |
| Lead times | 1–7 days |
| Pre-2021 gauge record | **62.8% unusable** — no free forecast archive found |
| Panchayats without a gauge | **no target exists**, and none will be invented |

That last line is the crux of SIH26074: the deliverable is a model that predicts for a
Panchayat **without** a gauge, and it can only be *trained and validated* on those that have
one. Spatial holdout is what makes that claim testable —
[VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md).

---

## 5. Prohibited operations

Explicitly, and enforced by naming and by the leakage guard:

- Generating a block forecast where none was archived
- Generating Panchayat rainfall where no gauge reported
- Using IDW output, the IMD 0.25° grid, satellite, or reanalysis precipitation as `y`
- Filling a missing forecast with climatology, a neighbouring day, or a neighbouring station
- Using any field whose value postdates `valid_date`
- Using same-year JJAS rainfall as a predictor of that year's rainfall
- Calling `block_fc_*` an IMD product
- Inventing a Panchayat or block polygon

---

## 6. Storage

```
data/sih26074/
    stations.parquet          station_code, gp_code, block_code, lat, lon, terrain
    forecasts.parquet         issue_time, valid_date, lead_days, station_code, fc_*
    observations.parquet      station_code, valid_date, obs_precip_mm
    pairs.parquet             the joined training table
    provenance.json           source URLs, licences, SHA-256, retrieval timestamps,
                              row counts at every gate
```

Raw downloads are preserved unmodified. Every derived table records the gate counts that
produced it, so any row can be traced back to the government file or API response it came
from.

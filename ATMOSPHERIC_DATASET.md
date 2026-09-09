# Atmospheric-phase datasets

**Date:** 2026-09-08 · Built by `prepare_ksndmc_daily.py` and `prepare_atmos.py`
Provenance: `data/ksndmc/ksndmc_daily_provenance.json`, `data/atmos/atmos_provenance.json`

---

## 1. Fine-scale target — Karnataka daily gauge rainfall

The Phase 1 gate required multi-year daily station rainfall, and instructed a full stop if
only the 2023 annual file existed. It does not.

| | |
|---|---|
| Publisher | Karnataka Water Resources Dept., via **National Water Data Portal** (Ministry of Jal Shakti) |
| Dataset | *Rainfall Manual Daily Karnataka* (`nwdp.nwic.gov.in`, `fde650de-…`) |
| Licence | **Other (Open)** |
| Retrieved | 2026-09-08, six CSV chunks, **652,306,072 bytes** total |
| Checksums | `data/ksndmc/daily_checksums.json` (SHA-256 per file) |

### Schema — everything the phase needed

```
Station Code, Location Name, State, State Code, District, District Code,
Block, Block Code, Taluk, GP Name, GP Code, Basin, ..., Latitude, Longitude,
Monitoring Date, Rainfall (mm)
```

Unlike the 2023 annual file used last phase, this carries a **stable `Station Code`**,
**coordinates on every row**, **gram-panchayat codes**, and an **explicit date** — so no
name-based join is needed and none of last phase's 23.5% join loss occurs.

### Verified properties

| | |
|---|---|
| Rows read | **4,589,240** |
| Unparseable dates | **0** |
| Stations (JJAS, post-QC) | **1,054** — all with coordinates |
| Station-years | **12,413** |
| **Station-days** | **1,514,369** |
| Years | **2013–2025** (13) |
| **Zero-rainfall days recorded** | **56.6%** |
| Daily rainfall | mean 8.28 mm, p99 103.2, max 940.0 |
| 0.25° cells occupied | 286, median 3 stations per cell |
| Station elevation | 6–1,523 m; relief to 769 m |

**The 56.6% recorded zeros are the decisive property.** This is a complete daily series, not
a rain-events file, so daily and seasonal quantities can be computed without ever treating
"not observed" as "no rain" — the error this project has refused since `prepare_imd_grid.py`.

### QC — predeclared in `prepare_ksndmc_daily.py :: QC_RULES`

| Rule | Dropped |
|---|---|
| date parses as dd-mm-YYYY | 0 |
| rainfall numeric | 0 |
| rainfall ≥ 0 | 0 |
| **rainfall ≤ 1000 mm/day** — above India's highest recorded daily total outside the Meghalaya hills; such values are cumulative counters that failed to reset | **2** |
| coordinates finite and inside Karnataka | 0 |
| **≥ 100 of 122 JJAS days present** per station-year | **329 station-years** |

Only **2 rows in 4.59 million** failed the physical ceiling. The retained maximum is
**940 mm in one day** — an extreme value deliberately kept, since the rule targets
impossibility, not magnitude.

### Rejected alternative

The other NWDP Karnataka daily dataset (`0a3a5673-…`, "Karnataka Water Department") has
**85 stations at 47 km spacing — coarser than the grid it would refine** — and records
events rather than a complete series, so annual totals are uncomputable. Rejected in the
previous phase and again here.

---

## 2. Atmospheric state — NCEP/NCAR Reanalysis 1 dailies

| | |
|---|---|
| Provider | NOAA PSL / NCEP-NCAR Reanalysis 1, **Dailies** |
| Access | THREDDS OPeNDAP, **no credentials**, same route as `prepare_flow.py` |
| Licence | U.S. Government work, public domain |
| Resolution | **2.5°** (~275 km); ~20 grid points span Karnataka |
| Window | lat **20.0–10.0 °N** (descending), lon **72.5–80.0 °E** |
| Period | **2013–2025**, all 4,748 days |
| **Missing values** | **0** |
| Transfer | ~2.7 MB total |

### Fields

`u850`, `v850` (wind) · `w500` (omega) · `q850` (specific humidity) · `t850` · `z500` ·
`pwat` (precipitable water) · `slp` · **`prate`** (model precipitation, T62 Gaussian grid,
converted to mm/day — the coarse input, **never ground truth**).

### Verification, hard-failed in code

| Check | Result |
|---|---|
| Latitude axis descends (the ETOPO trap) | Pass — 20.0 … 10.0 |
| Window covers Karnataka | Pass |
| Level index 2 really is 850 hPa | Pass |
| Level index 5 really is 500 hPa | Pass |
| **JJAS mean 850 hPa u-wind is westerly** | **+8.65 m/s** — the monsoon jet |
| JJAS mean q850 | 12.16 g/kg |
| JJAS mean omega500 | **−0.0224 Pa/s** (negative = ascent) |
| JJAS mean precipitable water | 48.9 kg/m² |
| JJAS mean model precipitation | 6.38 mm/day |

Every value is physically correct for the Indian summer monsoon.

### Why not ERA5 — checked, not assumed

| Route | Outcome |
|---|---|
| Copernicus CDS / NOAA RDA | registration required; **no credentials are requested in this project** |
| AWS `era5-pds` | anonymous listing returns **HTTP 403** |
| ARCO-ERA5 (Google Cloud) | public and reachable, but 0.25° archives are chunked **one global field per timestep** — a Karnataka window over ~1,500 days × ~10 variables would transfer **tens of GB to keep a few MB**. Rejected on cost |
| **NCEP R1 dailies** | **credential-free, true server-side subsetting, complete 2013–2025, 2.7 MB** |

**The cost is resolution**, and it bounds what this phase can conclude — see §4.

---

## 3. Matching

**Spatial:** nearest 2.5° cell per station. Not bilinear — at 2.5° with ~20 points over the
region, interpolation would invent gradients the data does not resolve. `prate` is matched on
its own T62 Gaussian grid (6 × 6 window, 20.0–10.5 °N, 71.25–80.62 °E).

**Temporal:** exact calendar-day match. No temporal interpolation.

**Known mismatch, uncorrected:** reanalysis daily means are centred on the calendar day;
Indian gauge daily totals run roughly 08:30–08:30 IST. Correcting this would require
assumptions about reporting practice the publisher does not document. It adds noise; it
cannot manufacture signal.

**Coarse–target relationship:** NCEP `prate` at the stations averages 6.64 mm/day against a
gauge mean of 8.28 mm/day, correlation **0.208**. The coarse field is weak — which is
honest about what a 1.9° model precipitation field can do at a point, and is why calibrated
baselines A1/A2 are reported alongside the raw field.

---

## 4. What this data can and cannot answer

**Can:** whether the *day's* weather regime — flow direction, speed, moisture, ascent —
modulates the terrain–rainfall relationship, and whether that modulation transfers to unseen
stations and unseen years.

**Cannot:** whether *fine-scale* atmospheric structure locates rainfall. At 2.5° the
atmosphere is nearly uniform across Karnataka, so all spatial variation in the interaction
terms comes from terrain, with the atmosphere supplying a mostly time-dependent multiplier.

That limitation is also a safeguard: a fine-scale atmospheric field could act as a spatial
lookup table — the leakage trap this project keeps hitting. At 2.5° the atmosphere cannot
encode station identity, which is what makes the two-mode permutation test meaningful.

A negative result here does not close the fine-scale-atmosphere question, and the decision
document preserves that distinction.

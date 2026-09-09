# Atmospheric-state phase — plan

**Date:** 2026-09-08 · Written **before** any model was fitted.

**This is HISTORICAL ATMOSPHERIC-STATE SPATIAL GENERALISATION. It is not forecasting.**

---

## 1. The hypothesis, and why it is not a rescue of the last one

The terrain line is closed. The Karnataka observed-target experiment showed the failure mode
precisely: **the same terrain produces different rainfall responses in different regions** —
a model trained on the Ghats was **+383 mm worse than doing nothing** on the interior.

Every covariate tested across four phases has been **time-invariant geography** multiplied by
a **1981–2010 JJAS mean wind at 2.5°**. The response of terrain to airflow is not a constant;
it depends on the moisture, speed and direction of the air arriving *on that day*.

> **Hypothesis:** time-varying atmospheric state supplies the regime information that makes
> fine-scale rainfall structure transferable to unseen locations.

This is a hypothesis. Four have now failed. This one may too.

---

## 2. Phase 1 gate — multi-year daily gauge data

The brief requires stopping if only 2023 annual data exists. It does not.

Searching beyond the KSNDMC/Open City route used last phase located the **National Water Data
Portal** (`nwdp.nwic.gov.in`, Ministry of Jal Shakti) dataset *"Rainfall Manual Daily
Karnataka"* — chunked CSVs spanning **1900–2030**, licence **Other (Open)**.

Verified on the 2019–2020 chunk (107,357,840 bytes, SHA-256 `00d4d1a242be4e54…`):

| Check | Result |
|---|---|
| Rows | 755,040 |
| Unparseable dates | **0** |
| Distinct station codes | **1,050** |
| **Stations with latitude/longitude** | **1,050 (100%)** |
| Records per station | median **731 of 731** possible days |
| Stations with ≥700 records | 991 |
| **JJAS records per station** | median **244 of 244** |
| **Zero-rainfall days recorded** | **53.3%** — a true daily series, not rain-days-only |
| Stations with a GP (gram panchayat) code | 992 |
| 0.25° cells occupied | 286, median 3 stations per cell |

**This is a genuine complete daily series with a stable `Station Code`, coordinates, and GP
codes.** It is a different and better distribution of the same Karnataka network than the
annual 2023 file used last phase, and it resolves every Phase 1 requirement except QC flags.

Crucially, **zeros are recorded**, so daily and seasonal totals can be computed without the
"missing treated as zero" error this project has refused since `prepare_imd_grid.py`.

**Gate: PASS.** Target years **2013–2025**.

### Rejected, and why

The other NWDP Karnataka dataset (`Rainfall (Manual - Daily), Karnataka Water Department`,
`0a3a5673-…`) has only **85 stations at 47 km spacing — coarser than the grid it would
refine** — and records events rather than a complete series, so annual totals are
uncomputable. Rejected last phase, rejected again.

---

## 3. Data inventory

| Role | Source | Resolution | Period | Independence |
|---|---|---|---|---|
| **Fine target** | Karnataka daily gauge rainfall (NWDP) | point, ~1,050 stations | 2013–2025 daily | **B** |
| **Coarse precipitation** | NCEP/NCAR R1 `prate` | T62 Gaussian (~1.9°) | daily | **A** — model output, no gauge input |
| **Atmospheric state** | NCEP/NCAR R1 Dailies | 2.5° | daily | **A** |
| **Static terrain (control)** | ETOPO 2022 30″, already held | ~900 m | static | A |

### Why NCEP and not ERA5 — checked, not assumed

| Route | Outcome |
|---|---|
| Copernicus CDS / NOAA RDA | Registration required. **No credentials are requested in this project.** |
| AWS `era5-pds` | Anonymous listing returns **HTTP 403** |
| ARCO-ERA5 on Google Cloud | Public and reachable — but 0.25° archives are chunked **one global field per timestep**. Extracting a Karnataka window for ~1,500 days × ~10 variables would transfer **tens of GB to keep a few MB**. Rejected on cost, not availability |
| **NCEP/NCAR R1 Dailies (NOAA PSL OPeNDAP)** | **Credential-free, genuine server-side subsetting, 1948–present, ~3 MB total** |

**The cost is resolution: 2.5° (~275 km), about 20 grid points over Karnataka.** So the
atmospheric fields carry mainly *temporal* regime information and almost no spatial gradient.

That is a real limitation and it is stated in advance. It is also a **safeguard**: a
fine-scale atmospheric field could act as a spatial lookup table — the exact leakage trap
this project has hit repeatedly. At 2.5° the atmosphere cannot encode station identity.

The consequence for interpretation: this experiment tests **"does the day's weather regime
modulate the terrain response?"** It cannot test "does fine-scale atmospheric structure
locate rainfall." A negative here does not close the second question.

---

## 4. Variables — compact and physically motivated, not a feature dump

| Field | Level | Why |
|---|---|---|
| `u850`, `v850` | 850 hPa | the monsoon flow **on the day** — replaces the climatology |
| `w500` (omega) | 500 hPa | large-scale ascent/subsidence |
| `q850` | 850 hPa | low-level moisture available to be lifted |
| `t850` | 850 hPa | thermal state |
| `z500` | 500 hPa | synoptic pattern |
| `pwat` | column | total precipitable water (the TCWV analogue) |
| `slp` | surface | monsoon trough position |
| `prate` | surface | **model precipitation — the coarse input, never ground truth** |

Eight fields plus precipitation. CAPE is not carried in NCEP R1 Dailies at this level and is
not substituted.

The scientifically important derived quantity is the **daily orographic forcing**:

```
w_orog_daily = |V850(day)| × ( ∇elevation · V̂850(day) )
```

the same `V·∇h` used in the terrain phase, but with **the day's actual wind** instead of a
40-year mean. If the hypothesis has any content, this is where it lives.

---

## 5. Matching

**Spatial.** Nearest-neighbour from the 2.5° NCEP grid to each station's coordinates. Not
bilinear: at 2.5° with ~20 points over the region, interpolation would invent gradients the
data does not resolve. Documented as a limitation rather than dressed up.
Terrain is sampled from the 30″ DEM at the station coordinate, as last phase.

**Temporal.** Exact calendar-day match — daily gauge total to daily reanalysis field, same
date. No temporal interpolation. Reanalysis daily means are centred on the day; gauge daily
totals are typically 08:30 IST to 08:30 IST. **This ±½-day mismatch is real and is not
corrected**, because correcting it would require assumptions about reporting practice that
KSNDMC does not document.

**Atmospheric predictors never touch rainfall observations.** No field is built from, scaled
by, or corrected against the target.

---

## 6. Independence and circularity

| Risk | Assessment |
|---|---|
| NCEP assimilating Indian rain gauges | **No.** Precipitation is a free-running model output in NCEP R1, never assimilated. Rating **A** |
| `prate` as coarse input vs gauge target | Different quantities from different institutions; no shared rainfall data. **Clean** |
| Gauge overlap with IMD's gridding archive | Irrelevant here — **the IMD grid is not used in this experiment at all** |
| Atmospheric field acting as spatial lookup | Structurally prevented by 2.5° resolution; tested by permutation regardless |

---

## 7. Validation, fixed in advance

| Regime | Construction |
|---|---|
| **Spatial block CV** | contiguous 0.5° blocks, 5 folds |
| **Leave-cell-out** | whole 0.25° cells held out |
| **Leave-region-out** | Ghats+coast vs interior |
| **Temporal holdout** | **chronological**: train ≤2020, validate 2021–2022, test 2023–2025 |
| **Spatiotemporal holdout** | unseen blocks **and** unseen years — the closest proxy to "new panchayat + future weather" |
| **Permutation** | spatial scramble; and **temporal shuffle** of the atmospheric series |
| **IDW** | from training gauges only |

The chronological split is declared here, before fitting. **The 2023–2025 test period is not
tuned on.**

## 8. Models

A coarse only · B + terrain (control) · C + atmospheric state · D + terrain + atmosphere.
Ridge, standardised, unpenalised intercept, explicit `coarse + residual` decomposition.
At most one controlled nonlinear model. No hyperparameter search.

**Calibrated coarse baselines (A1 offset, A2 linear) are mandatory** — last phase, 74.8% of
the apparent improvement turned out to be pure bias correction, and reporting against the
raw baseline would have overstated the result fourfold.

## 9. Banned

Latitude, longitude, station ID, station history, station climatology, target-derived
statistics, administrative identity, cell-specific offsets. Enforced in code.

## 10. Success criteria

All ten from the brief, notably: improvement under spatial holdout, leave-cell-out,
**temporal holdout**, ideally spatiotemporal; beats permutation controls; not confined to one
region; physically interpretable regime behaviour; materially better than static terrain.
**A tiny numerical improvement is not sufficient.**

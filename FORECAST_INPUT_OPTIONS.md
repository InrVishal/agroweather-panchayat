# Forecast-time input options

**Date:** 2026-09-08 · Companion to
[OBSERVATIONAL_DATA_AUDIT.md](OBSERVATIONAL_DATA_AUDIT.md)

The question here is narrow and the brief is right that it is critical:

> **Would this information actually exist at the moment a panchayat forecast is generated?**

---

## 1. A structural problem in the current setup

Before listing sources, the honest observation this section forced:

**The existing experiment is not a forecast.** It maps **JJAS rainfall → annual rainfall of
the same year**. JJAS is roughly 75–90% of the annual total over most of India. Relative to
the annual total it is **class 6, target-derived**: it is a large part of the answer.

So the current architecture is a *within-year decomposition*, not a prospective prediction.
Every skill number in the project so far — including the frozen baseline — is conditional on
knowing the monsoon that is being predicted. That does not invalidate the coarse-to-fine
research question, which was always about *spatial* downscaling rather than temporal
forecasting. But it means **no result so far demonstrates forecasting ability of any kind**,
and the claim must never be made.

A genuine forecast needs inputs from classes 1–5 only. That is what this document is for.

---

## 2. Temporal causality classification

| Class | Meaning | Usable as forecast input? |
|---|---|---|
| 1 | STATIC | Yes |
| 2 | HISTORICAL | Yes |
| 3 | CURRENT OBSERVATION | Yes |
| 4 | ANALYSIS | Yes if latency < lead time; here, training only |
| 5 | FORECAST | Yes |
| 6 | POST-EVENT / TARGET-DERIVED | **No** |

| Source / variable | Class | At forecast time? |
|---|---|---|
| DEM and terrain derivatives | 1 | Yes |
| Climatological 850 hPa JJAS flow (already tested) | 1 | Yes |
| Panchayat / LGD boundaries | 1 | Yes |
| Prior-year IMD gridded rainfall | 2 | Yes |
| Prior-year KSNDMC / TGDPS gauge records | 2 | Yes |
| Per-cell rainfall climatology | 2 | Yes — **but undefined for an unseen panchayat**, which is the entire problem |
| IMD AWS/ARG current observations | 3 | Yes (credentialed) |
| **IMERG Early (4 h) / Late (14 h)** | 3 | **Yes** |
| GSMaP near-real-time | 3 | Yes |
| Radar reflectivity / QPE | 3 | In principle; not accessible |
| ERA5 / ERA5-Land | 4 | **No** — ~5-day latency. **Training only** |
| IMDAA | 4 | **No** — ends 2020. **Training only** |
| **ECMWF Open Data IFS / AIFS** | **5** | **Yes — verified** |
| IMERG Final | 6 | No — ~3.5 month latency |
| CHIRPS final | 6 | No (prelim is class 3) |
| **IMD 0.25° grid for the target year** | **6** | **No — this is the target** |
| **JJAS rainfall, for predicting the same year's annual total** | **6** | **No — see §1** |

---

## 3. ECMWF Open Data — verified, not assumed

This was checked at the byte level in this audit.

```
GET https://data.ecmwf.int/forecasts/20260906/00z/ifs/0p25/oper/
        20260906000000-24h-oper-fc.grib2
    -> HTTP 206, Content-Range bytes 0-600/145322347, magic b'GRIB'

GET .../20260906000000-24h-oper-fc.index
    -> 184 GRIB messages
```

**No login. No API key. No registration.** Licence **CC-BY-4.0**.

### Variables confirmed present in the 0.25° operational forecast

| Group | Parameters |
|---|---|
| **Precipitation** | `tp` (total precipitation), `tprate`, `sf` (snowfall), `ptype` |
| **Wind, 14 pressure levels** | `u`, `v`, **`w` (vertical velocity)** |
| **Moisture, 14 levels** | **`q` (specific humidity)**, `r` (relative humidity) |
| **Mass / thermal, 14 levels** | `t`, `gh`, `z`, `d` (divergence), `vo` (vorticity) |
| **Column integrals** | **`tcwv`** (total column water vapour), `tcw` |
| **Instability** | **`mucape`** |
| **Surface** | `msl`, `sp`, `2t`, `2d`, `10u`, `10v`, `100u`, `100v`, `skt`, `tcc`, `lsm` |
| **Radiation / flux** | `ssr`, `ssrd`, `str`, `strd`, `ttr`, `ewss`, `nsss` |
| **Soil (4 layers)** | `sot`, `vsw` (volumetric soil water) |
| **Hydrology** | `ro` (runoff) |

Pressure levels present: 1000, 925, **850**, 700, 600, 500, 400, 300, 250, 200, 150, 100,
50, 10 (plus 1, 2, 3, 4 hPa).

Horizon: 3-hourly to 144 h, 6-hourly to 240 h. Latency ~7–9 h after cycle time.
**Archive: a rolling window of a few days.** This is a live feed, not a historical archive —
its score of 0 on historical coverage in the matrix is real and is the reason it cannot
stand alone.

### Why this is a different class of information from anything tested so far

Every covariate tested across three phases was **time-invariant geography** — elevation,
slope, aspect, curvature, upwind rise, land fetch — multiplied by a **1981–2010 mean wind at
2.5° resolution**. The terrain-flow phase demonstrated that this combination reproduces
textbook orography in the climatological mean (windward +65.6 mm vs leeward −64.6 mm;
+211 mm on steep terrain) yet transfers to no unseen region.

One plausible reason, consistent with all the evidence and never testable until now: **the
orographic response is not a fixed coefficient**. It depends on the moisture content, speed
and direction of the air arriving *in that year*. A single global coefficient fitted across
the Western Ghats, the Himalayan front and Meghalaya is an average over incompatible
regimes — which is exactly the failure pattern the diagnostics showed (helps hills −14.95 mm,
hurts mountains +37.99 mm, hurts the SW flow quadrant +65.99 mm).

Time-varying `q`, `w`, `u`, `v` and `tcwv` make the interacting quantity observable rather
than assumed. **This is a genuinely new hypothesis, not a reformulation of the failed one.**

It is offered as a hypothesis, not a claim. It may well fail too, and the terrain phase is a
warning against optimism about physically appealing features.

---

## 4. The training/deployment pairing

ECMWF Open Data cannot train anything — there is no archive. ERA5 cannot deploy — 5-day
latency. Together they form a coherent chain, and this is the key structural point the
scorecard cannot express:

| | Training | Deployment |
|---|---|---|
| Source | **ERA5** | **ECMWF Open Data IFS** |
| Provider | ECMWF | ECMWF |
| Grid | 0.25° | 0.25° |
| Variables | `u`,`v`,`w`,`q`,`t`,`z`, `tcwv`, CAPE | **same names, same levels** |
| Record | **1940–present** | rolling few days |
| Access | CDS API, free registration | anonymous HTTPS |
| Class | 4 (analysis) | 5 (forecast) |

Same modelling system, same grid, same variable definitions. A model trained on ERA5 fields
can be driven by IFS forecast fields with minimal representational mismatch — a well-known
and accepted pattern, though the **analysis-vs-forecast distribution shift is real** and
would need explicit measurement (forecast fields are smoother and less skilful with lead
time; a model trained on analyses will degrade when driven by forecasts, and the degradation
must be quantified rather than hoped away).

Overlap with our 1901–2024 target: **1940–2024, 85 years.** Ample.

**IMDAA (12 km, 1979–2020)** is the finer-resolution alternative for the training half —
genuinely finer than the target grid, resolving orographic circulation ERA5 cannot. Costs:
registration, 42 years, independence B, and **no forecast-time counterpart** — nothing
publicly available produces 12 km forecast fields over India, so a model trained on IMDAA
could not be deployed. It is a research instrument for understanding, not a deployment path.

---

## 5. What is not usable, and why

- **IMD / NCMRWF operational NWP.** Products are published as images and bulletins. No open
  gridded archive, no public API found. Inaccessible.
- **IMD API rainfall forecasts.** Already established in
  [IMD_API_MATRIX.md](IMD_API_MATRIX.md): categorical, not quantitative, and no historical
  access — so they cannot be calibrated against anything.
- **ERA5-Land.** Class 4 and adds no precipitation information over ERA5. Its soil-moisture
  and land-surface fields at 9 km are genuinely useful, and only for those.
- **Per-cell rainfall climatology.** Class 2 and available in principle — but it is precisely
  the identity feature that has been excluded throughout, and it is undefined for the unseen
  panchayats that are the objective. Its ~59.4% recovery of within-cell variance is the
  measured ceiling for a location that *has* a record; it is not available for one that
  does not.

---

## 6. Summary

| Rank | Source | Role | Class | Access | Status |
|---|---|---|---|---|---|
| 1 | **ECMWF Open Data IFS/AIFS** | Deployment-time atmospheric state | **5** | Anonymous, CC-BY-4.0 | **Verified working** |
| 2 | **ERA5** | Training-time atmospheric state | 4 | Free registration, CDS API | Reachable |
| 3 | **IMERG Early/Late** | Fine-scale near-real-time precipitation | 3 | Free Earthdata login | Reachable |
| 4 | IMDAA | Fine-scale training-time atmosphere | 4 | Registration | Reachable, no deployment path |
| 5 | GSMaP standard | Independent satellite cross-check | 3 | Registration | Reachable |
| — | IMD AWS/ARG | Current observations | 3 | Credentialed; no rainfall in public API | Blocked |
| — | Radar | Fine-scale precipitation structure | 3 | No public archive | Blocked |

**A genuine forecast-time input chain exists, is fully open, and was verified in this
audit.** What does not yet exist is evidence that it carries fine-scale information — and
that cannot be settled without the observed fine-scale target identified in
[FINE_SCALE_VALIDATION_OPTIONS.md](FINE_SCALE_VALIDATION_OPTIONS.md).

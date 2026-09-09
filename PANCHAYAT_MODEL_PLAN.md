# Panchayat model plan

**Date:** 2026-09-07 · **Prerequisite reading:** `PANCHAYAT_READINESS_AUDIT.md`

Verdict from the audit: **NO — BLOCKED BY DATA**, primarily by the absence of
panchayat-resolution rainfall ground truth. This document sets out what to build anyway,
in what order, and what each stage is allowed to claim.

**The existing 36-subdivision system is a frozen, validated baseline. Nothing here
modifies it.** All new work lands in a separate versioned module.

---

## 1. Versioned evolution

```
v1  36-subdivision annual model         FROZEN — 86.8099 / 123.9227 / 199.6597
      |                                 (train_model.py, model_artifacts.npz, index.html)
      v
v2  0.25 deg gridded daily model        BUILDABLE NOW, no credentials      <-- start here
      |                                 ~4,600 cells, real within-region variation
      v
v3  panchayat attribution layer         BUILDABLE after v2 + boundaries
      |                                 attribution, explicitly NOT prediction
      v
v4  live district forecast              BLOCKED on IMD credentials
      |
      v
v5  genuine panchayat prediction        BLOCKED on ground truth that does not exist
```

`v1` files stay untouched. `v2` gets its own directory, its own artifacts, its own
`model_version` string. No shared mutable state.

---

## 2. Stage A — the 0.25° gridded model (**do this first**)

**Not blocked by anything.** The IMD gridded dataset (1901-2024, daily, free) turns 36
units into ~4,600, with ~55 panchayats per cell instead of ~7,093.

Why this stage is the one that matters: it is the first time this project will have
**real observed variation inside a coarse unit**. Every structural question raised by the
earlier work — can the residual escape the coarse range, does a covariate transfer to
unseen geography — becomes answerable against real targets instead of against lat/lon.

Steps:

1. Download IMD 0.25° NetCDF; record URL, licence and date in `DATA_SOURCES.md`.
2. Read, land-mask, handle no-data sentinels, QC against the existing subdivision CSV —
   aggregating grid cells to subdivisions should approximately reproduce it. **If it
   does not, stop and find out why before modelling.**
3. Define the coarse unit (subdivision or ~1° block) and the fine unit (0.25° cell).
4. Fit `coarse + residual` exactly as in `train_model.py`'s `ResidualDownscaler`, now
   with genuinely varying targets within each coarse unit.
5. Validate per §5. Report honestly whether the residual beats the coarse baseline.

**Deliverable claim:** *"25 km gridded daily rainfall model, validated by spatial
holdout."* Nothing about panchayats.

---

## 3. Stage B — panchayat geometry and identity

Independent of Stage A; can run in parallel.

1. Pull LGD: GP codes, hierarchy, GP-village mapping.
2. Obtain village polygons (DataMeet / Bhuvan — see `DATA_SOURCES.md` §5).
3. Dissolve villages into GPs on the LGD mapping.
4. **Measure and publish coverage per state.** Report GPs with no geometry as a count,
   never fill them in.
5. Compute centroids, areas, and a simplified geometry for rendering.

**Stable IDs:** every panchayat is keyed by **LGD code**. Names are display-only. Two
`Rampur` panchayats in different districts must never collide.

---

## 4. Stage C — attribution, explicitly not prediction

Once Stage A and B exist, a panchayat can be shown the 25 km grid value covering it.

**This is attribution, and the UI must say so in those words.** The label is *"25 km grid
cell value covering this panchayat"* — never *"predicted rainfall for this panchayat"*.
Two adjacent panchayats in the same cell will show the same number, and the interface
must make that visible rather than disguise it, because it is the honest signature of the
underlying resolution.

Where no geometry or no model output exists:

> **PANCHAYAT PREDICTION DATA UNAVAILABLE** — with the reason.

Per §32 of the brief, a truthful unavailable state beats fabricated precision.

---

## 5. Validation — non-negotiable

The lat/lon residual failure is the template for what to avoid: permutation p = 0.9633
(scrambled beat real) and +119.03 mm worse on unseen subdivisions, while looking fine on
a random split.

Every candidate covariate must pass **all** of:

1. **Permutation test** — real covariate vs. scrambled, scored on **held-out MAE**, never
   on residual spread. A badly-fit model inflates residual std, which makes that
   statistic uninterpretable; this mistake was already made once and corrected.
2. **Leave-unit-out** — hold out entire grid cells / panchayats, never random rows.
3. **Spatial holdout** — hold out whole geographic regions, so neighbouring cells cannot
   leak. Random splits over a spatially autocorrelated field are close to meaningless.
4. **Beat the coarse baseline** — the honest baseline is handing the coarse value down
   unchanged. A downscaler that cannot beat it has not earned its place.

**Rejected as evidence:** coefficient significance, training MAE improvement, random-split
improvement, bootstrap intervals excluding zero. Each of these passed for lat/lon, which
was memorising node identity.

**The node-identity trap at scale.** With 255,335 units, any covariate that effectively
encodes *which* unit this is will fit beautifully and transfer not at all. The test is
whether a covariate describes what a place is *like* (elevation, slope, distance to
coast, climatology) rather than *where it is*. Distance-to-coast transfers; a coordinate
pair does not.

---

## 6. Covariates — candidates and their status

| Covariate | Available? | Transferable? | Status |
|---|---|---|---|
| Elevation (mean) | yes, not acquired | plausible | **must pass §5 first** |
| Elevation std / slope within unit | derivable from DEM | plausible, physically motivated | test |
| Distance from coast | derivable from geometry | yes — physical, not identity | strong candidate |
| Rainfall climatology (long-term mean at the unit) | yes, from the gridded dataset | **partly identity-like** | powerful but treat with suspicion; it is close to "which cell is this" |
| Latitude / longitude | yes | **NO — proven to memorise** | **do not use** |
| Temperature / humidity / wind | credentialled or reanalysis | yes | later |
| Day of year / season | trivial | yes | cheap, include |

**Rule from §9 of the brief, restated:** do not add a covariate because it improves
training MAE. Add it only if it survives §5.

The climatology row deserves the flag it has. In the earlier experiment a climatology
covariate gave −59.4% error but required per-node history — which is very close to
memorising the node. At panchayat scale that becomes a per-panchayat intercept by another
name. It must face the leave-unit-out test specifically.

---

## 7. Forecasting — a separate problem the current model cannot touch

**The current model is not a forecaster.** It maps this year's JJAS total to this year's
annual total; the input is only known after the monsoon. There is no forecast pipeline in
this repo.

A real forecast path requires:

```
forecast date -> meteorological inputs valid for that date (IMD 5-day district forecast,
                 or open NWP) -> preprocess -> fine-scale model -> prediction + uncertainty
                 -> API -> frontend
```

The nearest achievable version is: IMD 5-day **district** rainfall forecast (credentialled)
as the coarse component, plus a validated residual. That is a **district-scale forecast**,
and must be labelled as one.

**Do not build a forecast button that re-runs the historical model.** Until a real
forecast pipeline exists, the UI shows **HISTORICAL** only, and the two modes stay
separate as §17 of the brief requires.

---

## 8. Data model

```
Panchayat                        Prediction
├── lgd_code      (PK, stable)   ├── lgd_code | grid_cell_id
├── name                         ├── valid_date
├── state / district / block     ├── horizon_days      (0 = historical)
│   (LGD codes, not names)       ├── kind              HISTORICAL | FORECAST | ATTRIBUTED
├── geometry      (nullable)     ├── predicted_rainfall_mm
├── centroid      (nullable)     ├── lower_bound / upper_bound
├── geometry_source              ├── uncertainty_sigma
└── covariates                   ├── source_resolution  "0.25deg" | "district"
                                 ├── model_version
                                 ├── data_version
                                 └── generated_at
```

`geometry` is nullable **on purpose** — a panchayat with no boundary is a fact to display,
not a row to invent. `kind` and `source_resolution` are mandatory: they are what stop an
attributed grid value from being read as a panchayat prediction.

**Observations are stored in a separate table from predictions.** They are never merged,
never backfilled from each other.

---

## 9. Backend and API

```
Browser  ->  API  ->  prediction service  ->  model artifacts
                                          ->  feature store
                                          ->  IMD API (credentials server-side only)
```

Credentials live in `.env`, server-side, never in a browser payload. `.env` is git-ignored;
`.env.example` carries placeholder names only.

Contract — **only endpoints the data can actually support**:

| Endpoint | Status |
|---|---|
| `GET /api/panchayats?q=&state=&district=` | after Stage B |
| `GET /api/panchayats/:lgd_code` | after Stage B |
| `GET /api/panchayats/:lgd_code/attribution?date=` | after Stage C — returns `kind: ATTRIBUTED`, `source_resolution: "0.25deg"` |
| `GET /api/grid/:cell_id/history` | after Stage A |
| `GET /api/panchayats/:lgd_code/prediction` | **PLACEHOLDER — 501 Not Implemented**, body explains that GP-scale prediction is unvalidated |
| `GET /api/forecast?date=` | **PLACEHOLDER — 501**, requires credentials and a forecast pipeline |

The two placeholders return an honest 501 with a reason. They are not stubbed with
interpolated numbers.

Every response carries `model_version`, `data_version`, `generated_at`, `source_resolution`.
A prediction whose model version is unknown is not served.

---

## 10. Frontend

Not started, and deliberately so — §34 of the brief puts the audit first.

When it starts, it evolves toward a GIS-style map: India -> state -> district -> block ->
panchayat, with LOD so only the level in view is loaded; search by name resolving to LGD
code; a bottom sheet on mobile rather than a full-screen inspector; a documented
meteorological rainfall ramp in mm; and uncertainty shown with every value.

The existing `index.html` stays as the v1 scientific inspector.

Carried forward from the v1 work, because they were earned the hard way: runtime payload
validation with negative tests, `textContent` at the DOM boundary, no `eval`, a visible
data-integrity failure state, and encodings that disclose their own transform.

---

## 11. Immediate next actions

| # | Action | Blocked? |
|---|---|---|
| 1 | Download IMD 0.25° gridded rainfall; record provenance | **no** |
| 2 | QC it against the existing subdivision CSV | no |
| 3 | Fit `coarse + residual` on ~4,600 cells; validate per §5 | no |
| 4 | Pull LGD codes and hierarchy | no |
| 5 | Derive GP geometry from village polygons; **measure coverage per state** | no |
| 6 | Acquire a DEM; test elevation per §5 | no |
| 7 | Register for IMD API credentials | needs your decision |
| 8 | Correct `imd_endpoints.py` to the real `/api/v1/` paths | needs a key to verify |
| 9 | Panchayat frontend | after 1-5 |

**Item 1 is the highest-value action available and needs nothing from you.**
Item 7 needs your decision; the credential request is in `IMD_DATA_ACCESS.md` §15.

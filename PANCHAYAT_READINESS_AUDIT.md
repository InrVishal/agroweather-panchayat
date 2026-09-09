# Panchayat readiness audit

**Date:** 2026-09-07 · **Scope:** what exists, what is missing, and whether genuine
panchayat-level rainfall prediction is currently possible.
**Companion documents:** `IMD_DATA_ACCESS.md` · `DATA_SOURCES.md` · `PANCHAYAT_MODEL_PLAN.md`

No new model was trained and no ML file was modified for this audit. Baseline metrics
remain **86.8099 / 123.9227 / 199.6597**.

---

## 1. The answer first

# NO — BLOCKED BY DATA

**And the blocker is not the IMD API key.**

An IMD API key is genuinely required for live/forecast work (see `IMD_DATA_ACCESS.md`
§2-5 — confirmed by probe, `{"error":"API key missing"}` on all 8 endpoints tested).
But obtaining that key would **not** make panchayat-level prediction possible.

The real blocker is that **no panchayat-resolution rainfall ground truth exists** — not
in this repo, not in IMD's API, and not in any public dataset I could identify. Without
targets at panchayat scale there is nothing to fit against, nothing to validate against,
and no way to tell a good panchayat prediction from a fabricated one.

This is the same wall the earlier resolution test hit, at a finer scale. It is stated
here plainly rather than softened, and it is stated *before* the detail, so it cannot be
missed.

---

## 2. What already exists

### Data

| Asset | What it actually is | Resolution |
|---|---|---|
| `data/rainfall_1901_2017.csv` | 4,187 rows: 36 named subdivisions x 117 years, monthly + seasonal + annual mm, with one lat/lon per subdivision | **36 subdivisions**, annual/monthly |
| `model_artifacts.npz` | fitted model, 26 KB | 36 nodes |

`data/` contains **exactly one file**. There is **no shapefile, no DEM, no `.tif`, no
station data, no district data, no panchayat data**. The `data/block_shapefile/` path
referenced in an earlier brief **does not exist and never did** — that is already
recorded in `resolution_test_findings.md`.

### The model, stated precisely

Read directly from `model_artifacts.npz`:

- `feature_name = ['monsoon_sum_JJAS_mm']` — **one** input feature
- `target_name  = ['annual_rainfall_mm']`
- `gat_n_features = 1`, `mdn_k = 2`, 36 nodes, 74 train / 19 test years

**This is not a forecasting model.** It predicts a year's *annual* rainfall from that
*same year's* June-September total. JJAS is roughly 75-90% of the annual total, so the
task is close to an accounting identity, which is why MAE 86.8 mm beats the 199.7 mm
baseline. The input is only knowable *after* the monsoon has happened.

Consequences, both important:

1. **There is currently no forecast pipeline of any kind.** Section 18 of the brief asks
   how future prediction will work; the honest answer is that nothing in this repo does
   it today, and the "forecast" would have to be built from scratch on different inputs.
2. **A "forecast" button on the current model would be meaningless**, exactly as §18
   warns. It would ask the user for a future year and require the answer as input.

### Code

| File | State |
|---|---|
| `train_model.py` | Ridge + NumPy GAT + MDN. **Frozen.** Contains the unused `ResidualDownscaler` |
| `resolution_test.py`, `residual_test.py` | validation experiments. **Frozen** |
| `build_frontend.py`, `frontend_template.html`, `index.html` | validated 36-node 3D frontend |
| `imd_gateway.py`, `imd_endpoints.py`, `run_live.py`, `pipeline.py`, `model_live.py` | live-pipeline **scaffold**, district/station shaped, non-functional: endpoint paths are wrong (see `IMD_DATA_ACCESS.md` §17) and no key exists |
| `provenance.py` | origin ledger — LIVE-API / CACHED / HISTORICAL / DERIVED / FIXTURE. **Reusable and worth keeping** |
| `fixtures.py` | synthetic records, explicitly tagged so they can never be mistaken for real data |
| `advisory.py` | IMD rainfall categories + advisory rules. Uses IMD's published 24-h classes |

The existing scaffold is honest but aimed at **districts and stations**, not panchayats,
and it is blocked on credentials.

### Established findings that constrain everything below

From `resolution_test_findings.md` and `residual_architecture_findings.md`:

- The GAT is a **convex-combination smoother**: attention rows are non-negative and sum
  to 1, so its output cannot leave the neighbour range and spatial variance can only
  shrink (926.5 -> 547.6 mm against a target of 916.2 mm). Fitted self-attention is
  **99.99%**; its total contribution never exceeds **1.47 mm**.
- Identity attention is **architectural**, not a resolution or optimiser artifact.
- The additive residual **fixes the structural flaw** (13.3% of predictions escape the
  coarse range; within-unit std 0 -> 141.1).
- But a **lat/lon residual is indistinguishable from memorising node identity**:
  permutation p = **0.9633** (scrambled coordinates scored *better*), and it made unseen
  subdivisions worse by **+119.03 mm**, improving only 1 of 6 folds.

**The lesson that governs the panchayat design:** a covariate that identifies *where* a
unit is, rather than describing *what it is like*, will memorise and will not transfer.
With 255,335 panchayats this failure mode gets much easier to hit and much harder to see.

---

## 3. The resolution ladder — stated so it cannot be blurred

# 36 IMD subdivisions ≠ Indian panchayats.

| Level | Count | Mean area | Panchayats per unit |
|---|---|---|---|
| IMD subdivision (**what we model today**) | 36 | 91,313 km² | **~7,093** |
| District | ~780 | 4,214 km² | ~327 |
| **Gram panchayat (the target)** | **255,335** | **12.9 km²** (~3.6 km across) | 1 |

Derived from India's land area of 3,287,263 km² and the LGD count of 255,335 gram
panchayats (June 2025).

**Each of the 36 nodes in the current frontend stands for roughly seven thousand
panchayats.** Going from 36 units to 255,335 is a **7,093x** increase in spatial
resolution. Interpolating the current model across that gap and labelling the result
"panchayat rainfall" would be fabrication, which is exactly what §32 of the brief
forbids.

---

## 4. What is missing

### 4.1 Panchayat boundaries — **partially blocked, and harder than it looks**

The critical fact: **a gram panchayat is legally defined as a list of revenue villages,
not as a polygon.** As NRSC/SISDP work states, a data gap exists in clearly defined GP
territorial boundaries, and GP boundaries must be *derived* from cadastral village maps
held by state revenue authorities.

So there is no single authoritative national "panchayat.shp" to download.

What does exist:

- **LGD (Local Government Directory, Ministry of Panchayati Raj)** — the authoritative
  **identifier** source: unique LGD codes for every GP, plus the state -> district ->
  block -> GP hierarchy and **GP-to-village mapping**. This solves §7 of the brief:
  **use LGD codes as stable IDs, never names.**
- **Village polygons** (Census 2011 lineage, via the DataMeet Indian Village Boundaries
  project and derivatives) — community-maintained, coverage and quality vary by state.
- **Bhuvan Panchayat / SISDP (NRSC)** — GP-level thematic data and 1:10,000 mapping;
  bulk boundary download terms need checking per layer.

**Feasible path:** dissolve village polygons into GPs using the LGD GP-village mapping.
**Expected outcome: partial national coverage with state-by-state quality variation.**
That must be measured and disclosed per state, not assumed.

### 4.2 Panchayat rainfall ground truth — **the hard blocker**

This does not exist. Best available observational targets:

| Source | Resolution | Panchayats per cell | Notes |
|---|---|---|---|
| Current CSV | 36 subdivisions | ~7,093 | what we use now |
| IMD gridded 0.25° (1901-2024) | 27.6 x 25.8 km | **~55** | gauge-based, free, the best *official* option |
| GPM IMERG 0.1° | 11.1 x 10.3 km | ~8.9 | satellite |
| CHIRPS 0.05° | 5.5 x 5.2 km | **~2.2** | satellite IR + stations |
| IMD AWS/ARG | point | 1 station / ~107 GPs | true point truth, sparse, credentialled |

Read the third column carefully. **Even CHIRPS, the finest public gridded product, still
puts about two panchayats in every cell** — those panchayats share one identical value.
That is precisely the degenerate case the resolution test was required to check for: if
targets within a unit are identical, a "downscaling" model that appears to succeed has
learned nothing.

And CHIRPS at 0.05° is *interpolated from infrared and sparse gauges*; its effective
information content is coarser than its grid spacing. A 5 km pixel is not a 5 km
measurement.

**Conclusion: there is no dataset — public, official, or purchasable that I could
identify — providing rainfall observations at gram-panchayat resolution across India.**

### 4.3 Everything else

| Requirement | Status |
|---|---|
| Panchayat centroids | derivable once geometry exists |
| Covariates that vary within a coarse cell | **missing** — the repo has only lat/lon, already proven to memorise |
| Elevation / DEM | **not acquired.** Obtainable: Copernicus GLO-30, SRTM, NASADEM, CartoDEM. Never validated here |
| Temperature / humidity / wind / pressure | not present; available at station level via IMD API, gridded via ERA5 / IMDAA |
| Temporal features | trivially derivable |
| Forecast inputs | **none.** Requires IMD 5-day district forecast (credentialled) or an open NWP source |
| Validation targets at GP scale | **do not exist** — §4.2 |
| Uncertainty estimation | MDN machinery exists and is reusable |
| Spatial generalisation | method exists (leave-unit-out, spatial CV) and has already **failed once** for lat/lon |

---

## 5. What could honestly be built now, without any credential

This is the constructive half, and it is a real improvement rather than a consolation.

**The IMD 0.25° gauge-based gridded rainfall dataset (1901-2024) is publicly
downloadable without a key**, in NetCDF or binary, from IMD Pune.

That single dataset would move the model from **36 units to roughly 4,600 land grid
cells** — about **128x** more spatial units — with:

- real observed targets at every cell, not interpolated ones;
- a genuine within-coarse-unit signal, so the residual architecture can finally be
  tested against something real instead of against lat/lon;
- 124 years of record, and daily resolution rather than annual;
- honest validation by spatial holdout of whole regions.

**This is the highest-value next step, it is free, and it is not blocked on anything.**
It does not reach panchayat scale — ~55 panchayats still share each cell — but it is a
real, validatable, defensible advance, and it is the necessary foundation for any
finer-scale work.

---

## 6. What must never be built

Per §32 of the brief, and consistent with everything above:

- Do **not** interpolate the 36 subdivision predictions to 255,335 panchayats and label
  the output panchayat rainfall.
- Do **not** display `Rainfall: 843 mm` for a panchayat the model cannot legitimately
  predict. Show **PANCHAYAT PREDICTION DATA UNAVAILABLE** with the reason.
- Do **not** fabricate elevation, terrain, or DEM values.
- Do **not** add a forecast mode that re-runs the historical model — the current model
  requires the same year's monsoon total as its input and cannot forecast anything.

---

## 7. Verdict

# NO — BLOCKED BY DATA

**Primary blocker — no panchayat-resolution rainfall ground truth exists.** Nothing in
this repository, in IMD's API, or in any public dataset identified provides rainfall
observations at gram-panchayat scale. Best public gridded product still averages ~2.2
panchayats per cell, and the best *official* gauge-based one ~55. Without targets at
panchayat scale, a panchayat model cannot be fitted, cannot be validated, and cannot be
distinguished from a fabrication. **An API key does not fix this.**

**Secondary blocker — credentials.** An IMD API key plus account credentials are
required for any live or forecast integration (`IMD_DATA_ACCESS.md` §15). This blocks
*district-level* live forecasting only.

**Third blocker — boundaries.** No authoritative national GP polygon set exists; GP
geometry must be derived from village cadastre via LGD mapping, with coverage that will
be partial and state-dependent.

**What is not blocked:** a 0.25° / ~25 km gridded model over ~4,600 cells from free IMD
data, with honest spatial validation. That is a real 128x resolution improvement and it
can start immediately.

**Why not "PARTIALLY — HISTORICAL ONLY":** that verdict would imply we can produce
historical panchayat rainfall. We cannot. No historical GP-level rainfall record exists
either. The limitation is spatial, not temporal, so it is not repaired by restricting
ourselves to the past.

---

## Sources

- [IMD API reference](https://api.imd.gov.in/public/api_reference.html) · [terms](https://api.imd.gov.in/public/terms.php)
- [IMD Pune — gridded rainfall 0.25° NetCDF, 1901-2024](https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html)
- [Local Government Directory (LGD)](https://lgdirectory.gov.in/) · [LGD on data.gov.in](https://www.data.gov.in/catalog/local-government-directory-lgd)
- [Bhuvan Panchayat / SISDP (NRSC)](https://bhuvan-panchayat3.nrsc.gov.in/)
- [DataMeet — Indian Village Boundaries](https://projects.datameet.org/indian_village_boundaries/reference/)
- [CHIRPS v3 (Climate Hazards Center)](https://www.chc.ucsb.edu/data) · [CHIRPS overview](https://climatedataguide.ucar.edu/climate-data/chirps-climate-hazards-infrared-precipitation-station-data-version-2)
- [GPM IMERG L3 daily 0.1°](https://data.ucar.edu/dataset/gpm-imerg-final-precipitation-l3-1-day-0-1-degree-x-0-1-degree-v07)
- [Down To Earth — IMD AWS/ARG portal closure](https://www.downtoearth.org.in/climate-change/imd-locking-up-its-awsarg-data-portal-hampers-public-weather-alerts-experts)
- [Generation of improved gram panchayat boundary maps using village cadastre & HRSI](https://www.researchgate.net/publication/331062602_GENERATION_OF_IMPROVED_GRAM_PANCHAYAT_BOUNDARY_MAPS_USING_VILLAGE_CADASTRE_HRSI_A_CASE_STUDY)

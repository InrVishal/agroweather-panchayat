# Karnataka observed-target experiment — plan and reuse audit

**Date:** 2026-09-08 · Written **before** results were seen.
Purpose: record what exists, what is reused, what is missing, and what the
limitations will be regardless of outcome.

---

## 1. The question

Three phases of covariate work failed against the IMD 0.25° gridded target.
[OBSERVATIONAL_DATA_AUDIT.md](OBSERVATIONAL_DATA_AUDIT.md) §0 established that this
target is Shepard inverse-distance interpolation from **at most 4 gauges within 1.5°
(167 km)**, over a network averaging ~2,600 stations/year, so ~59% of cells contain no
gauge at all in a given year.

> **Did the previous failure come from the physics, or from the way the target was
> constructed?**

The experiment re-runs the **same hypothesis, same features, same estimator** against real
gauge observations. Nothing is added. If the physics now transfers, the earlier failure was
an artifact of the target. If it still fails, the physics genuinely does not carry
transferable fine-scale information.

---

## 2. Frozen — inspected, not modified

| File | MD5 |
|---|---|
| `train_model.py` | `5774861ac470b459bfd3880fc9b2f3f6` |
| `residual_test.py` | `59eb12d6a631b085ad766a2140a90a6d` |
| `resolution_test.py` | `e08da8104cb96ec5ff13f95f6541e46e` |
| `model_artifacts.npz` | `29908e0aa7242af58109e5e1489acdad` |
| `index.html` | `a363da069c828a7b8fe32f0fa871c755` |
| `frontend_template.html` | `c3af607f8712dadc5d76b5b8c9862b90` |
| `frontend_smoke.js` | `7ad0f10785885b1224323e880811aebe` |
| `frontend_browser_check.js` | `00cf2529f399e873eb53ed77b95a0c43` |
| `GRID_RESIDUAL_TEST.py` | `034fb0e341687f300920ad01a5b9e255` |
| `TERRAIN_FLOW_TEST.py` | `e9f3b969ae899f4c2c283f6913b19bbd` |

Baseline metrics remain **86.8099 / 123.9227 / 199.6597**.

---

## 3. Reused by import, not copied

`KARNATAKA_OBSERVED_TARGET_TEST.py` imports `GRID_RESIDUAL_TEST as G` and
`TERRAIN_FLOW_TEST as T`:

| Reused | Why not rewritten |
|---|---|
| `G.ridge_fit` | identical estimator — standardised Ridge, unpenalised intercept |
| `G.covariate_block` | identical design matrix, including the coarse-level interaction |
| `G.SEED` (`20260907`) | identical seed |
| `T.TERRAIN_COVS`, `T.FLOW_COVS` | **the exact feature list that failed**, unchanged |
| `T.BANNED` | identical leakage guard, extended with the new station fields |
| `T.build_fields` | **identical terrain-flow formulas** |

`prepare_ksndmc.py` reuses `prepare_dem.py`'s OPeNDAP routine and its axis-verification
discipline, and reuses `data/imd_grid/imd_grid_flow.npz` (NCEP/NCAR 850 hPa JJAS
climatology) rather than re-acquiring wind.

**Nothing in `GRID_RESIDUAL_TEST.py` or `TERRAIN_FLOW_TEST.py` was edited.**

---

## 4. What is available

| Asset | Status |
|---|---|
| KSNDMC station **locations** | Held — 5,929 coordinates, public domain, verified in the audit |
| KSNDMC station **rainfall** | **Found during this phase** — annual totals, 5,266 stations, **2023 only**, public domain, direct download |
| IMD 0.25° grid | Held, 1901–2024; 2023 present with 365 valid days |
| Monsoon flow field | Held |
| DEM at 0.25° | Held — **but unusable here, see §5** |

The audit concluded a written request to KSNDMC was the critical path. That turned out to
be only partly true: a **public-domain station-level file was located on the Open City data
portal** and required no request. It is one year, not twelve.

---

## 5. One thing had to be acquired, and why it was mandatory

The previous experiment computed terrain features **on the 0.25° grid**. Sampling those at
station locations would give every station inside a cell **identical covariates** — the
model would predict one value per cell and be algebraically identical to the coarse-only
baseline. It could not express within-cell variation at all.

So terrain must be resolved *below* the cell. Acquired: **ETOPO 2022 30 arc-second**
(~900 m) for a Karnataka window (10–20 °N, 68–79.5 °E), same source and same OPeNDAP route
as `prepare_dem.py`, 1,656,000 points.

**The formulas are unchanged. Only the grid they are evaluated on is finer.** This is not a
new covariate and not a redesign; without it the experiment cannot be run at all.

The window extends far west of Karnataka so that `land_fetch`, measured upwind along the
westerly monsoon flow, reaches the Arabian Sea rather than an artificial window edge.

---

## 6. What is missing — stated before results

These limits hold whatever the outcome, and none can be fixed with the data available.

1. **One year (2023).** KSNDMC publishes station-level data for 2023 alone; 2020–2022 and
   2024–2025 are district/taluk/hobli aggregates, and the annual-report PDFs were checked
   and contain no station tables. So: no temporal holdout, and no averaging over years to
   separate the persistent orographic signal from one year's weather noise. This
   **reduces statistical power against the hypothesis** — a real but modest terrain effect
   could be buried in single-year variability.
2. **2023 was a monsoon-deficient year in Karnataka.** Orographic contrasts may be weaker
   or differently distributed than in a normal year.
3. **Annual totals only.** JJAS cannot be separated, so Phase 3's JJAS quantity is
   unavailable.
4. **Name-based join.** The rainfall CSV carries district/taluk/station *names*; the
   location KML carries names and stable KGIS codes but no district. There is no shared
   stable key, so the join is on normalised name and is **lossy** — see
   [KSNDMC_QC.md](KSNDMC_QC.md).
5. **Karnataka only.** Any result is demonstrated in Karnataka, not in India.
6. **Station overlap with IMD's gridding archive is untested** and cannot be resolved from
   published documentation. Quantified as far as possible in Phase 11.
7. **Gauge status unknown.** KSNDMC did not supply commissioning/decommissioning dates, and
   ~54% of the network was reported defunct in 2025. Partial-year reporting must be
   inferred from the values themselves, which is inference, not fact.

---

## 7. Predeclared design

- **Target:** each station's observed annual rainfall. Stations are **never** aggregated
  into an "observed grid" — that would recreate the interpolation being tested against.
- **Models:** A0 raw coarse · A1 coarse + fitted offset · A2 coarse linearly recalibrated ·
  B + terrain · C + terrain×flow · D + both · E IDW from training gauges.
- **Baselines A1/A2 are mandatory.** The IMD cell value may be systematically offset from
  gauge readings; a model that merely absorbs that offset in its intercept would beat the
  raw baseline while containing no spatial information. A2 is the fair reference and makes
  the test **harder**.
- **Validation:** 0.5° spatial block CV (5 folds), leave-cell-out, leave-region-out
  (Ghats+coast vs interior), permutation (40 station-level scrambles), IDW comparison.
  Repeated at 0.25° and 1.0° block sizes as a replication check.
- **Banned:** latitude, longitude, station ID, station history, station climatology, any
  target-derived feature, administrative IDs. Enforced in code — the script raises.
- **No tuning against held-out blocks. No feature selection after seeing results. No
  per-region models.**

## 8. Predeclared acceptance criteria

A PASS requires **all** of: (1) beats coarse-only on spatially held-out stations;
(2) survives geographic block holdout; (3) survives permutation; (4) not carried by one
small region or a few stations; (5) no location identity; (6) adds information beyond IDW;
(7) physically interpretable. A tiny improvement is not a breakthrough.

**This is HISTORICAL SPATIAL GENERALISATION, not forecasting.**

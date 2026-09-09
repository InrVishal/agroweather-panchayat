# Terrain-flow experiment — reuse audit

**Date:** 2026-09-07 · Written **before** the experiment was run.
Purpose: record exactly what existing infrastructure is reused, what is new, and what
is deliberately not touched.

---

## 1. Frozen — inspected, not modified

Hashes recorded at the start of this phase and re-verified at the end:

| File | MD5 |
|---|---|
| `train_model.py` | `5774861ac470b459bfd3880fc9b2f3f6` |
| `residual_test.py` | `59eb12d6a631b085ad766a2140a90a6d` |
| `resolution_test.py` | `e08da8104cb96ec5ff13f95f6541e46e` |
| `model_artifacts.npz` | `29908e0aa7242af58109e5e1489acdad` |
| `index.html` | `a363da069c828a7b8fe32f0fa871c755` |
| `frontend_template.html` | `c3af607f8712dadc5d76b5b8c9862b90` |

Also untouched: `frontend_smoke.js`, `frontend_browser_check.js`, `build_frontend.py`,
`imd_endpoints.py`, `imd_gateway.py`, `pipeline.py`, `model_live.py`, `advisory.py`.
Baseline metrics remain **86.8099 / 123.9227 / 199.6597**.

---

## 2. Data reused — no re-acquisition

| Asset | Contents | Reused as |
|---|---|---|
| `data/imd_grid/imd_grid_annual.npz` (4.6 MB) | `lat(129)`, `lon(135)`, `years(124)`, `annual_sum`, `jjas_sum`, `annual_valid`, `jjas_valid`, `days_in_year` | rainfall target and coarse aggregation |
| `data/imd_grid/imd_grid_dem.npz` (224 KB) | `elev_mean`, `elev_std`, `elev_min`, `elev_max`, `elev_relief`, `land_frac` per 0.25° cell | terrain covariates and the elevation field that all gradients are computed from |
| `data/imd_grid/checksums.json` | 124 per-file SHA-256, download timestamp | provenance |
| `data/imd_grid/dem_provenance.json` | ETOPO 2022 window, SHA-256, datum | provenance |

**No rainfall file was re-downloaded. No DEM was re-downloaded.** The 3.16 GB of raw
NetCDF and the ETOPO subset stay exactly as acquired.

---

## 3. Code reused — imported, not copied

`TERRAIN_FLOW_TEST.py` does `import GRID_RESIDUAL_TEST as G` and calls:

| Reused | What it provides | Why not rewritten |
|---|---|---|
| `G.load(coarse_deg)` | grid load, land mask, **structural-zero exclusion (24 cells)**, coarse-unit assignment, DEM attach | the exclusion rule must be identical or results are not comparable |
| `G.build_table` | flatten to one row per (year, usable cell) | same row population as the previous experiment |
| `G.coarse_centroids`, `G.coarse_aggregate` | coarse-unit means and centroids | identical coarse component |
| `G.ridge_fit` | standardised Ridge, unpenalised intercept | identical estimator |
| `G.idw_interpolate` | IDW baseline (k=6, power=2), same-year coarse sources | the mandatory comparison must be the same baseline |
| `G.metrics` | MAE, RMSE, within-unit std, variance recovery | identical metric definitions |
| `G.temporal_folds`, `G.spatial_unit_folds`, `G.spatial_block_folds` | 24 held-out years; 5-fold leave-coarse-units-out; 5-fold 5° spatial blocks | identical splits |
| `G.run_experiment` | fold-wise fit/predict with the coarse-level interaction | identical architecture |
| `G.permutation_test` | spatial scramble preserving the marginal distribution | identical null |
| `G.fmt`, `G._num`, `G.SEED`, `G.GRID_DIR` | formatting, JSON coercion, seed `20260907` | consistency |

Nothing in `GRID_RESIDUAL_TEST.py` was edited for this phase. The reuse is by import, so
the two experiments cannot silently diverge.

---

## 4. New in this phase

| File | Purpose |
|---|---|
| `prepare_flow.py` | acquires the JJAS monsoon flow climatology (the one genuinely new input) |
| `data/imd_grid/imd_grid_flow.npz` | `flow_u`, `flow_v`, `flow_speed`, `flow_dir_deg` on the 0.25° grid |
| `data/imd_grid/flow_provenance.json` | source, level, months, SHA-256, licence |
| `TERRAIN_FLOW_TEST.py` | terrain-flow feature construction + the experiment |
| `TERRAIN_FLOW_DIAGNOSTICS.py` | physical sanity checks |
| `TERRAIN_FLOW_FEATURES.md` | feature definitions and formulae |
| `TERRAIN_FLOW_RESULTS.md` | measured results |
| `TERRAIN_FLOW_DECISION.md` | verdict |

### The one new dataset

```
Provider   : NOAA PSL / NCEP-NCAR Reanalysis 1
Dataset    : uwnd, vwnd monthly long-term mean 1981-2010, pressure levels
Level      : 850 hPa   (level index 2 -- VERIFIED against the level axis)
Months     : June, July, August, September (JJAS), averaged
Native res : 2.5 deg (144 x 73 global)
Window     : 40.0-5.0 N, 65.0-102.5 E  (axes fetched and checked, not assumed)
Access     : THREDDS OPeNDAP subset, ~4 KB per variable
Units      : m/s
Licence    : U.S. Government work, public domain
SHA-256    : uwnd 007a828793742266... , vwnd 41665beb0ccd1017...
```

**Why this is not target leakage:** it is a reanalysis of *atmospheric circulation*. It
contains no IMD rainfall and no information derived from the target. Using it to orient
terrain is exactly the "external physical source" the brief requires, and is the
alternative to learning a direction from rainfall — which would be identity leakage.

**Sanity check built into acquisition:** the script **hard-fails** unless ≥75% of window
cells have a westerly component at 850 hPa in JJAS. Observed: **81.3%**, speeds
0.1–14.6 m/s, with the expected Somali Jet maximum (~12–15 m/s westerly) over the
Arabian Sea turning southwesterly over the Bay of Bengal. The axis-verification step
exists because of the ETOPO latitude incident in `prepare_dem.py`.

---

## 5. Coarse-unit sizes tested

**0.5°, 1.0°, 2.0°.**

The brief asks for replication at 0.25°, 1° and 2°. A coarse unit of 0.25° is
**degenerate here**: the fine unit *is* the 0.25° cell, so a 0.25° coarse unit contains
exactly one fine cell, within-unit variance is identically zero, and there is nothing for
a residual to predict. **0.5° (4 fine cells per unit) is substituted as the finest
non-degenerate coarse unit** and this is flagged rather than silently reinterpreted.

---

## 6. Leakage guard

Refused in code, not just by intention — `TERRAIN_FLOW_TEST.py` raises if any banned name
reaches the covariate set:

```
lat, lon, dlat, dlon, cell, cid, yidx, year, coarse_lat, coarse_lon,
coarse_y, coarse_jjas, coarse_elev, unit_key, unit_n, y, jjas, dist_edge
```

`dist_edge` is banned specifically because it is isotropic distance-to-domain-edge, which
already failed its permutation test (scrambling it *improved* MAE by 7.2 mm). Its
flow-relative replacement, `land_fetch`, is a different quantity and is tested on its own
merits.

Every covariate is additionally reported with its correlation against latitude, longitude
and coarse-unit rainfall. A physical field is *allowed* to correlate with geography — the
Western Ghats really are in the west — but it must still survive spatial holdout.

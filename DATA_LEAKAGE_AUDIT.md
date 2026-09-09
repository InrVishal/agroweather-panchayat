# Data leakage audit — SIH26074

**Date:** 2026-09-08 · Companion to [VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md)

This project has found **four** real leaks so far, three of them in its own code. Each is
recorded here with what it looked like before it was caught, because the pattern — *a result
that looks good* — is the same every time.

---

## 1. Leaks already found and fixed

### 1.1 Node-identity memorisation (latitude/longitude)
Raw coordinates let the model learn *where* rather than *what a place is like*. Detected by
permutation: scrambling `dlat`/`dlon` **improved** MAE (p = 0.9633).
**Fixed:** coordinates banned as features, enforced in code.

### 1.2 The 2° temporal-holdout illusion
Model D beat the coarse baseline by **7.13 mm** and beat IDW by 8.66 mm — at one coarse-unit
size, under temporal holdout only. Covariates were time-invariant, so a cell appearing in
both train and test allowed something close to a per-cell offset to be fitted.
**Caught by** spatial holdout, where the gain inverted, and by replication at 1° and 0.5°.

### 1.3 IDW self-inclusion under temporal splits — *found in this project's own baseline*
`idw_daily` built its source set from stations present in training rows. Under a **spatial**
split the held-out station is genuinely absent, so no guard was needed. Under a **temporal**
split every station appears in training on other days, so **each test station became its own
zero-distance neighbour**.

It reported **MAE 0.010, correlation 1.000**.

**Fixed** by excluding self-matches **by station index, not by distance** — a distance
threshold fails for co-located gauges. Buggy output preserved as
`atmospheric_run_BUGGY_idw.txt`.

**The lesson that matters:** only the temporal holdout could expose it. Had the number been
merely flattering rather than impossible, it would probably have been believed.

### 1.4 The target itself was an interpolation artifact
The IMD 0.25° grid is Shepard IDW from **≤ 4 gauges within 167 km**, over a network averaging
~2,600 stations/year — so **~59% of cells contain no gauge in a given year**. Much of the
"fine-scale structure" three phases chased was the footprint of *where stations are*.

Evidence: replacing it with real gauges **reversed the sign** of the terrain-vs-coarse
comparison, and the windward−leeward contrast fell from **+130 mm** in the grid to **+19.6 mm**
in the gauges beneath it — the grid exaggerates orography roughly sevenfold.

**Consequence for SIH26074: the IMD 0.25° grid is never a Panchayat target.**

---

## 2. Leak risks specific to this pipeline

### 2.1 Forecast causality — the defining risk

A forecast downscaler is only meaningful if the predictor existed **before** the observation.

| Prohibited | Why |
|---|---|
| Reanalysis (NCEP, ERA5) in a prospective configuration | same-time analysis; would not exist at issuance |
| Any feature dated ≥ `valid_date` | post-event |
| Same-year JJAS rainfall predicting that year's total | JJAS **is** 75–90% of the answer |
| Observation relabelled as a forecast | fabrication |

**Gate:** every row asserts `issue_time < valid_date`. Rows failing are **dropped, never
repaired**.

*Already applied:* the JJAS→annual formulation used in earlier phases is **not** a forecast
and has been labelled as such throughout.

### 2.2 Graph-edge leakage — new, and specific to the GAT

If a held-out node remains in a training node's neighbourhood, message passing carries its
features — and information correlated with its target — into the training loss.

**Requirement:** held-out nodes are **deleted from the graph**, not merely excluded from the
loss. This must be asserted per fold, not assumed.

### 2.3 Graph-position identity — the trap this architecture creates

A GAT can memorise a location through its **neighbourhood signature** without ever seeing an
identifier. A node with a distinctive set of neighbour distances and elevations is
identifiable.

**Control:** permute node features across nodes while keeping the graph fixed. If performance
survives, the model is exploiting position rather than features, and the result is rejected.

### 2.4 Target-derived graph edges

Building edges from rainfall correlation would make the graph a function of the target.
**Edges use geography and administrative membership only** — distance, bearing, elevation
difference, same-block flag. No edge weight is derived from any observation.

### 2.5 Identifiers used as structure, never as features

`station_code`, `gp_code`, `block_code`, `district_code` define the graph, the block
aggregation and the holdout groups. **None is a model input.** Enforced in code, raising on
violation.

### 2.6 Block-forecast circularity

`block_fc_precip` is the mean of the forecast over the block's gauge locations. The target is
one gauge's observation.

**Risk:** if the block aggregation used *observations*, the target would be inside its own
predictor. **It does not** — the aggregation is over **forecast** values only.

**Secondary risk:** with a single-gauge block, the block forecast is that gauge's forecast, so
the residual becomes degenerate. Blocks with fewer than 2 gauges are flagged, and results are
reported with and without them.

### 2.7 Calibration and normalisation leakage
Fitted **inside training folds only**. In the previous phase **74.8%** of an apparent gain was
pure bias correction; fitting that offset on all data would have been leakage on top of an
illusion.

---

## 3. The banned list, enforced in code

```
station_code, gp_code, gp_name, block_code, district_code, taluk,
lat, lon, dlat, dlon, cell id, subdivision id,
per-station rainfall history, per-station climatology,
any target-derived statistic, target-derived edge weights,
any field with timestamp >= valid_date,
IDW output as a target, IMD 0.25 grid as a target,
satellite rainfall as a target, reanalysis precipitation as a target
```

The guard raises `SystemExit`, as in `TERRAIN_FLOW_TEST.py` and
`KARNATAKA_OBSERVED_TARGET_TEST.py`.

---

## 4. Detection, not just prevention

Prevention by intention has failed three times here. Every run must therefore report:

| Check | Rejects |
|---|---|
| Correlation of each feature with lat, lon, and the target | near-coordinate features |
| **Spatial permutation** | no spatial information |
| **Temporal permutation** | no temporal information |
| **Node shuffle** | graph-position identity |
| Per-fold assertion `issue_time < valid_date` | causality violation |
| Per-fold assertion: no held-out node in any training neighbourhood | graph leakage |
| IDW self-exclusion by index | 1.3 recurring |
| **A result that looks too good** | treated as a bug hypothesis first |

That last row is a procedural rule, not a metric. MAE 0.010 with correlation 1.000 was
recognised as impossible; a 5% gain that is merely surprising deserves the same scrutiny
before it is believed.

---

## 5. Statistical significance is not sufficience

In the atmospheric phase, `w_orog_day` and `qflux_orog` reached **p = 0.048** on the temporal
permutation while improving MAE by **0.002 mm/day** — 0.02% of the error, on a target
averaging 8.28 mm/day.

Significant, reproducible, and scientifically meaningless.

**A finding must be both statistically significant and materially large**, and must replicate
across fold seed, spatial regime and lead time.

---

## 6. Current status

| | |
|---|---|
| Known leaks open | **none** |
| Leaks found and fixed | 4 (§1) |
| Guards implemented | banned-feature list, IDW self-exclusion, spatial + temporal permutation |
| Guards **designed but not yet implemented** | graph-edge removal assertion, node-shuffle control, `issue_time < valid_date` gate |

The three unimplemented guards belong to the GAT+MDN pipeline, which is **not built**, because
the real forecast data is not yet acquired. They are prerequisites for the first training
run, not additions afterwards.

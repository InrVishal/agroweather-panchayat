# Coarse → fine downscaling on the real IMD 0.25° grid — findings

**Date:** 2026-09-07 · **Experiment:** `grid-residual-1.0.0`, seed `20260907`
**Data:** IMD 0.25° daily gridded rainfall 1901–2024 (official, 124 files, 3.16 GB,
per-file SHA-256 recorded) + NOAA ETOPO 2022 60″ elevation
**Code:** [GRID_RESIDUAL_TEST.py](GRID_RESIDUAL_TEST.py) · [GRID_RESOLUTION_TEST.py](GRID_RESOLUTION_TEST.py)
**Provenance:** [IMD_GRID_DATASET.md](IMD_GRID_DATASET.md) · **Processing:** [GRID_PROCESSING.md](GRID_PROCESSING.md)

Frozen baseline untouched: **86.8099 / 123.9227 / 199.6597**.

---

# Verdict

# FAIL

**The residual does not demonstrate transferable finer-scale predictive signal.**

The failure is specific and worth stating precisely, because it is not the failure that
was expected:

1. **There is a large, real, persistent fine-scale signal.** 33.9% of spatial rainfall
   variance lies *within* 2° coarse units, and a per-cell offset estimated from history
   recovers **59.4%** of it — cutting held-out MAE from 265.5 to **176.0 mm**.
2. **The additive architecture is structurally capable of representing it.** Unlike the
   GAT it is not a convex combination, and it does leave the coarse range.
3. **But no covariate available transfers that signal to a location the model has not
   seen.** Predicting the persistent offset for unseen cells under spatial block CV gives
   **R² = 0.006** at 2° and **R² = −0.008** at 1°; correlation 0.13 and 0.08.
4. **And the fitted residual is beaten by inverse-distance interpolation** — the simple
   baseline it has to beat to justify itself.

So the bottleneck is **not the architecture and not the resolution of the target. It is
the covariates.** That is a more useful finding than a flat negative, and it is a
different blocker from the one the readiness audit identified.

---

## 1. Setup

| | |
|---|---|
| Fine unit | one 0.25° IMD cell, real observed annual rainfall |
| Coarse unit | D × D degree block; **D = 2.0** primary, **D = 1.0** replication |
| Coarsening | coarse value = **mean of its own fine cells** — a controlled perfect-model coarsening, so no second dataset, no resolution mismatch, no unit confound |
| Land cells | 4,964 → **4,940** after excluding 24 structurally-unobserved cells (`GRID_PROCESSING.md` §5.3) |
| Cell-years | **612,560** (1901–2024), 100% passing the completeness rule |
| Residual model | plain **Ridge** (α = 10) on standardised covariates + their interaction with the coarse rainfall level. Deliberately not a network, so any recovered signal is attributable to the architecture rather than to capacity |
| Covariates | `elev_mean`, `elev_std`, `elev_relief`, `elev_anom` (cell − coarse-unit mean elevation), `dist_edge`, `dlat`, `dlon` (offset from coarse-unit centroid) |

**On the "oracle" coarse component.** Baseline A uses the *observed* coarse mean, which
includes the target cell itself at ~1/56 weight at 2°. That is deliberate and standard
for perfect-model downscaling: the premise is that a coarse observation or forecast
covering the region is available, and the question is only whether fine detail can be
added to it. No residual-model *parameter* is ever fitted on held-out rows.

---

## 2. Does the fine grid contain variation that aggregation destroys?

**Yes — decisively.** Variance decomposition over all 124 years:

| Coarse unit | Units | Cells/unit | Between-unit var | Within-unit var | **% within** | Within-unit std |
|---|---:|---:|---:|---:|---:|---:|
| 1.0° | 369 | 13.5 | 582,350 | 138,181 | **19.2%** | 371.7 mm |
| 2.0° | 109 | 45.5 | 476,594 | 243,937 | **33.9%** | 493.9 mm |
| 3.0° | 57 | 87.1 | 415,874 | 304,657 | **42.3%** | 552.0 mm |

At 2°, **a third of India's spatial rainfall variance is invisible to a coarse-only
model** — 494 mm of standard deviation discarded. Mean spatial std at 0.25° is 844.9 mm
(range 577.8–1188.1 across years).

For scale: the 36-subdivision dataset the frozen model uses has a mean spatial std of
892.0 mm across its 36 units, versus 843.9 mm across 4,940 grid cells over the same 117
years — different spatial supports, so a scale comparison rather than a like-for-like
error metric.

**The premise of the whole downscaling idea is sound. There is real signal to recover.**

---

## 3. Required results table

### Coarse unit 2.0° — temporal holdout (24 held-out years, all cells seen)

| Model | Target | MAE | RMSE | Pred within-unit std | Variance recovery |
|---|---|---:|---:|---:|---:|
| **A** coarse mean (oracle) | 0.25° | 265.47 | 469.26 | 0.0 | 0.0% |
| **B** IDW interpolation of coarse | 0.25° | 267.00 | **455.57** | 162.5 | **5.7%** |
| **C** Ridge coarse (JJAS→annual) | 0.25° | 341.10 | 543.22 | 0.0 | −34.0% |
| **D** coarse + residual | 0.25° | 266.64 | 455.99 | 97.1 | 5.6% |
| **E** Ridge coarse + residual | 0.25° | 310.06 | 495.04 | 134.2 | −11.3% |
| **F** coarse + per-cell offset\* | 0.25° | **175.98** | **299.18** | 366.1 | **59.4%** |

\* **F is not a usable model.** It uses each cell's own history, which does not exist for
an unseen location — precisely the panchayat case. It is included as the **ceiling**.

Target within-unit std on held-out years: **469.3 mm**.

### Coarse unit 2.0° — spatial holdout (locations never seen in training)

| Model | MAE | RMSE | Pred within-unit std | Variance recovery |
|---|---:|---:|---:|---:|
| A coarse mean, same blocks | **264.73** | 473.29 | 0.0 | 0.0% |
| D leave-coarse-units-out (5-fold) | 274.05 | 473.07 | 102.5 | 0.1% |
| D spatial block CV (5°) | 275.75 | 468.69 | 86.1 | 1.9% |

**The residual makes unseen geography worse by ~11 mm MAE.**

### Replication at coarse unit 1.0°

| Model | MAE | RMSE | Variance recovery |
|---|---:|---:|---:|
| A coarse mean (oracle) | 179.11 | 344.38 | 0.0% |
| B IDW interpolation | **173.72** | **316.65** | **15.5%** |
| D coarse + residual | 182.16 | 338.60 | 3.3% |
| F coarse + per-cell offset\* | **135.11** | 237.23 | **52.5%** |
| A coarse mean, spatial blocks | 177.44 | 347.39 | 0.0% |
| D spatial block CV | 185.44 | 347.10 | 0.2% |

Same pattern at both resolutions: **D loses to A and to B on MAE; F is far ahead of
everything.**

---

## 4. Permutation tests

Each covariate spatially scrambled 20 times (distribution preserved, geography
destroyed), scored on held-out MAE under spatial block CV.
`p = P(scrambled MAE ≤ real MAE)`. **Low p = real signal. High p = none.**

### 2.0°

| Covariate | Real MAE | Scrambled mean | Best scramble | p | Verdict |
|---|---:|---:|---:|---:|---|
| `elev_mean` | 275.75 | 275.06 | 274.55 | 0.952 | **scrambled better** |
| `elev_std` | 275.75 | 276.03 | 275.45 | 0.286 | indistinguishable |
| `elev_relief` | 275.75 | 275.47 | 274.92 | 0.762 | indistinguishable |
| `elev_anom` | 275.75 | 276.04 | 275.91 | **0.048** | real better |
| `dist_edge` | 275.75 | **268.52** | 268.22 | 1.000 | **scrambled better** |
| `dlat` | 275.75 | 274.88 | 274.68 | 1.000 | **scrambled better** |
| `dlon` | 275.75 | 274.53 | 274.32 | 1.000 | **scrambled better** |

### 1.0°

| Covariate | Real MAE | Scrambled mean | p | Verdict |
|---|---:|---:|---:|---|
| `elev_mean` | 185.44 | 184.18 | 1.000 | **scrambled better** |
| `elev_std` | 185.44 | 185.58 | 0.333 | indistinguishable |
| `elev_relief` | 185.44 | 185.43 | 0.619 | indistinguishable |
| `elev_anom` | 185.44 | 184.65 | 1.000 | **scrambled better** |
| `dist_edge` | 185.44 | 183.55 | 1.000 | **scrambled better** |
| `dlat` | 185.44 | 184.77 | 1.000 | **scrambled better** |
| `dlon` | 185.44 | 184.24 | 1.000 | **scrambled better** |

**Not one covariate survives both resolutions.** `elev_anom` is the sole positive, at
2° only, worth **0.29 mm** of MAE — and at 1° it flips to scrambled-better. A result that
inverts when the coarse unit changes is not a finding; it is noise. **Reported as
non-replicating rather than quoted as the one success.**

`dist_edge` is the most striking: scrambling it *improves* MAE by 7.2 mm at 2°. A
covariate whose real geography actively hurts is being used to memorise position.

**This is the lat/lon failure from `residual_architecture_findings.md` reproducing at
25 km resolution with real elevation data.** The earlier result (real 533.0 vs scrambled
497.8, p = 0.9633) was not an artifact of the 36-subdivision setup.

---

## 5. Structural diagnostics — capability vs. correctness

| | 2.0° | 1.0° |
|---|---|---|
| Coarse component range (held-out) | 0.0 – 6,072.9 mm | 0.0 – 12,608.6 mm |
| Predictions outside that range | 0.11% | 0.08% |
| Target within-unit std | 469.3 mm | 344.4 mm |
| Prediction within-unit std (D) | 97.1 mm | 54.9 mm |

The additive residual **is** structurally free — it is not a convex combination and it
does leave the coarse range, which the GAT provably could not. Confirmed again here.

**And it does not matter.** The residual generates ~97 mm of within-unit spread against a
target of ~469 mm — about 21% of the required amplitude — and that spread is not aimed
correctly, since held-out MAE gets worse. This is the distinction the brief demanded:
**architectural capability is not predictive correctness**, and this experiment separates
them cleanly. The architecture passes; the model fails.

---

## 6. Where the ceiling is — the most informative result

Decompose each cell's deviation from its coarse unit into a **persistent** offset (this
cell is reliably wetter than its neighbourhood) and year-to-year noise. The offset is
estimated from **training years only**.

| | 2.0° | 1.0° |
|---|---:|---:|
| Persistent offset std | **366.1 mm** | 251.8 mm |
| Target within-unit std | 469.3 mm | 344.4 mm |
| **Persistent share of within-unit std** | **~78%** | **~73%** |
| MAE using the per-cell offset (F) | **175.98** | **135.11** |
| Variance recovered by F | **59.4%** | **52.5%** |

So roughly three-quarters of the sub-coarse-unit signal is a **stable spatial pattern**,
not noise. It is highly predictable *if you have that cell's history*.

Now the question that decides everything:

> Can the covariates predict that persistent offset **for a cell never seen in training**?

| | 2.0° | 1.0° |
|---|---:|---:|
| Real offset std | 366.1 mm | 251.8 mm |
| Predicted offset std | 81.7 mm | 50.5 mm |
| Correlation(real, predicted) | **0.126** | **0.081** |
| **Out-of-sample R² (spatial block CV)** | **0.006** | **−0.008** |

**Essentially zero, and negative at 1° — worse than predicting the mean.**

The signal is large, stable, and real. Elevation, terrain roughness, elevation anomaly
and distance-to-edge **cannot locate it on unseen ground**.

Why this is plausible rather than a bug: the elevation–rainfall relationship in India
reverses sign between regions. Elevation on the windward Western Ghats means orographic
enhancement; the same elevation on the Tibetan side of the Himalaya means rain shadow.
A single globally-linear coefficient must average these to near zero. Fitting the
relationship *regionally* would improve in-sample fit — and would be the node-identity
trap in a new costume, which the permutation tests are built to catch.

---

## 7. Answers to the ten questions

**Q1 — Does the IMD 0.25° dataset contain genuine spatial variation within coarser
units?**
**Yes.** 33.9% of total spatial variance is within-unit at 2° (19.2% at 1°, 42.3% at 3°);
within-unit std 493.9 mm at 2°. Real and large.

**Q2 — Does coarse + residual recover that variation?**
**Only slightly, and not correctly.** It produces 97.1 mm of within-unit spread against a
469.3 mm target (~21% of the amplitude), and variance recovery is 5.6% on temporal
holdout, 1.9% under spatial block CV.

**Q3 — Does it improve held-out MAE/RMSE?**
**No on MAE, marginally yes on RMSE, and it loses to a simpler baseline.** 2°: MAE
265.47 → 266.64 (worse); RMSE 469.26 → 455.99 (better). IDW interpolation achieves
455.57 RMSE with a *better* variance recovery, so the fitted residual buys nothing over
straightforward interpolation. Model E (Ridge coarse + residual) is far worse than A.

**Q4 — Does it survive spatial holdout?**
**No.** Leave-coarse-units-out 274.05 and spatial block CV 275.75 versus 264.73 for the
coarse mean — about **11 mm worse** on unseen geography. Replicated at 1°
(185.44 vs 177.44).

**Q5 — Does the real covariate outperform its scrambled equivalent?**
**No.** At 2°, four of seven covariates do *worse* than scrambled (p = 1.000 for
`dist_edge`, `dlat`, `dlon`; 0.952 for `elev_mean`), two are indistinguishable, and the
one positive (`elev_anom`, p = 0.048) is worth 0.29 mm and **does not replicate at 1°**.
Scrambling `dist_edge` *improves* MAE by 7.2 mm.

**Q6 — How much spatial variance is recovered?**
Using `variance recovery = 1 − Σ(y−pred)² / Σ(y−coarse)²`:
**5.6%** (temporal, 2°), **1.9%** (spatial block CV, 2°), **3.3%** (temporal, 1°).
The per-cell-history ceiling is **59.4%**.

**Q7 — Does the result generalise to unseen locations?**
**No.** This is the clearest negative in the experiment. Out-of-sample R² for the
persistent offset is **0.006** at 2° and **−0.008** at 1°; correlation 0.13 and 0.08.

**Q8 — What does this actually prove?**
- The IMD 0.25° dataset was acquired, verified and processed reproducibly, with per-file
  checksums; 100% of cell-years pass the completeness rule and missingness is 0.0000%.
- **A large, persistent, genuinely fine-scale rainfall signal exists** — ~78% of
  within-unit variation at 2° is a stable spatial pattern, recoverable to 59.4% *given
  per-location history*.
- **The additive `coarse + residual` architecture is structurally sound**: not a convex
  combination, able to leave the coarse range, confirmed at both resolutions.
- **The blocker is the covariate set, not the architecture and not the target
  resolution.** Elevation, terrain roughness and geometric position carry no transferable
  fine-scale signal under honest spatial validation.
- The lat/lon node-identity failure **reproduces at 25 km with real DEM data**, so it is
  a property of this problem, not of the 36-subdivision setup.

**Q9 — What does this NOT prove?**
- **It does not establish panchayat-level prediction.** A 0.25° cell is ~700 km²; a gram
  panchayat averages 12.9 km². **~55 panchayats sit inside one cell.** This experiment
  says nothing about that scale.
- It does not prove elevation is useless for rainfall in general — only that *these*
  elevation summaries, in a *globally linear* residual, do not transfer. A regional or
  non-linear formulation is untested here and would need to clear the same permutation
  and spatial-holdout bar.
- It does not prove no covariate could work; it proves the ones available here do not.
- It says nothing about forecasting. The input is the same year's JJAS total, known only
  after the monsoon. **This is spatial reconstruction, not forecasting.**
- The 59.4% ceiling is **not** an achievable model result. It uses each cell's own
  history and is unavailable for a location without a record.

**Q10 — What is the next scientific blocker to genuine panchayat prediction?**

Not the target resolution, and not the architecture. In order:

1. **A covariate that transfers.** The demonstrated need is something that predicts a
   location's persistent rainfall offset *without having seen it*. Candidates worth
   testing under the same bar: windward/leeward aspect relative to monsoon flow (elevation
   gradient dotted with prevailing wind — a physical mechanism, not a coordinate),
   upslope distance, terrain convergence, land-cover, and vegetation indices. The
   permutation + spatial-holdout protocol used here is the right filter.
2. **Fine-resolution ground truth**, still. Even a perfect covariate cannot be validated
   below 0.25°, and no public dataset provides panchayat-scale rainfall
   (`PANCHAYAT_READINESS_AUDIT.md` §4.2).
3. Only after those: boundaries, credentials, and any frontend.

---

## 8. Honest claim wording

> The `coarse + residual` architecture was evaluated against genuine finer-resolution IMD
> gridded rainfall (0.25°, 1901–2024, 4,940 land cells, 612,560 cell-years). The finer
> grid contains substantial real sub-coarse-unit variation (33.9% of spatial variance
> within 2° units), and roughly 78% of it is a persistent spatial pattern. The additive
> residual is structurally capable of representing that variation, unlike the convex
> attention operator it replaces. **However, it did not improve held-out prediction: it
> was beaten by inverse-distance interpolation on temporal holdout and was ~11 mm MAE
> worse than the coarse baseline on unseen geography, and no covariate outperformed its
> spatially scrambled equivalent in a way that replicated across coarse-unit sizes.** The
> limiting factor is the absence of a transferable fine-scale covariate, not the model
> structure.

### Explicitly not claimed

**0.25° grid ≠ panchayat.** ~27.6 × 25.8 km versus ~3.6 km across; **≈ 55 panchayats per
grid cell**. Nothing here validates panchayat-level, 5 km, or 3 km prediction, and this
experiment is a spatial-reconstruction study, not a forecast.

---

## 9. Reproduction

```
py prepare_imd_grid.py --start 1901 --end 2024
py prepare_dem.py
py GRID_RESOLUTION_TEST.py
py GRID_RESIDUAL_TEST.py --coarse-deg 2.0 --n-perm 20
py GRID_RESIDUAL_TEST.py --coarse-deg 1.0 --n-perm 20 --out grid_residual_results_1deg.json
```

Seed `20260907`; Python 3.14.0 / NumPy 2.4.2 / SciPy 1.17.0; Ridge α = 10; 5-fold
spatial CV on 5° blocks; 24 held-out years. Raw outputs: `grid_run_2deg.txt`,
`grid_run_1deg.txt`, `grid_run_resolution.txt`, `grid_residual_results.json`,
`grid_residual_results_1deg.json`. Checksums: `data/imd_grid/checksums.json`,
`data/imd_grid/dem_provenance.json`.

**No frozen file was modified.** `train_model.py`, `residual_test.py`,
`resolution_test.py` and `model_artifacts.npz` are untouched; baseline metrics remain
**86.8099 / 123.9227 / 199.6597**.

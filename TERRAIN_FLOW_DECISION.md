# Terrain × monsoon-flow — decision

**Date:** 2026-09-08 · **Experiment:** `terrain-flow-1.0.0`, seed `20260907`
**Evidence:** [TERRAIN_FLOW_RESULTS.md](TERRAIN_FLOW_RESULTS.md) ·
[TERRAIN_FLOW_FEATURES.md](TERRAIN_FLOW_FEATURES.md) ·
[TERRAIN_FLOW_AUDIT.md](TERRAIN_FLOW_AUDIT.md)

---

# FAIL — NO TRANSFERABLE PHYSICAL RESIDUAL SIGNAL

---

## The one-line result

Orographic physics is **clearly present in the data** — terrain rising into the monsoon
flow is **+130 mm wetter** than terrain falling away, **+211 mm** on steep slopes, with
the correct sign and the correct dependence on steepness — but **no model built from these
covariates converts that into out-of-sample skill on unseen geography.** Every
configuration tested is worse than doing nothing, and worse than inverse-distance
interpolation.

## Criteria

| # | Criterion | |
|---|---|---|
| 1 | Beats coarse-only under spatial holdout | **FAIL** (+4.79 / +9.87 / +4.57 mm) |
| 2 | Beats coarse-only under leave-unit-out | **FAIL** (+1.86 / +3.86 / +4.35 mm) |
| 3 | Real features beat spatial scrambles | **FAIL** |
| 4 | Replicates across resolutions | **FAIL** |
| 5 | Adds information beyond IDW | **FAIL** (+3.89 / +14.32 / +3.42 mm) |
| 6 | Physically interpretable | **PARTIAL** |
| 7 | No identity leakage | **PASS** |
| 8 | Not carried by one region or a few cells | **FAIL** (56.8% of cells made worse) |

A PASS requires all eight. **Six fail outright.**

## What was tested, so the negative is bounded

Not a token attempt. Thirteen covariates across three groups; a **real** flow field
(NCEP/NCAR 850 hPa JJAS climatology 1981-2010, per-cell direction, not one assumed global
direction); three coarse-unit sizes (0.5°, 1°, 2°); three validation regimes (temporal
holdout, leave-coarse-units-out, 5° spatial block CV); 20 spatial permutations per
covariate; IDW as the mandatory comparison; and one controlled nonlinear formulation
(depth-4 tree, fixed configuration, no search). 612,560 cell-years over 4,940 cells and
124 years.

The physically strongest covariates — `w_orog` (uplift velocity `V·∇h`), `upslope`,
`aspect_cos` — were **worse than their own spatial scrambles**.

## The trap this experiment avoided

At 2° alone, the picture looked like success: model D beat the coarse baseline by
**7.13 mm** on temporal holdout and beat IDW by **8.66 mm**, and `w_orog` — the most
physically motivated feature in the set — beat its scramble at **p = 0.048**.

Both evaporated under the required checks. The temporal-holdout gain is the
**memorisation regime**: the covariates are time-invariant, so when a cell appears in both
training and test the model can fit something close to a per-cell offset. Hold the cells
out and the gain inverts. And `w_orog` **reverses** at 1° and 0.5°, where scrambling it
*improves* MAE by 3.60 and 1.50 mm.

Had this run at one resolution with one split, it would have been reported as a
breakthrough. The replication and spatial-holdout requirements are what stopped that.

## Why it fails when the physics is real

The **magnitude** of the orographic response varies enormously between regions. The same
upslope value means one thing on the Western Ghats (sharp coastal escarpment, saturated
maritime air, first ridge encountered), another on the Himalayan front (far higher, air
already rained out over the plains), another in Meghalaya (funnelled flow into an extreme
convergence zone). A single global coefficient is an average over these regimes, and
applying that average to a held-out region is worse than applying no correction — which is
exactly what the diagnostics show: helps hills (−14.95 mm), hurts mountains (+37.99 mm),
helps southeastward flow (−7.89 mm), badly hurts southwestward flow (+65.99 mm).

Fitting per-region coefficients would fix the numbers. It would also be **the identity
trap in new clothing** — a per-region coefficient is a location lookup. It was not done.

## What was not done, deliberately

Per §14, a failing hypothesis is not rescued:

- No latitude, longitude, cell ID or administrative ID was added.
- No per-cell rainfall history or climatological offset was added.
- No per-region or per-state models were fitted.
- No tuning against the validation blocks; the nonlinear test was one fixed configuration.
- Interpolation was **not** treated as ground truth.
- **No selected-feature model was reported.** `aspect_sin` is the only covariate beating
  its scramble at all three resolutions, but selecting it *because* it won on the
  held-out spatial blocks would be selection on held-out data. Its effect is 0.17–0.31 mm
  against MAEs of 105–269 mm (~0.1%), and it is the cross-flow component — the physically
  least motivated feature in the set. Reported, discounted, not built on.
- No panchayat prediction is claimed. No frontend was touched.

---

## Executive summary

**1. Did terrain-flow covariates add transferable signal?**
**No.** Every model is worse than the coarse-only baseline on every spatially honest
split, at all three coarse-unit sizes.

**2. Best spatial-holdout MAE vs coarse-only.**
Best terrain-flow model **106.47 mm** (B, 0.5°) vs coarse-only **104.80 mm** — **+1.67 mm
worse**. Full model D: +4.79 / +9.87 / +4.57 mm worse at 0.5° / 1° / 2°.

**3. Best leave-unit-out MAE vs coarse-only.**
Best **105.93 mm** (B, 0.5°) vs **104.80 mm** — **+1.13 mm worse**. Model D: +1.86 /
+3.86 / +4.35 mm worse.

**4. Best permutation result.**
`w_orog` at 2°: real 269.30 vs scrambled 271.38, **−2.07 mm, p = 0.048** — and it
**reverses** at 1° (+3.60, p = 1.000) and 0.5° (+1.50, p = 1.000). `aspect_sin` passes at
all three but is worth only 0.17–0.31 mm (~0.1%) and is the physically least motivated
feature. `aspect_cos`, `upslope` and `slope_mag` are worse than scrambled everywhere.

**5. Best result vs IDW.**
**Never better.** D is +3.89 / +14.32 / +3.42 mm worse than IDW; the best terrain model at
any resolution never beats it. Plain interpolation of nearby coarse values outperforms
every physically-motivated terrain model tested.

**6. Did it replicate at 1° and 2°?**
**No.** The only apparent success (2° temporal holdout, −7.13 mm; `w_orog` permutation)
does not appear at 1° or 0.5°, and inverts.

**7. Did nonlinear modelling help?**
**No.** Depth-4 tree: +3.05 / +2.58 / +2.82 mm worse than coarse-only. Similar margin to
the linear model, so this is not a functional-form problem.

**8. Identity leakage?**
**None detected.** No banned feature reached any model (enforced in code, not just by
intention); maximum |r| with latitude or longitude is **0.33**. These are genuine physical
fields, and they genuinely fail to transfer.

**9. Verdict.**
# FAIL — NO TRANSFERABLE PHYSICAL RESIDUAL SIGNAL

**10. What this implies for panchayat-scale forecasting.**

Combined with the previous phase, three things are now established by measurement:

- Real fine-scale rainfall structure **exists** — 33.9% of spatial variance sits within 2°
  units, ~78% of it a persistent spatial pattern, 59.4% recoverable **given a cell's own
  history**.
- The additive `coarse + residual` architecture is **structurally capable** of representing
  it — not a convex combination, and it does leave the coarse range.
- **No available covariate can place that structure on ground the model has not seen.**
  Elevation failed. Terrain geometry failed. Terrain oriented to the real monsoon flow
  failed, including the classical uplift term `V·∇h`.

The blocker is therefore **not** resolution, **not** architecture, **not** the IMD API key,
and **not** nonlinearity. It is that the persistent fine-scale pattern appears to be
**location-specific in a way these physical covariates do not capture** — which is
precisely what makes it unavailable for a panchayat that has no rainfall record.

For panchayat-scale prediction this is the harder of the two blockers. The missing ground
truth (`PANCHAYAT_READINESS_AUDIT.md`) could in principle be fixed by denser observation.
This one says that even *with* a fine-scale target, the covariates needed to generalise to
an unmeasured location are not in hand — and the most physically defensible candidates
have now been tested and rejected under honest spatial validation.

**The correct conclusion, stated plainly:** *the available IMD grid + DEM + reanalysis-flow
covariates do not provide demonstrated transferable fine-scale residual information.*

That is a valid scientific result, and it is where this line of work should stop rather
than continue by adding location identity in a new form. Any future attempt needs a
genuinely new *observational* input — not another derived covariate from the same DEM.

# Terrain × monsoon-flow — measured results

**Experiment:** `terrain-flow-1.0.0`, seed `20260907`, Ridge α = 10, 20 permutations
**Data:** IMD 0.25° 1901-2024 (4,940 land cells, 612,560 cell-years) + ETOPO 2022 60″ DEM
+ NCEP/NCAR R1 850 hPa JJAS wind climatology 1981-2010
**Code:** [TERRAIN_FLOW_TEST.py](TERRAIN_FLOW_TEST.py) · [TERRAIN_FLOW_DIAGNOSTICS.py](TERRAIN_FLOW_DIAGNOSTICS.py)
**Features:** [TERRAIN_FLOW_FEATURES.md](TERRAIN_FLOW_FEATURES.md) · **Reuse:** [TERRAIN_FLOW_AUDIT.md](TERRAIN_FLOW_AUDIT.md)

Models: **A** coarse-only · **B** coarse + terrain · **C** coarse + terrain-flow ·
**D** coarse + terrain + flow · **E** IDW interpolation · **N** depth-4 tree residual.

---

## 1. Headline table — model D vs baselines, all three coarse-unit sizes

Δ is relative to the coarse-only baseline; **negative = better**.

### Spatial block CV (5° blocks) — the decisive test

| Coarse unit | A coarse | E IDW | B terrain | C flow | **D both** | **Δ D vs A** | **Δ D vs IDW** |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0.5° | **104.80** | 105.70 | 106.47 | 106.61 | 109.59 | **+4.79** | +3.89 |
| 1.0° | 177.44 | **172.98** | 180.19 | 181.95 | 187.30 | **+9.87** | +14.32 |
| 2.0° | **264.73** | 265.89 | 266.71 | 266.27 | 269.30 | **+4.57** | +3.42 |

### Leave-coarse-units-out (5 fold)

| Coarse unit | A coarse | E IDW | B terrain | C flow | **D both** | **Δ D vs A** |
|---|---:|---:|---:|---:|---:|---:|
| 0.5° | **104.80** | 105.70 | 105.93 | 106.09 | 106.65 | **+1.86** |
| 1.0° | 177.44 | **172.98** | 180.16 | 179.57 | 181.29 | **+3.86** |
| 2.0° | **264.73** | 265.89 | 267.86 | 267.15 | 269.08 | **+4.35** |

### Temporal holdout (24 held-out years, all cells seen in training)

| Coarse unit | A coarse | E IDW | B terrain | C flow | **D both** | **Δ D vs A** |
|---|---:|---:|---:|---:|---:|---:|
| 0.5° | **106.04** | 106.96 | 106.81 | 106.95 | 107.26 | +1.23 |
| 1.0° | **179.11** | 173.72 | 180.80 | 180.21 | 180.83 | +1.72 |
| 2.0° | 265.47 | 267.00 | 265.35 | 259.30 | **258.34** | **−7.13** |

**The one place terrain-flow features help is the split where every cell was already seen
during training.** That is the memorisation regime: the features are time-invariant, so
with the cell present in the training set the model can learn something close to a
per-cell offset. The moment cells or regions are held out, the gain inverts.

---

## 2. Variance recovery and within-unit spread

| Coarse unit | Target within-unit std | D pred within-unit std (spatial CV) | D var. recovered | IDW var. recovered |
|---|---:|---:|---:|---:|
| 0.5° | ~150 mm | 22.0 | −1.3% | **5.7%** |
| 1.0° | 344.4 mm | 84.3 | 1.5% | **14.5%** |
| 2.0° | 473.3 mm | 156.8 | 7.3% | 6.1% |

Model D generates within-unit spread but aims it wrongly: variance recovery is at or
below IDW everywhere, and negative at 0.5°.

---

## 3. Permutation tests — the replication failure

`p = P(scrambled MAE ≤ real MAE)`, 20 spatial scrambles, full feature set D, spatial
block CV. **p ≤ 0.05 = real signal; p ≥ 0.95 = none.** Δ = real − scrambled mean
(negative = real feature better).

| Covariate | 2.0° Δ / p | 1.0° Δ / p | 0.5° Δ / p | Replicates? |
|---|---|---|---|---|
| `elev_mean` | +0.45 / 0.095 | +0.32 / **1.000** | +0.50 / **1.000** | no signal |
| `elev_std` | +0.13 / 0.714 | +0.31 / **0.952** | −0.09 / 0.238 | no |
| `elev_relief` | +0.35 / **1.000** | +0.63 / **1.000** | −0.16 / 0.048 | **contradictory** |
| `slope_mag` | +0.98 / **1.000** | +1.17 / **1.000** | +0.57 / **1.000** | scrambled better |
| `laplacian` | +0.04 / 0.667 | +0.08 / **0.952** | −0.09 / 0.048 | **contradictory** |
| `aspect_cos` | +2.77 / **1.000** | +1.44 / **1.000** | +0.13 / 0.857 | scrambled better |
| **`aspect_sin`** | **−0.31 / 0.048** | **−0.22 / 0.048** | **−0.17 / 0.048** | **yes — but see below** |
| `upslope` | +0.58 / **1.000** | +3.15 / **1.000** | +1.05 / **1.000** | scrambled better |
| **`w_orog`** | **−2.07 / 0.048** | +3.60 / **1.000** | +1.50 / **1.000** | **NO — flips** |
| `curv_flow` | +0.15 / 0.905 | +0.06 / 0.857 | +0.13 / **1.000** | no |
| `upwind_rise_50` | +0.06 / 0.857 | +0.07 / 0.905 | −0.03 / 0.667 | no |
| `upwind_rise_100` | −0.02 / 0.476 | +1.78 / **1.000** | +0.31 / **1.000** | no |
| `land_fetch` | +0.13 / 0.810 | −0.04 / 0.524 | −0.12 / 0.286 | no |

Two findings, and the second is the one that matters:

**`w_orog` — the orographic uplift velocity, physically the strongest candidate in the
whole set — passes at 2° (real 2.07 mm better than its scramble, p = 0.048) and then
FAILS at both 1° and 0.5°, where scrambling it *improves* MAE by 3.60 and 1.50 mm
(p = 1.000).** A result that reverses when the coarse unit changes is not a finding. Had
only the 2° run been done, this would have looked like the breakthrough. It is not one,
and the replication requirement is exactly what caught it.

**`aspect_sin` is the only feature that beats its scramble at all three resolutions**
(p = 0.048 throughout). It is reported, and then discounted, for two reasons: the effect
is **0.17–0.31 mm** against MAEs of 105–269 mm — roughly **0.1%**, far inside noise; and
`aspect_sin` is the **cross-flow** component, the physically *least* motivated feature in
the set. A tiny consistent edge for the one feature with no orographic interpretation,
while every physically motivated feature fails, is the signature of a fitting artifact,
not of physics.

`aspect_cos` and `upslope` — the direct windward/leeward measures — are **worse than
their spatial scrambles at every resolution**.

---

## 4. Controlled nonlinear formulation

One fixed configuration, no hyperparameter search: depth-4 decision tree,
`min_samples_leaf = 2000`, on the full feature set, spatial block CV.

| Coarse unit | A coarse | N tree | Δ |
|---|---:|---:|---:|
| 0.5° | 104.80 | 107.85 | **+3.05** |
| 1.0° | 177.44 | 180.02 | **+2.58** |
| 2.0° | 264.73 | 267.55 | **+2.82** |

**Nonlinearity does not rescue it.** The tree is worse than the coarse baseline at all
three resolutions, by a similar margin to the linear model — so the failure is not a
functional-form problem.

---

## 5. Physical diagnostics — where it gets interesting

Run at 2°. The persistent per-cell residual is the mean of (cell − coarse unit) over all
124 years, so year-to-year noise averages out.

### 5.1 Windward vs leeward — **the physics is real and has the right sign**

| Group | n cells | Mean persistent residual |
|---|---:|---:|
| **All cells** — windward (`upslope > 0`) | 2,451 | **+65.6 mm** |
| **All cells** — leeward (`upslope < 0`) | 2,489 | **−64.6 mm** |
| **difference** | | **+130.1 mm** |
| **Steep cells only** (top 30% slope) — windward | 817 | **+161.0 mm** |
| **Steep cells only** — leeward | 665 | **−50.0 mm** |
| **difference** | | **+211.0 mm** |

**This is textbook orography, measured in the real data.** Terrain rising into the
monsoon flow is wetter than its surroundings; terrain falling away is drier. The sign is
correct, the effect is large, and it **strengthens where terrain is steeper** — exactly
the dependence the physics predicts.

**So the hypothesis is not wrong about the physics.** The signal exists.

### 5.2 …but the fitted model does not behave physically

**Flat-terrain behaviour** — corrections applied under spatial block CV:

| Rows | Mean correction | Std | Max abs |
|---|---:|---:|---:|
| Flattest 25% | −34.6 mm | 91.6 | **813.4 mm** |
| Steepest 10% | +171.2 mm | 309.8 | 2508.2 mm |

Corrections do scale with terrain (std 3.4× larger in mountains), but an **813 mm
correction over the flattest quarter of India** is not orography — a physically sound
terrain model should be nearly silent there.

**Performance by terrain regime:**

| Regime | n rows | MAE coarse | MAE model | Δ |
|---|---:|---:|---:|---:|
| Plains, relief < 100 m | 213,652 | 191.37 | 198.24 | **+6.87** |
| Low hills, 100-400 m | 216,256 | 230.06 | 222.97 | **−7.09** |
| Hills, 400-1000 m | 76,880 | 392.51 | 377.56 | **−14.95** |
| Mountains, ≥ 1000 m | 105,772 | 390.92 | 428.90 | **+37.99** |

It helps in hills and **hurts most in mountains** — the regime where orographic
enhancement is strongest and where the effect should be clearest.

**Performance by monsoon-flow regime:**

| Flow toward | n rows | MAE coarse | MAE model | Δ |
|---|---:|---:|---:|---:|
| NE quadrant (0-90°) | 192,696 | 267.84 | 281.26 | +13.42 |
| SE quadrant (90-180°) | 356,872 | 268.25 | 260.36 | **−7.89** |
| SW quadrant (180-270°) | 44,764 | 209.70 | 275.69 | **+65.99** |
| NW quadrant (270-360°) | 18,228 | 298.13 | 302.39 | +4.26 |

Helps under southeastward flow, catastrophically worse under southwestward flow.
**The effect direction is not consistent across regimes.**

### 5.3 Concentration — a majority of cells are made worse

| | |
|---|---|
| Cells the model **helps** | **43.2%** |
| Cells the model **hurts** | **56.8%** |
| Total MAE gain | **negative** |

Because the total is negative, the "top 1% of cells account for −120.8% of the gain" line
means the few cells that improve are swamped. **The model does not help a broad majority
of cells** — it helps a minority and harms the rest.

---

## 6. Leakage audit — clean

No banned feature reached any model; `TERRAIN_FLOW_TEST.py` raises if one does. Excluded
by name: `lat`, `lon`, `dlat`, `dlon`, `cell`, `cid`, `year`, coarse-unit statistics,
per-cell history, and the isotropic `dist_edge` that failed previously.

Correlations with raw coordinates (2°):

| Covariate | r(lat) | r(lon) | r(coarse rainfall) |
|---|---:|---:|---:|
| `slope_mag` | 0.326 | 0.251 | 0.311 |
| `laplacian` | −0.011 | 0.028 | 0.053 |
| `aspect_cos` | 0.110 | −0.009 | 0.139 |
| `aspect_sin` | −0.005 | 0.082 | 0.110 |
| `upslope` | 0.002 | 0.218 | 0.278 |
| `w_orog` | 0.080 | 0.197 | 0.341 |
| `curv_flow` | 0.001 | 0.039 | 0.054 |
| `upwind_rise_50` | 0.012 | 0.183 | 0.245 |
| `upwind_rise_100` | 0.006 | 0.207 | 0.269 |
| `land_fetch` | −0.068 | 0.273 | 0.011 |

**Maximum |r| with a coordinate is 0.33.** These are genuine physical fields, not
disguised position encodings — the distinction the brief asks for. The failure here is
*not* caused by leakage; it is a real inability to transfer.

(17 cells, 0.34% of rows, have `land_frac = 0` — the 60″ DEM found no above-sea-level
sample although IMD's rainfall analysis covers them. Filled at 0 m sea level, which is
the physically correct value, and reported in the audit output rather than hidden.)

---

## 7. Why it fails, given that the physics is real

§5.1 shows a **+130 mm** windward/leeward difference (**+211 mm** on steep terrain) with
the correct sign. §5.2 shows the fitted model helping hills and hurting mountains and
plains, helping one flow quadrant and severely harming another.

The reconciliation: **the magnitude of the orographic response varies enormously between
regions.** A given upslope value means something very different on the Western Ghats
(sharp coastal escarpment, saturated maritime air, first ridge) than on the Himalayan
front (much greater elevation, air already rained out over the plains) or in Meghalaya
(funnelled flow into an extreme convergence zone). A single global coefficient fitted on
four-fifths of India is an average of these regimes, and applying that average to the
held-out fifth is worse than not correcting at all.

Fitting per-region coefficients would fix the numbers and would be the **identity trap in
new clothing** — a per-region coefficient is a location lookup. §10 and §14 forbid it, and
it is not done here.

---

## 8. Acceptance criteria

| # | Criterion | Result |
|---|---|---|
| 1 | Improvement over coarse-only under spatial holdout | **FAIL** — worse by 4.79 / 9.87 / 4.57 mm at 0.5° / 1° / 2° |
| 2 | Improvement over coarse-only under leave-unit-out | **FAIL** — worse by 1.86 / 3.86 / 4.35 mm |
| 3 | Physical features beat spatially scrambled versions | **FAIL** — `aspect_cos`, `upslope`, `slope_mag` all worse than scrambled at every resolution |
| 4 | Signal replicates at multiple resolutions | **FAIL** — `w_orog` passes at 2°, reverses at 1° and 0.5° |
| 5 | Meaningful information beyond IDW | **FAIL** — worse than IDW by 3.89 / 14.32 / 3.42 mm |
| 6 | Physically interpretable | **PARTIAL** — the raw windward/leeward relationship is textbook-correct (+130 mm, +211 mm on steep terrain); the *fitted model* is not, applying 813 mm corrections on flat ground and hurting mountains most |
| 7 | No identity leakage | **PASS** — no banned feature; max |r| with a coordinate 0.33 |
| 8 | Not dependent on one region or a few cells | **FAIL** — 56.8% of cells made worse; regime-dependent sign reversal (−7.89 mm SE quadrant vs +65.99 mm SW) |

**One of eight criteria passes cleanly. Six fail. One is partial.**

---

## 9. Reproduction

```
py prepare_flow.py                                   # the one new input
py TERRAIN_FLOW_TEST.py --coarse-deg 2.0 --n-perm 20 --nonlinear
py TERRAIN_FLOW_TEST.py --coarse-deg 1.0 --n-perm 20 --nonlinear
py TERRAIN_FLOW_TEST.py --coarse-deg 0.5 --n-perm 20 --nonlinear
py TERRAIN_FLOW_DIAGNOSTICS.py --coarse-deg 2.0
```

Seed `20260907`; Python 3.14.0 / NumPy 2.4.2 / SciPy 1.17.0 / scikit-learn 1.8.0.
Raw outputs: `terrain_flow_run_{0.5,1.0,2.0}deg.txt`,
`terrain_flow_diagnostics_2deg.txt`,
`terrain_flow_results_{0.5,1,2}deg.json`.
Provenance: `data/imd_grid/flow_provenance.json` (uwnd `007a8287…`, vwnd `41665beb…`).

**Frozen baseline unchanged: 86.8099 / 123.9227 / 199.6597.** No ML or frontend file was
modified.

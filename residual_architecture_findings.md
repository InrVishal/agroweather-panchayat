# Residual architecture: what was fixed, what was tested, what was not

**Reproduce:** `py residual_test.py` then `t6_climatological_covariate()`.
Architecture in [train_model.py](train_model.py) → `ResidualDownscaler`.
All numbers from real IMD data 1901–2017. Nothing synthesised.

---

## The change

```
prediction = coarse_component + residual_component
```

- **coarse_component** — shared Ridge on the coarse regional input. Unchanged in spirit.
- **residual_component** — *new*, additive, a shared Ridge on covariates that vary
  *within* the coarse unit. Unbounded in sign and magnitude, so the sum can leave
  the range spanned by the coarse field.

The old GAT computed `out = attn @ (X@W)` with `attn` non-negative and row-stochastic
— a convex combination, bounded by `[min coarse, max coarse]`, able only to shrink
spatial variance. That is why it could not downscale at any parameter setting.

The residual model is **shared across nodes, not per-node**, deliberately: a per-node
residual is a memorised intercept that cannot transfer to an unseen fine unit.

The existing pipeline is untouched — `py train_model.py` still gives MAE 86.8 / RMSE
123.9 / baseline 199.7.

---

## One correction to the brief

The brief states this "CANNOT be validated as an actual downscaling model on this
data, because there is no finer-resolution ground truth." That is too pessimistic.
A **coarsening experiment** supplies real fine-scale ground truth: group the 36 real
subdivisions into 8 macro-regions by real geography, use the macro-region mean JJAS
monsoon as the coarse input, and validate against each subdivision's own real annual
rainfall.

That is a genuine coarse→fine problem with real ground truth, at roughly
**800 km → 250 km**. It is *not* the ~250 km → ~5 km problem panchayat downscaling
actually is. So more was testable than the brief assumed — but not the thing that
matters most.

Sub-grid variance the coarse field cannot express: **557.5 mm** within-macro-region
target spread. That is what a downscaler has to generate.

---

## T2 — The structural fix works. This is the clear positive result.

| | spatial std | **within-unit std** |
|---|---|---|
| coarse component only | 582.0 mm | **0.0 mm** |
| coarse + residual | 602.6 mm | **141.1 mm** |
| target (real) | 916.2 mm | 571.6 mm |

- **13.3 % of node-years (91/684)** fall outside the coarse field's own range —
  structurally impossible for the old GAT.
- Within-unit std goes from **exactly 0** (every node in a unit gets the same input)
  to non-zero. Any value above zero is variance the old architecture could not create.

**T3** re-runs the old ablation on the new structure: sweeping the GAT's `self_bias`
on top still only destroys variance (within-unit std 141.1 → 113.5 as mixing
increases, MAE 533.0 → 565.2). The fix is the additive residual, not any change to
the attention weights.

---

## T1 / T5 — But the lat/lon residual learns nothing real

This dataset has **only Latitude and Longitude** as per-node covariates. No elevation,
no aspect, no land use. The residual can therefore only express smooth position within
a unit.

**Bootstrap over years** looks encouraging — 4/6 coefficients have a 95 % CI excluding
zero (`dlon`, `dist_km`, `dlat_x_coarse`, `dlon_x_coarse`). **This is misleading.** The
bootstrap resamples *years* while node positions stay fixed, so it cannot distinguish
a real geographic rule from memorised per-node offsets.

Two tests that can:

**Permutation** (300 shuffles of which node owns which position inside each macro-region;
statistic = held-out-year MAE):

| | held-out MAE |
|---|---|
| coarse only | 539.83 mm |
| + residual, **real** coordinates | 533.03 mm |
| + residual, **scrambled** coordinates | **497.80 mm** (best 407.85) |

**p = 0.9633.** Scrambled coordinates do *better* than real ones. After shuffling, every
node still receives a unique `(dlat, dlon, dist)` triple — so node-identity memorisation
survives intact. That is what the residual is actually using. It is not using geography.

**Leave-subdivisions-out spatial CV** — fit on some subdivisions, apply to subdivisions
never seen in training:

| fold | coarse | + residual | change |
|---|---|---|---|
| 1 | 925.91 | 913.00 | −12.90 |
| 2 | 293.83 | 306.40 | +12.56 |
| 3 | 427.23 | 688.70 | +261.46 |
| 4 | 629.18 | 896.90 | +267.71 |
| 5 | 555.74 | 629.14 | +73.40 |
| 6 | 586.50 | 698.46 | +111.96 |

**Mean +119.03 mm worse. 1/6 folds improved.** The rule does not transfer.

**T4**'s apparent −6.80 mm (−1.3 %) held-out-year gain is therefore node memorisation,
not downscaling skill: the same 36 subdivisions appear in training and test.

---

## T6 — Given an informative covariate, the architecture delivers

To separate "the architecture is broken" from "the covariates are inadequate", the same
additive structure was given a covariate that genuinely describes within-unit rainfall
structure: each node's **climatological offset** (its mean annual rainfall minus its
macro-region's mean), computed from **train years only**.

| | held-out MAE |
|---|---|
| coarse only | 539.83 mm |
| coarse + climatological residual | **219.25 mm** (**−59.4 %**) |

Within-unit std **0.0 → 519.8 mm** against a target of 571.6 mm — it recovers **91 % of
the sub-grid variance**. 27.3 % of node-years land outside the coarse range.

So the additive architecture converts an informative within-unit covariate into large,
real held-out skill. The old convex GAT could not have produced this at any parameter
setting.

**The catch, stated plainly:** this covariate *is* per-node rainfall history. An unseen
panchayat does not have one. T6 validates the architecture; it does not supply a
covariate that would exist at block level.

---

## Conclusion

**1. The structural flaw is fixed, and that is demonstrated, not asserted.** The
combined operator escapes the coarse field's range (13.3 % of node-years with position
covariates, 27.3 % with climatological ones) and creates within-unit variance where the
coarse component has exactly zero. Both were impossible by construction before.

**2. This confirms the architecture is CAPABLE of producing variance the old GAT could
not — it does NOT confirm the model produces CORRECT sub-grid predictions, because no
real sub-grid ground truth exists in this dataset to check against.**

**3. The lat/lon residual is not merely weak — it is indistinguishable from node-identity
memorisation.** Scrambled coordinates beat real ones (p = 0.9633), and the rule makes
unseen subdivisions worse by 119 mm. Do not ship this term as a downscaler. The 4/6
"significant" bootstrap coefficients do not survive contact with either test that can
tell geography from memorisation.

**4. We still cannot validate real downscaling accuracy at panchayat resolution without
real fine-resolution rainfall data.** The 800 km → 250 km coarsening result does not
transfer to 250 km → 5 km: at that scale orographic and land-surface effects dominate,
and smooth lat/lon position is a far weaker proxy than it already proved to be here.

**5. What is actually needed** is a covariate that both varies within the coarse unit
*and* exists for units with no rainfall history — elevation, slope, aspect, distance to
coast, land use. None are in this dataset. Acquiring a real elevation raster and joining
it to block centroids is the single highest-value next step; it is what would make the
residual term learn physics rather than node identity.

---

## Status of downstream work

Per the brief, the 3D frontend, IMD API integration, and advisory-mapping layer remain
on hold. The base model is now honestly re-verified: the architecture is sound, and the
covariates are the binding constraint.

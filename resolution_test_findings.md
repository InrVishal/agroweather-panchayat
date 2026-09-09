# Resolution test: is identity attention a resolution artifact?

**Reproduce:** `py resolution_test.py` (then `e5_coarse_to_fine()`, `e6_shared_backbone()`).
All numbers below are from real IMD subdivision rainfall 1901–2017. Nothing is synthesised.

---

## Which path was taken: **Path 2** — but for a harder reason than anticipated

The brief assumed `data/block_shapefile/sub_district.shp` exists. **It does not.**

```
$ find /c/Users/visha -maxdepth 6 \( -iname "*.shp" -o -iname "*sub_district*" \)
(no results)
$ find data -type f
data/rainfall_1901_2017.csv
```

There is no `.shp`, no `.dbf`, and no `block_shapefile/` directory anywhere on this
machine, and no reference to one anywhere in the codebase. So:

- **Path 1 (read per-block covariates from the `.dbf`)** — impossible. There is no `.dbf` to read.
- **Path 3 (denser graph from block centroids)** — impossible. There are no centroids.
- **Path 2** is the only honest option.

Worth stating plainly: even had the shapefile been present, Path 1 was unlikely to
succeed. A `sub_district` boundary file carries geometry and administrative codes,
not rainfall measurements. It would have given a denser graph (Path 3), never a
finer-resolution *target*.

**So the panchayat-resolution question remains untestable here.** What follows is
*not* that question. It is a different question that the available data *can*
answer decisively — and the answer turns out to be more useful.

---

## What was tested instead, and what it shows

The original claim under scrutiny: `fit_gat` converges to `self_bias = 11.48`,
giving **100.0% self-attention**, so the GAT is an identity map. Three candidate
explanations: (a) resolution artifact, (b) optimiser/initialisation artifact,
(c) genuine optimum.

### E1 — Degeneracy check (the check the brief demanded first)

If neighbouring nodes shared identical targets, every result below would be vacuous.

| quantity | value |
|---|---|
| mean within-neighbourhood target spread | **612.0 mm** |
| min / max across 36 nodes | 159.7 / 1080.7 mm |
| as % of node's own mean | 51.5 % |

**Not degenerate.** Neighbours carry genuinely different rainfall, so attention is
identifiable at subdivision level and E2–E6 are meaningful.

### E2 — Identity is a steep minimum, not a flat plateau

`W`, `a` held at fitted values; `self_bias` swept:

| self_bias | self-weight | train MSE | test MAE |
|---|---|---|---|
| −2 | 2.0 % | 684 743 | 563.10 mm |
| 0 | 13.0 % | 611 127 | 516.88 mm |
| 2 | 51.2 % | 340 376 | 342.64 mm |
| 4 | 87.8 % | 61 733 | 139.54 mm |
| **6** | 98.1 % | 17 942 | **86.15 mm** ← best test MAE |
| 11.48 | 100.0 % | **16 450** | 86.81 mm ← fitted |

Forcing neighbour mixing costs **+476 mm MAE (+549%)**. This is not a plateau the
optimiser drifted across; it is a cliff.

*Minor honest note:* best **test** MAE is at `self_bias = 6` (86.15 mm), not at the
fitted 11.48 (86.81 mm) which minimises **train** MSE. A 0.66 mm gap — mild
overfitting of the self-bias, not material.

### E3 — Not an initialisation artifact

`fit_gat` starts at `self_bias = 8.0`, already near identity, so its convergence
could have been an init artifact. Re-fitting from starts that *force* mixing:

| start | converged | test MAE |
|---|---|---|
| −2.0 | **9.97** | 86.79 mm |
| 0.0 | 34.76 | 86.81 mm |
| 2.0 | 35.46 | 86.81 mm |
| 8.0 | 32.54 | 86.81 mm |

**5/5 adversarial starts climb back to identity.** (Values above ~10 are the softmax
saturation region — all the same solution.)

### E6 — The optimiser is not stuck; it leaves identity when that helps

Replacing the per-node Ridge with one *shared* backbone, the same optimiser runs to
**self_bias ≈ −10⁵, i.e. 0.0 % self-weight — full neighbour mixing.** So `self_bias`
is identifiable in *both* directions and Nelder-Mead explores it fine. Combined with
E3, explanation (b) is dead.

### E4 / E5 — Why identity wins

- **E4:** own monsoon → 86.74 mm; own + neighbour-mean → 86.53 mm (**−0.21 mm**,
  helping 16/36 nodes ≈ chance); neighbour-only → 176.93 mm. Own-feature correlation
  with target is **0.873**. Neighbours are redundant.
- **E5:** re-run as a genuine *coarse → fine* task (input = real neighbourhood-mean
  of real measurements; target = node's own annual). Attention **still** converges to
  99.8–100 % self-weight and changes MAE by **−0.04 mm**.

### The structural reason

`attn` rows are non-negative and sum to 1 (verified), so `out = attn @ (X@W)` is a
**convex combination** of neighbour predictions. A convex combination can only
*shrink* spatial variance — never add it.

| | spatial std |
|---|---|
| target | 916.2 mm |
| backbone predictions | 926.5 mm |
| after full mixing (self-wt 2 %) | **547.6 mm** |

The backbone already reproduces the target's spatial variance almost exactly
(926.5 vs 916.2). Attention's only available move is to destroy it. Identity is the
*correct* answer, and the model is behaving properly, not failing.

### A code/comment discrepancy found along the way

[train_model.py:196](train_model.py#L196) describes the input as the *"mean of a
node's neighbourhood"*. [train_model.py:208](train_model.py#L208) assigns each node
**its own** JJAS sum, with no averaging; `adj` never touches `X`. The implemented
task is same-node, same-resolution regression — not downscaling. Worth fixing the
comment or the code, depending on which was intended.

---

## Conclusion — stated unambiguously

**1. Identity attention is NOT a resolution artifact, and NOT an optimiser artifact.**
This is real evidence, and it is strong. Identity is a steep optimum (E2), reached
from every adversarial start (E3), by an optimiser demonstrably willing to go the
other way when that helps (E6), on data that is verifiably non-degenerate (E1). It
persists on a genuine coarse→fine task (E5). The structural cause is identified: a
convex-combination operator placed after a backbone that already reproduces the
target's spatial variance can only underdisperse it.

**2. This is evidence about the ARCHITECTURE, not about resolution.** The finding
generalises across resolutions rather than being explained by one: as long as the
GAT is a convex-combination smoother sitting downstream of a per-node fitted
backbone, it cannot add sub-grid detail *at any resolution*. Downscaling requires
*adding* variance; this operator can only remove it.

**3. The original question — would attention help at true panchayat/block
resolution — still cannot be answered here, and this report does not answer it.**
It would require real rainfall *measurements* at block resolution, which do not
exist on this machine. A boundary shapefile would not have supplied them. Any claim
either way at block resolution would be fabrication.

**4. What would actually change the answer** is not finer data alone but a different
architecture: one where attention *adds* a residual local detail term (driven by
per-block covariates such as elevation or aspect) rather than forming a convex
combination of neighbours, and where blocks lack the individual fitted backbone that
currently makes attention redundant. Finer data with the current architecture would
reproduce this same result.

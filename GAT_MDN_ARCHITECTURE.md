# GAT + MDN architecture — SIH26074

**Date:** 2026-09-08 · **Design only. Not implemented — the real forecast data is not yet
acquired ([REAL_DATA_AUDIT.md](REAL_DATA_AUDIT.md) §7).**

---

## 1. What this design has to fix

Four measured findings constrain it. Ignoring any of them repeats a known failure.

**(a) The convex-combination trap — the reason the earlier GAT could not work.**
A standard GAT computes `h_i = Σ_j α_ij · W h_j` with `Σ_j α_ij = 1`, `α_ij ≥ 0`. If the
node features are rainfall values and `W ≈ I`, the output is a **weighted average of the
neighbourhood**, so it is bounded by the neighbourhood min and max and its variance can only
**shrink**. A downscaler whose output cannot leave the range of its inputs cannot add
fine-scale structure. **This is arithmetic, not a tuning problem.**

**(b) Terrain transfers weakly, and only as terrain.** Against real gauges, terrain gave
~1% of MAE and failed leave-region-out (+383 mm Ghats→interior in the annual experiment).

**(c) Atmospheric state helped across space and *hurt* across time** (D−B: −0.19 spatial,
**+0.20 temporal, +0.26 spatiotemporal**). Time-varying reanalysis did not deliver regime
information that generalises.

**(d) IDW beats every physical model where a nearby gauge exists** — 36–53% better on daily
rainfall. Any claim must be measured against it, and its deployment limits stated.

---

## 2. Architecture

```
   Block forecast B_b            Panchayat static X_p         Forecast-time X_fc
   (real NWP, aggregated)        (terrain, 30 m–900 m)        (at gauge, lead-tagged)
          │                              │                            │
          └──────────────┬───────────────┴────────────────────────────┘
                         ▼
                 node feature  x_p = [X_p , X_fc , B_b , (B_b × X_p) ]
                         │
                         ▼
        ┌────────────────────────────────────────────┐
        │  GAT over the real spatial graph E         │
        │  residual-style, NOT convex averaging      │
        │     h_i = x_i W_self  +  Σ_j α_ij (x_j − x_i) W_nb     │
        └────────────────────────────────────────────┘
                         │  h_p
                         ▼
        ┌────────────────────────────────────────────┐
        │  MDN head: K mixture components            │
        │  π (softmax), μ (real), σ (softplus)       │
        └────────────────────────────────────────────┘
                         │
                         ▼
          r_p ~ Σ_k π_k · N(μ_k, σ_k²)      residual distribution
          y_p = B_b + r_p                    Panchayat rainfall, clipped at 0
```

### 2.1 The graph `E` — real, and deliberately not a rainfall graph

Nodes are Panchayat gauges. Edges are built from **real geography only**:

- k-nearest neighbours (k ≈ 8) by great-circle distance, **plus**
- an edge to every co-block node (real `Block Code`), so the block is a connected subgraph.

Edge attributes: distance, bearing, **elevation difference**, and whether the neighbour is
in the same block.

**No edge weight is derived from observed rainfall**, correlation, or any target statistic.
An edge built from rainfall similarity is a target-derived feature and would leak.

### 2.2 Why the GAT is written as a difference

```
h_i = x_i W_self  +  Σ_j α_ij (x_j − x_i) W_nb
```

The neighbourhood term is a sum of **differences**, not of values. It is zero when the
neighbourhood is homogeneous and grows with local contrast, so the output is **not** a convex
combination and **is not bounded by the neighbour range**. This is the specific fix for
finding (a) — the mechanism the previous formulation lacked.

Attention `α_ij` is computed from edge attributes and node features (never from the target).
Multi-head, 2 layers. Deeper risks smoothing everything back toward the block mean.

### 2.3 Why an MDN, and not a single number

Daily rainfall is **56.6% zeros**, strongly right-skewed, with a 940 mm maximum. A Gaussian
point predictor is the wrong likelihood; minimising MSE against such a target drives
predictions toward a conditional mean that is almost never observed.

`K = 3` components, fitted by negative log-likelihood. A deliberate structure:

- one **narrow, near-zero** component for dry days,
- one **moderate** component for ordinary rain,
- one **wide, heavy** component for extremes.

This is a hypothesis about what the mixture will learn, **not a constraint imposed on it**,
and §5 says how it will be checked rather than assumed.

Rainfall is non-negative: `y = max(0, B + r)`. The censoring is applied identically to every
model, baselines included, and is accounted for in the likelihood rather than only clipped
at output.

---

## 3. Two formulations, both to be tested

| | Target | Rationale |
|---|---|---|
| **Residual** (preferred) | `r = obs − block_fc` | keeps the real forecast as the backbone; the network only learns the *fine-scale correction*, which is the actual SIH26074 task |
| **Direct** | `y = obs` | control. If direct beats residual, the block forecast is adding little and that must be reported, not hidden |

The brief requires testing both. The residual form is preferred **a priori** because it makes
the decomposition explicit and auditable, not because it is expected to win.

---

## 4. Baselines — the model must beat all of them

| | Model | Why it is here |
|---|---|---|
| **A0** | raw block forecast | the thing being improved |
| **A1** | calibrated block forecast (offset + linear, fitted **in-fold**) | in the last phase **74.8%** of an apparent gain was pure bias correction; A1 removes that illusion |
| **A2** | **IDW from training gauges** | the strongest honest competitor. It beat every physical model by 36–53% |
| **B** | block forecast + ridge on terrain + forecast features | the non-neural physical residual model |
| **C** | GAT, deterministic residual | isolates the graph's contribution |
| **D** | **GAT + MDN** | the full model |

**D must be compared against A2, not only against A0.** A model that beats a weak baseline
and loses to interpolation has not solved the problem.

**One honest asymmetry to report, not to exploit:** IDW needs a nearby gauge with a *current
observation*. In real-time forecasting at a Panchayat with no gauge, IDW is not available —
but neither is it a fair claim that the model "beats IDW" if it doesn't. The correct framing:
report both, and state that the operational value of GAT+MDN lies precisely where IDW cannot
be applied.

---

## 5. Evaluation — point **and** probabilistic

| Metric | Purpose |
|---|---|
| MAE, RMSE, bias, correlation | point accuracy |
| **CRPS** | the primary probabilistic score |
| **NLL** | likelihood fit |
| **PIT histogram** | calibration — flat is calibrated |
| **Interval coverage** at 50/80/90/95% | does a 90% interval contain truth 90% of the time? |
| **Reliability for heavy rain** at real observed thresholds (10/25/50/100 mm) | does "40% chance of >50 mm" verify at 40%? |
| **Spatial variance recovery** | does within-block variance approach observed variance, or collapse to the block mean? |

**No uncertainty claim will be made unless PIT and coverage are actually measured.** Thresholds
use **real observed events** only.

Spatial variance recovery is the direct test of finding (a): if predicted within-block
variance is far below observed, the model is still smoothing, whatever its MAE says.

---

## 6. Anti-memorisation

**Banned as inputs:** station ID, GP code, block code, district code, any categorical
location identifier, raw lat/lon as identity, per-station rainfall history or climatology,
target-derived edge weights, any field postdating `valid_date`.

Identifiers are used **only** to build the graph, aggregate to blocks, and define holdout
groups — never as features. Enforced in code, raising on violation, as in
`TERRAIN_FLOW_TEST.py` and `KARNATAKA_OBSERVED_TARGET_TEST.py`.

**A specific risk this architecture creates.** A GAT can memorise a location through its
*graph position* even without ID features: a node with a distinctive neighbourhood signature
is identifiable. Two mitigations, both required:

1. **Spatial holdout removes whole blocks/regions**, so a memorised neighbourhood is not
   available at test time.
2. **A node-shuffle permutation control** — permute node features across nodes while keeping
   the graph fixed. If performance survives, the model is exploiting graph position rather
   than features, and the result is rejected.

---

## 7. Training

Fitted **inside training folds only**: normalisation statistics, A1 calibration, and every
hyperparameter. Chronological split declared before fitting. Early stopping on the
**validation** years, never the test years. Fixed seed. Compact model — roughly 2 GAT layers,
64–128 hidden units, K = 3 — because the sample is ~560k rows across ~1,000 nodes and 5
seasons, and a large model would memorise the node set.

**No large hyperparameter search.** At most one controlled variation per design choice, as in
every previous phase.

---

## 8. What would count as success

All of the following, or the result is a failure:

1. Beats **A0** and **A1** under spatial, temporal **and** spatiotemporal holdout.
2. Beats or matches **A2 (IDW)** where gauges are dense — or, if not, states plainly that the
   value is confined to gauge-free Panchayats.
3. Beats **B** — the graph must earn its complexity over a plain ridge.
4. **D beats C** on CRPS/NLL — the mixture must earn its complexity over a point estimate.
5. **Calibrated**: PIT approximately flat, interval coverage within a few points of nominal.
6. **Recovers within-block variance** rather than collapsing to the block mean.
7. Survives the node-shuffle control.
8. Improvement is broad across blocks, not carried by a few nodes.

**A small MAE improvement with poor calibration is not a success.** Nor is a well-calibrated
model that adds nothing over the block forecast.

---

## 9. Status

**Not implemented, and will not be until real forecast data is on disk.** Building this on
observations alone — pretending an observation is a forecast, or generating forecasts to
train against — is precisely what the brief prohibits and what the audit's PARTIAL decision
exists to prevent.

Prerequisites: acquire the archived forecast for ~1,000 gauges × 5 JJAS seasons; decide the
block-forecast question (audit §7); verify `GP Code` against LGD.

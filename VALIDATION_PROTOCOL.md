# Validation protocol — SIH26074

**Date:** 2026-09-08 · Fixed **before** any GAT+MDN model is fitted.
Companion to [GAT_MDN_ARCHITECTURE.md](GAT_MDN_ARCHITECTURE.md)

Every split below uses **real observations** and **real forecast events**. No row is
synthetic, and no split is chosen after seeing results.

---

## 1. The rule that governs everything

> **Never randomly split individual rows.**

A random split would put the same station, the same block and the same rain event on both
sides. The model would then be scored on interpolating between things it has already seen —
which is not the SIH26074 task. The task is a Panchayat with **no gauge**, on a **future**
day.

Two failures in this project came from exactly this class of error, and both are the reason
the protocol below is this strict:

- **The 2° temporal-holdout gain** in the terrain-flow phase: covariates were time-invariant,
  so a cell present in both train and test let the model fit a per-cell offset. The gain
  inverted under spatial holdout.
- **The IDW self-inclusion bug** in the atmospheric phase: under a temporal split every
  station appears in training on other days, so each test station became its own
  zero-distance neighbour. It reported **MAE 0.010, correlation 1.000** — impossible, which
  is the only reason it was caught.

---

## 2. The four regimes

### 2.1 Temporal holdout — unseen time

**Chronological, declared before fitting:**

| | Years |
|---|---|
| Train | **2021–2022** |
| Validate | **2023** |
| **Test** | **2024–2025** |

Never a random split of dates. Early stopping and every hyperparameter use **2023 only**.
**The test years are touched exactly once, at the end.**

*Constraint:* the forecast archive begins in 2021 (audit §3.2), so only 5 JJAS seasons exist.
This is a thin temporal sample and it will be stated as a limitation, not hidden.

### 2.2 Spatial holdout — unseen location

5-fold CV over **contiguous 0.5° blocks** of stations (~87 blocks in Karnataka). Whole blocks
move together; a station is never split from its immediate neighbourhood.

### 2.3 Block holdout — unseen administrative block

5-fold CV over the **229 real `Block Code` groups**. Every gauge in a held-out block is
removed from training, including its graph edges.

This is the most faithful proxy for the deliverable: *"forecast for the Panchayats of a block
where we have no gauges."*

### 2.4 Spatiotemporal holdout — unseen location **and** unseen time

Held-out blocks **and** held-out years, simultaneously: train on 2021–2022 in blocks A–D,
test on 2024–2025 in block E.

**This is the decisive regime.** It is the closest available proxy to *"new Panchayat, future
weather"*, and the headline result must be quoted from it.

---

## 3. Leak-proofing each split

| Requirement | How |
|---|---|
| Normalisation fitted in-fold | means/scales from training rows only |
| Calibration (A1) fitted in-fold | offset and linear coefficients from training rows only |
| **Graph edges to held-out nodes removed** | a held-out node must not appear in any training node's neighbourhood |
| **IDW excludes the target station by index** | not by distance — co-located gauges would defeat a distance threshold |
| No feature postdates `valid_date` | asserted per row |
| Hyperparameters chosen on validation only | test years used once |

**Graph-edge removal is specific to this phase and is easy to get wrong.** In a GAT, leaving
an edge from a training node to a held-out node lets the held-out node's features — and
through message passing, information correlated with its target — reach the training loss.
Held-out nodes are deleted from the graph, not merely from the loss.

---

## 4. Baselines, scored identically in every regime

**A0** raw block forecast · **A1** calibrated block forecast · **A2** IDW from training
gauges · **B** ridge on terrain + forecast features · **C** GAT deterministic · **D** GAT+MDN

All share the same folds, the same rows, the same clipping at zero, and the same metrics.

**The reference is the best baseline, not a chosen one.** In the atmospheric phase the *raw*
coarse field beat its own linear recalibration on a 56.6%-zero target, so quoting "vs
calibrated" alone would have inflated the result by ~0.9 mm/day. Report `vs A0`, `vs A1`,
`vs A2` — and lead with the strongest.

---

## 5. Metrics

**Point:** MAE, RMSE, bias, correlation.
**Probabilistic:** CRPS, NLL, PIT histogram, interval coverage at 50/80/90/95%.
**Event-based, on real observed thresholds:** reliability and Brier score for >10, >25, >50,
>100 mm/day.
**Structural:** within-block variance recovery — predicted vs observed.

Reported **per lead time (1–7 days)**. A downscaler that helps at day 1 and not at day 5 is a
different product from one that helps throughout, and the difference must be visible.

---

## 6. Controls that must pass

| Control | Rejects |
|---|---|
| **Spatial permutation** — shuffle a feature across stations | feature carries no spatial information |
| **Temporal permutation** — shuffle whole days | feature carries no temporal information |
| **Node shuffle** — permute node features, keep the graph | the GAT is exploiting **graph position** as identity rather than features |
| **Banned-feature guard** | any identifier reaching the model; raises in code |

The node-shuffle control is new to this phase and necessary: a GAT can memorise a location
through its neighbourhood signature without ever seeing an ID.

Permutation p-value: `p = (#{scrambled ≤ real} + 1) / (n + 1)`; low p = real signal.

**Statistical significance is not sufficient.** In the atmospheric phase `w_orog_day` reached
p = 0.048 while improving MAE by **0.002 mm/day** — significant and meaningless. A result
must be both significant **and** materially large.

---

## 7. Replication

A result counts only if it survives:

- **both** spatial regimes (0.5° blocks and administrative blocks),
- the spatiotemporal regime,
- a change of fold seed,
- and reporting per lead time.

Previous phases produced two apparent breakthroughs that evaporated on replication — a
7.13 mm gain at one coarse-unit size, and a permutation pass at 2° that reversed at 1° and
0.5°. Single-configuration results are not reported as findings.

---

## 8. Declared in advance

- Splits, folds and the chronological boundary: **this document**.
- Success criteria: [GAT_MDN_ARCHITECTURE.md](GAT_MDN_ARCHITECTURE.md) §8.
- Metrics: §5 above.

Nothing here may be revised after seeing test results. If a change becomes necessary, it is
recorded as a change, with the reason, and the original result is reported alongside.

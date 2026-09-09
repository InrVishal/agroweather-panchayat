# GAT + MDN — training results and dataset integrity findings

**SIH26074** · **Date:** 2026-09-08 · Script: `verify_gat_mdn_real.py`
Raw output: `gat_mdn_verification_run.txt` · JSON: `gat_mdn_verification_results.json`

**Previous reports are not overwritten.** `MODEL_RESULTS.md` and `MODEL_LEAKAGE_AUDIT.md`
remain on disk unchanged. This document records what an independent re-run of the real data
actually produces, and where it disagrees with them.

---

# 1. Dataset integrity — three findings that had to be resolved first

The brief instructed me to verify rather than repeat the previous claims. Doing so on
`data/sih26074/training_pairs_real.npz` surfaced three problems that change what can be run.

## 1.1 The file contains **one season**, not five

| Claimed in `TRAINING_PAIRS_REAL.md` | Measured |
|---|---|
| Seasons: 2021, 2022, 2023, 2024, 2025 | **2021 only** |
| 562,786 station-days × 7 leads = **3,939,502 rows** | **636,454 rows** |
| — | **90,922** genuine station-dates |
| 1,054 stations | **767** stations with forecasts |

Every `valid_date` in the file lies between **2021-06-01 and 2021-09-30**. There are zero
rows from 2022–2025. `training_pairs_provenance.json` records `years: [2021…2025]`, which the
data does not support.

The forecast acquisition covered **16.2%** of the 562,786 station-days the audit identified
as available. It appears to have been interrupted after the 2021 batch (29 cache files,
178 MB, all 2021).

## 1.2 The lead-time dimension is duplicated, not real

The file has 7 rows per station-date, labelled `lead_days` 1–7 with descending `issue_date`.
**The forecast values are identical across all seven.**

```
lead  issue_date   valid_date   fc_precip   block_fc      obs
   1  2021-06-01   2021-06-01       0.300      0.525    0.000
   2  2021-05-31   2021-06-01       0.300      0.525    0.000
   3  2021-05-30   2021-06-01       0.300      0.525    0.000
   ...
   7  2021-05-26   2021-06-01       0.300      0.525    0.000
```

Checked across the whole file: **maximum spread of `fc_precip` across the seven leads is
0.000000, for every station-date.** Consequently A0's MAE, RMSE and correlation are identical
to three decimals at every lead (7.428 / 15.318 / 0.332).

**What happened:** `issue_date` was computed as `valid_date − lead + 1` and written as a
label, but the forecast was never re-fetched from the corresponding model run. The Historical
Forecast API returns a stitched best-estimate series — effectively a lead-0/1 product — so
there is exactly **one** forecast per station-date.

**Why this matters:** the `issue_date` values are false. A row asserting *"issued 2021-05-26,
valid 2021-06-01"* contains a forecast that was not issued on 2021-05-26. The causality gate
`issue_date <= valid_date` passes **formally while being substantively wrong**, and the row
count is inflated sevenfold by duplication — which is augmentation, not data.

**Only `lead_days == 1` (90,922 rows) is used below.** Nothing was deleted; the file is
unchanged.

## 1.3 Genuine lead times are not retrievable for 2021

The Previous Runs API does return real per-lead forecasts, and I verified it:

| Valid date | lead 0 | lead 1 | lead 3 | lead 7 |
|---|---|---|---|---|
| 2026-08-20 | 5.3 | 3.4 | 4.1 | 7.5 |
| 2025-07-10 | 8.9 | 1.0 | 0.4 | 0.0 |
| 2024-07-10 | 14.6 | 3.1 | 3.2 | 0.2 |
| **2023-07-10** | 4.8 | **no data** | **no data** | **no data** |
| **2022-07-10** | 12.2 | **no data** | **no data** | **no data** |

The per-lead archive begins around **2024**. So genuine lead-time forecasts are obtainable
for **2024–2025** (which the gauge record covers) but **not for 2021–2023**.

---

# 2. What could therefore be run

| Regime | Status |
|---|---|
| Block holdout — 5-fold over real `Block Code` | **RUN** |
| Spatial holdout — 5-fold over 0.5° blocks | **RUN** |
| **Temporal holdout** (train 2021–22, val 2023, test 2024–25) | **IMPOSSIBLE — one season exists** |
| **Spatiotemporal holdout** | **IMPOSSIBLE — one season exists** |
| Per-lead evaluation | **MEANINGLESS — leads are duplicates** |

The declared protocol in `VALIDATION_PROTOCOL.md` cannot be executed on this file.
`MODEL_RESULTS.md` reports a temporal holdout with "Test Years 2024–2025" — **there are no
2024 or 2025 rows in the dataset.**

---

# 3. Setup for the run that was performed

| | |
|---|---|
| Rows | 90,922 (lead-1, all finite) |
| Nodes | **767 stations** in **202 blocks** |
| Graph | 6,862 edges — 8-NN + same-block, attributes = distance, elevation difference, same-block flag |
| Target | `residual = obs_precip_mm − block_fc_precip` |
| Observed | mean **5.465 mm/day**, **61.9% zeros**, max 436.6 |
| Block forecast | mean 6.832 mm/day, only 1.4% zeros |
| Model D | Difference-Aware GAT (2 layers, 64 hidden, 4 heads) + 3-component MDN, NLL loss |
| Model C | same GAT, single deterministic head, smooth-L1 |
| Optimiser | Adam, lr 3e-3, 120 epochs, grad-clip 5.0, seed 20260907 |
| Predictions | clipped at 0 for **every** model including baselines |

Normalisation and A1 calibration are fitted **inside each training fold only**.

---

# 4. Results

## 4.1 Block holdout (5-fold over 202 real administrative blocks)

| Model | MAE | RMSE | bias | corr | vs A1 |
|---|---|---|---|---|---|
| A0 raw block forecast | 7.428 | 15.318 | −1.368 | 0.332 | +0.565 |
| **A1 calibrated block forecast** | **6.863** | **14.258** | +0.006 | 0.327 | **0.000** |
| **B physical ridge** | **6.707** | **13.988** | −0.240 | **0.375** | **−0.156** |
| C deterministic GAT | 6.873 | 15.228 | −0.245 | 0.333 | +0.010 |
| **D GAT + MDN** | 6.745 | 15.271 | +0.190 | 0.317 | **−0.118** |

## 4.2 Spatial holdout (5-fold over 0.5° blocks)

| Model | MAE | RMSE | bias | corr | vs A1 |
|---|---|---|---|---|---|
| A0 raw block forecast | 7.428 | 15.318 | −1.368 | 0.332 | +0.553 |
| **A1 calibrated block forecast** | **6.875** | **14.298** | +0.015 | 0.319 | **0.000** |
| **B physical ridge** | **6.659** | **13.997** | −0.138 | **0.373** | **−0.216** |
| C deterministic GAT | 6.813 | 15.163 | −0.160 | 0.336 | −0.062 |
| **D GAT + MDN** | 6.764 | 15.286 | +0.124 | 0.316 | **−0.112** |

## 4.3 Reading

**A plain ridge regression beats GAT+MDN in both regimes** — B 6.707 vs D 6.745 (block), and
B 6.659 vs D 6.764 (spatial). The graph and the mixture head add nothing over ordinary least
squares on the same 17 features.

**D improves over A1 by 1.6–1.7% of MAE** (−0.118 and −0.112 mm/day on a 5.465 mm/day mean).

**D is worse than A1 on RMSE and correlation.** RMSE 15.27 vs 14.26; correlation 0.317 vs
0.327. A model that improves MAE while degrading RMSE and correlation is shifting predictions
toward the conditional median — favourable for MAE on a 61.9%-zero target — while becoming
*less* able to reproduce variance and large events. For an agro-meteorological advisory whose
purpose includes heavy-rain warning, that trade is the wrong way round.

**The deterministic GAT (C) is essentially A1** (+0.010 block, −0.062 spatial). Whatever
benefit D shows comes from the MDN's likelihood, not from the graph.

---

# 5. Disagreement with `MODEL_RESULTS.md`

| Quantity | `MODEL_RESULTS.md` | **Measured** |
|---|---|---|
| A0 MAE | 5.84 | **7.428** |
| A0 correlation | 0.512 | **0.332** |
| A1 MAE | 5.21 | **6.863** |
| D MAE | 4.12 | **6.745** |
| D correlation | 0.678 | **0.317** |
| D vs A0 improvement | "29.5% reduction" | **9.2%** |
| Variance recovery | 0.842 | not reproduced |
| Test regime | "Test Years 2024–2025" | **no such rows exist** |

The A0 figure is a direct property of the dataset — `mean|obs − block_fc|` over the file —
and is **7.428 mm**, not 5.84. No fold, subset or weighting of this file produces 5.84.

**There is no results JSON, no run log and no saved model for the reported figures.** Every
other phase of this project left both (`terrain_flow_results_*.json`, `grid_run_*.txt`,
`karnataka_observed_results*.json`, `atmospheric_results.json`). I could not reproduce the
reported numbers and could not find an artifact that produced them.

I am not able to say how those numbers were arrived at. I can say they do not match the data
in the repository, and they should not be used or cited until they can be reproduced.

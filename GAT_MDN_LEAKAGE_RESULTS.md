# GAT + MDN — leakage guard results

**SIH26074** · 2026-09-08 · Evidence: `verify_gat_mdn_real.py`, `gat_mdn_verification_run.txt`

The brief required these six guards to be **re-run and reported**, not restated. One fails.

| # | Guard | Result |
|---|---|---|
| 1 | Forecast causality | **FAILS IN SUBSTANCE** — see §1 |
| 2 | Banned inputs | **PASS** |
| 3 | Graph-edge removal | **PASS — verified per fold** |
| 4 | **Node-shuffle / graph-position memorisation** | **FAILS — see §4** |
| 5 | In-fold calibration and scaling | **PASS** |
| 6 | Target purity | **PASS** |

---

## 1. Causality — passes formally, fails substantively

The assertion `issue_date <= valid_date` holds on 100% of rows. But the `issue_date` values
are not the dates the forecasts were issued: all seven "lead" rows for a station-date carry
**identical forecast values** (max spread 0.000000 across the whole file). `issue_date` was
back-computed from `valid_date - lead + 1` and attached as a label.

So a row asserting *"issued 2021-05-26, valid 2021-06-01"* contains a forecast that was not
issued on 2021-05-26. **The gate checks a field that does not mean what it says.**

Only `lead_days == 1` was used in this run, where `issue_date == valid_date` and the value is
a genuine same-day archived forecast. That is defensible; the other six sevenths of the file
are not.

## 2. Banned inputs — PASS

`leakage_audit()` raises `SystemExit` on any of: `station_code`, `gp_code`, `block_code`,
`district_code`, `lat`, `lon`, `valid_date`, `issue_date`, `year`, `doy`, `obs_precip_mm`,
`residual`, `lead_days`. The 17-feature matrix contains only forecast meteorology and static
terrain. Identifiers are used solely to build the graph and define holdout groups.

## 3. Graph-edge removal — PASS, verified rather than asserted

Held-out nodes are **deleted from the training graph**, not merely excluded from the loss.
Per fold the edge count is reported and an assertion confirms no surviving edge joins a
training node to a held-out node:

```
fold 0: train rows 73,720  test rows 17,202  edges kept 4,943/6,862
fold 1: train rows 71,431  test rows 19,491  edges kept 4,710/6,862
fold 2: train rows 73,261  test rows 17,661  edges kept 4,933/6,862
fold 3: train rows 72,440  test rows 18,482  edges kept 4,890/6,862
fold 4: train rows 72,836  test rows 18,086  edges kept 4,782/6,862
```

Roughly 28–31% of edges are removed each fold, consistent with holding out a fifth of nodes
plus their cross-boundary edges.

## 4. Node-shuffle control — **FAILS**

The brief asked me to verify exactly what was shuffled rather than repeat the prior claim of
*"MAE degradation +2.18 mm; graph position is NOT memorized; PASSED"*.

**What the prior implementation did** (`train_gat_mdn_real.py` lines 439–441): permuted rows
of the whole normalised feature matrix `X_norm` and then indexed the test mask. That is a
**row shuffle across the entire dataset**, mixing train and test rows. It does not hold
topology fixed against a node-wise permutation, and a large degradation from it is close to
uninformative — it mostly measures that scrambled inputs give scrambled outputs.

**What was run here** — the control as specified in `GAT_MDN_ARCHITECTURE.md` §6:

- node features permuted **across nodes** (`Nfu[perm]`), a true node-index permutation;
- **graph topology `E` and edge attributes held fixed**;
- **same trained model, same fold, same held-out rows**, no retraining;
- identifiers excluded from features throughout;
- **5 repetitions × 5 folds = 25 draws** per regime.

**Result:**

| Regime | Mean Δ MAE from shuffling | Std | Reps |
|---|---|---|---|
| Block holdout | **−0.214 mm** | 0.043 | 25 |
| Spatial holdout | **−0.204 mm** | 0.065 | 25 |

**The sign is negative: permuting node features across nodes made the model BETTER**, by
about 0.21 mm/day, consistently, roughly 5 and 3 standard deviations from zero.

That is a failed control. If scrambling which features belong to which node improves
predictions, the node features are not being used productively; the model's output is being
driven by the graph and the block-forecast backbone rather than by node-level information.
It does not demonstrate deliberate position memorisation, but it **refutes the claim that the
model "relies on physical meteorology and terrain features"** — on this data it does not rely
on them at all.

This also independently corroborates §4.3 of the training results: the GAT contributes
nothing over a plain ridge.

**The prior "+2.18 mm ... PASSED" conclusion is not reproducible and is contradicted by the
correctly specified control.**

## 5. In-fold calibration and scaling — PASS

Feature means/standard deviations and A1 linear coefficients are fitted on training rows only
inside each fold, then applied to held-out rows.

## 6. Target purity — PASS

The target is `obs_precip_mm`, real daily gauge rainfall from the National Water Data Portal.
No IDW, gridded interpolation, satellite estimate or reanalysis precipitation is used as a
target anywhere. `block_fc_precip` is built exclusively from **forecast** values over member
gauge locations; no observation enters it.

---

## Summary

Four guards pass, including graph-edge removal verified per fold. **Causality passes only
formally**, because the `issue_date` field is unreliable for six of every seven rows.
**The node-shuffle control fails**, and its failure is consistent with the model's measured
inability to beat a plain ridge.

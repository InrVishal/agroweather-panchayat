# GAT + MDN — validation results

**SIH26074** · 2026-09-08 · Evidence: `gat_mdn_verification_run.txt`,
`gat_mdn_verification_results.json` · Detail: [GAT_MDN_TRAINING_RESULTS.md](GAT_MDN_TRAINING_RESULTS.md)

---

## 1. Which regimes could run

| Regime | Required by protocol | Status |
|---|---|---|
| Block holdout (5-fold, 202 real blocks) | yes | **RUN** |
| Spatial holdout (5-fold, 0.5° blocks) | yes | **RUN** |
| **Temporal holdout** | yes — *the primary regime* | **NOT RUN — dataset contains only JJAS 2021** |
| **Spatiotemporal holdout** | yes — *the decisive regime* | **NOT RUN — same reason** |
| Per-lead breakdown (day 1–7) | yes | **NOT RUN — the 7 leads are byte-identical duplicates** |

Two of the four required regimes, including the one `VALIDATION_PROTOCOL.md` names decisive,
**cannot be evaluated on this dataset at all**. No substitute was invented.

---

## 2. Required comparisons

`A0` raw block forecast · `A1` calibrated block forecast (**primary reference**) ·
`B` physical ridge · `C` deterministic GAT · `D` GAT + MDN

### Block holdout

| Comparison | Δ MAE (mm/day) | Δ % | Verdict |
|---|---|---|---|
| **D vs A1** | **−0.118** | **−1.7%** | marginal improvement |
| D vs A0 | −0.683 | −9.2% | mostly bias correction: A0→A1 alone is −0.565 |
| **D vs B** | **+0.038** | **+0.6%** | **D loses to a plain ridge** |
| D vs C | −0.128 | −1.9% | the MDN head, not the graph |

### Spatial holdout

| Comparison | Δ MAE (mm/day) | Δ % | Verdict |
|---|---|---|---|
| **D vs A1** | **−0.112** | **−1.6%** | marginal improvement |
| D vs A0 | −0.664 | −8.9% | again mostly calibration (−0.553) |
| **D vs B** | **+0.105** | **+1.6%** | **D loses to a plain ridge** |
| D vs C | −0.049 | −0.7% | small |

### The decomposition that matters

Of D's 9.2% gain over the raw forecast, **6.2 points come from in-fold linear calibration
(A0→A1) and only 1.7 points from everything the model adds.** Quoting "D vs A0" alone
overstates the model's contribution by roughly fivefold — the same illusion caught in the
Karnataka phase, where 74.8% of an apparent gain was pure bias correction.

---

## 3. RMSE and correlation move the wrong way

| Regime | | A1 | B | **D** |
|---|---|---|---|---|
| Block | RMSE | **14.258** | **13.988** | 15.271 |
| | corr | 0.327 | **0.375** | 0.317 |
| Spatial | RMSE | **14.298** | **13.997** | 15.286 |
| | corr | 0.319 | **0.373** | 0.316 |

**D has the worst RMSE and the worst correlation of any model tested, including the
uncorrected baseline it is meant to improve.** It buys a 1.7% MAE gain by shifting toward the
conditional median of a 61.9%-zero target, at the cost of variance and event skill.

For an agro-meteorological advisory whose value lies substantially in heavy-rain warning,
that is the wrong trade, and it is not visible if only MAE is reported.

---

## 4. IDW framing

IDW was **not** re-run here. Its role is fixed by the brief: an observational benchmark
answering *"what accuracy is possible when contemporaneous nearby observations exist?"* — not
a forecast method, not a target, never trained on.

From the daily atmospheric phase on the same gauge network, IDW reached **MAE 4.40–6.38**
against physical models' 9.43. It is far stronger **where a neighbouring gauge is reporting**.
It is **unavailable at forecast time for a Panchayat with no gauge**, which is precisely the
SIH26074 case. Both facts must be stated together; neither cancels the other.

---

## 5. Honest summary

- The model's advantage over the calibrated block forecast is **1.6–1.7% of MAE**.
- **A plain ridge on the same features beats it in both executable regimes.**
- It is worse than the baseline on RMSE and correlation.
- **The two regimes that would test genuine forecast generalisation could not be run.**

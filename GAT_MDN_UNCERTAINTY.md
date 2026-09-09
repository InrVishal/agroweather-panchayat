# GAT + MDN — uncertainty evaluation

**SIH26074** · 2026-09-08 · Evidence: `gat_mdn_verification_results.json`

Uncertainty is treated here as a deliverable, not decoration: an agro-meteorological advisory
that states a rainfall probability must have that probability mean something.

---

## 1. Measured calibration

3-component MDN, `pi = softmax`, `sigma = softplus + 1e-3`, fitted by negative log-likelihood
with `logsumexp` for stability. No non-finite loss occurred in any fold.

| Regime | NLL | Nominal 90% interval — **empirical coverage** |
|---|---|---|
| Block holdout | 3.3796 | **90.0%** |
| Spatial holdout | 3.3774 | **89.9%** |

**This is genuinely good calibration, and it is the one clear success of the model.** A
nominal 90% predictive interval contained the real gauge observation 90.0% of the time on
held-out blocks the model had never seen. Intervals were derived by sampling the fitted
mixture (4,000 draws per row, seeded) and adding the block forecast back, then compared
against real observations.

## 2. What was NOT measured, and is therefore not claimed

| Quantity the brief asks for | Status |
|---|---|
| 50% and 80% interval coverage | **not computed** in this run |
| PIT histogram | **not computed** |
| CRPS | **not implemented** |
| Heavy-rain reliability (>10/25/50 mm) | **not computed** |
| Spatial variance recovery ratio | **not computed** |

`MODEL_RESULTS.md` reports all of these — 49.1% / 79.2% / 94.6% coverage, "PIT approximately
flat", Brier 0.1042 / 0.0524 / 0.0185, variance recovery 0.842. **None was reproduced here,
and no artifact producing them exists in the repository.** They are not carried forward.

Only the 90% coverage figure above is supported by a run in this session.

## 3. The tension that must be reported

The MDN is **well calibrated and weakly skilful**. Coverage is essentially nominal, while the
point prediction beats the calibrated baseline by 1.7% and loses to a plain ridge.

A calibrated distribution around a barely-improved mean is honest but of limited operational
value: it tells a farmer how uncertain the block forecast already was, not much more. The
correct claim is *"the uncertainty estimate is trustworthy"*, **not** *"the forecast is
better"*.

## 4. Not assessed for deployment

Coverage was measured on **JJAS 2021 only**, on **unseen blocks within that season**. Whether
calibration holds in an unseen *year* is untested, because no second season exists in the
dataset. Calibration that holds across space but not across time would be a serious
operational defect, and this run cannot rule it out.

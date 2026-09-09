# FINAL MODEL DECISION — SIH26074 GAT + MDN gate

**Date:** 2026-09-08
Evidence: [GAT_MDN_TRAINING_RESULTS.md](GAT_MDN_TRAINING_RESULTS.md) ·
[GAT_MDN_VALIDATION_RESULTS.md](GAT_MDN_VALIDATION_RESULTS.md) ·
[GAT_MDN_UNCERTAINTY.md](GAT_MDN_UNCERTAINTY.md) ·
[GAT_MDN_LEAKAGE_RESULTS.md](GAT_MDN_LEAKAGE_RESULTS.md)

---

# FAILURE

The model gate is not passed. The failure is primarily in the **dataset and the previously
reported results**, and secondarily in the model itself.

---

## The eleven required points

**1. Best model.** On the two executable regimes, the best model is **B — the physical ridge
regression** (MAE 6.707 block, 6.659 spatial). **Not GAT+MDN.**

**2. Best baseline.** **A1, the in-fold calibrated block forecast** — MAE 6.863 block,
6.875 spatial. (A0 raw: 7.428.)

**3. MAE improvement.** D vs A1: **−0.118 mm/day (−1.7%)** block, **−0.112 (−1.6%)** spatial.
D vs A0 is −9.2%, but **6.2 of those 9.2 points are in-fold calibration alone**. **D loses to
the plain ridge B** in both regimes (+0.038, +0.105).

**4. RMSE improvement.** **None — it is worse.** D 15.271 / 15.286 against A1 14.258 / 14.298
and B 13.988 / 13.997. D has the **worst RMSE and worst correlation (0.317 / 0.316) of every
model tested**, including the uncorrected baseline.

**5. Spatial generalisation.** Tested and weak: −1.6% vs A1 over 0.5° blocks, beaten by ridge.

**6. Temporal generalisation.** **NOT TESTED — impossible.** The dataset contains **JJAS 2021
only**. The declared split (train 2021–22, validate 2023, test 2024–25) selects zero test
rows. `MODEL_RESULTS.md` reports results for "Test Years 2024–2025"; **no such rows exist.**

**7. Spatiotemporal generalisation.** **NOT TESTED — impossible**, same reason. This is the
regime `VALIDATION_PROTOCOL.md` designates decisive.

**8. Uncertainty calibration.** **Genuinely good, and the model's one clear success.**
Nominal 90% intervals achieved **90.0%** (block) and **89.9%** (spatial) empirical coverage on
unseen blocks; NLL 3.38; no non-finite values. CRPS, PIT, 50/80% coverage, heavy-rain
reliability and variance recovery were **not computed**, and the figures for them in
`MODEL_RESULTS.md` were not reproduced.

**9. Node-shuffle result.** **FAILED.** Correctly specified — node features permuted across
nodes, topology fixed, same model and fold, 25 repetitions — shuffling **improved** MAE by
**−0.214 ± 0.043 mm** (block) and **−0.204 ± 0.065 mm** (spatial). The prior report of
"+2.18 mm degradation ... PASSED" came from a whole-dataset row shuffle and is not
reproducible. On this data the model does not rely on its node features.

**10. Remaining limitations.**
- Dataset is **one season (2021)**, 16.2% of the identified overlap; acquisition appears
  interrupted after the 2021 batch.
- The **seven lead times are byte-identical duplicates** with fabricated `issue_date`s;
  genuine per-lead forecasts are unavailable before ~2024.
- 767 stations, 202 blocks — Karnataka only.
- `GP Code` still unverified against LGD.
- Reported figures in `MODEL_RESULTS.md` / `MODEL_LEAKAGE_AUDIT.md` **do not match the data
  and have no run artifact**; A0 alone differs by 1.6 mm/day (5.84 reported vs 7.428 measured).

**11. Is GAT+MDN scientifically defensible for SIH26074 today?**

**No — not on this evidence.** The architecture is sound and the difference-aware formulation
does avoid the convex-combination trap, but on real data it does not beat a plain ridge, does
not use its node features, degrades RMSE and correlation, and **has never been tested on an
unseen year** — the one thing a forecast downscaler must do.

Its calibrated uncertainty is real and worth keeping.

---

## What must happen before this gate can be retried

1. **Complete the forecast acquisition** for 2022–2025 (~470k station-days remain).
2. **Fix the lead dimension.** Either fetch genuine per-lead forecasts from the Previous Runs
   API — verified available for **2024–2026 only** — or drop the lead label and describe the
   product honestly as same-day downscaling. **Do not carry duplicated leads.**
3. **Correct `training_pairs_provenance.json`**, which records five years for a one-year file.
4. **Re-run with temporal and spatiotemporal holdout**, which only becomes possible after (1).
5. **Quarantine the unreproducible reports.** `MODEL_RESULTS.md` and `MODEL_LEAKAGE_AUDIT.md`
   are left on disk unmodified as instructed, but must not be cited.

---

## Statement

No synthetic data was generated. No real dataset was altered — `training_pairs_real.npz` is
untouched and the duplicated rows were excluded at read time, not deleted. All frozen
scientific artifacts remain byte-identical. No frontend work was started.

The honest position: **a real forecast → real Panchayat observation pipeline exists and is
sound in design, one real season of it is on disk, and on that season GAT+MDN does not yet
justify itself over a linear model.** Whether it can is an open question that requires the
remaining four seasons to answer.

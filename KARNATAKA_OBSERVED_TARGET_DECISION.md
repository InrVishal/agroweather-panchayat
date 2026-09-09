# Karnataka observed-target experiment — decision

**Date:** 2026-09-08 · Evidence:
[KARNATAKA_OBSERVED_TARGET_RESULTS.md](KARNATAKA_OBSERVED_TARGET_RESULTS.md) ·
[KARNATAKA_OBSERVED_TARGET_EXPERIMENT.md](KARNATAKA_OBSERVED_TARGET_EXPERIMENT.md) ·
[KSNDMC_DATASET.md](KSNDMC_DATASET.md) · [KSNDMC_QC.md](KSNDMC_QC.md)

---

# FAIL — PHYSICAL SIGNAL DOES NOT TRANSFER TO OBSERVED STATIONS

Two of seven predeclared acceptance criteria pass. A PASS required all seven.

---

## The answer to the question that was actually asked

> **Did the previous failure come from the physics, or from the way the IMD target was
> constructed?**

**Both — and the physics is the larger part.**

The target was genuinely part of the problem. Against the interpolated IMD grid, terrain
models were **consistently worse than doing nothing** (+4.79 / +9.87 / +4.57 mm across three
coarse-unit sizes) and **never once beat IDW**. Against real gauges, with the identical
features and estimator, they are **consistently better than the calibrated coarse baseline**
(−7.45 / −3.72 / −3.54 mm) and IDW's total dominance is broken — it now loses one of the two
comparisons. **That sign reversal is real and it is evidence the target mattered.**

Two further measurements point the same way:

- The IMD gridded product runs **127 mm wetter** than the gauges beneath it (MAE 173 mm over
  248 cells), so much of what looked like model error against the grid was the grid's own
  bias.
- The windward–leeward contrast is **+130 mm in the gridded product** but only **+19.6 mm in
  the gauges it is built from**. The interpolated field exaggerates the orographic pattern
  roughly sevenfold — consistent with an IDW kernel with directional weighting smearing a
  few coastal stations across many cells.

**But fixing the target did not rescue the hypothesis.** What emerges is small and fragile:

- **3.1% of MAE.** −7.45 mm against a within-cell deviation std of 328 mm.
- **Every flow-relative covariate fails permutation.** `w_orog` (p = 0.268), `upslope`
  (0.268), `aspect_cos` (0.073), `aspect_sin` (0.902), `slope_mag` (0.610), `land_fetch`
  (0.585). The terrain × monsoon-flow hypothesis specifically finds **no support** in
  observed data. Only plain `elev_mean` and `upwind_rise_100` survive, worth 1.3% of MAE.
- **It does not replicate.** At 0.25° blocks model D is *worse* than the calibrated
  baseline; at 0.5° it is 7.45 mm better; at 1.0°, 3.54 mm. The best model changes with the
  block size.
- **It does not transfer between regions.** Trained on the Ghats and applied to the interior:
  **+383 mm worse than doing nothing.**
- **It loses to interpolation where it counts.** On leave-cell-out — predicting stations in
  cells with no gauge, the panchayat case — IDW beats it by 3.82 mm.
- **It is not broad.** 52.6% of stations helped, barely better than chance; the top 1% of
  stations carry 66% of the gain; the improvement is in the **plains** and the loss is in
  the **hills**, backwards for an orographic hypothesis.

**A 3% improvement that reverses under a change of block size, vanishes under a change of
region, rests on 1% of stations, and is absent for every flow covariate is not a physical
signal. It is noise with a favourable average.**

---

## A deviation from the brief's prescribed wording, and why

Phase 16 specifies the conclusion *"The previous failure was not primarily an artifact of
the IMD gridded target."* The measurements do not support that sentence as written. The
target **was** an artifact-generating process, demonstrably: the sign of the terrain-vs-coarse
comparison reverses when it is replaced, and the orographic contrast in the grid is seven
times what the underlying gauges show.

The accurate statement is:

> **The IMD gridded target was masking a small genuine terrain effect, and that effect is
> far too small, too unstable and too regionally specific to support fine-scale prediction.
> The tested physical covariates do not provide sufficient transferable information for
> fine-scale spatial rainfall prediction.**

The operational conclusion Phase 16 draws is unchanged, and is adopted in full.

---

## Criteria

| # | Criterion | |
|---|---|---|
| 1 | Beats coarse-only on spatially held-out stations | **PASS** (−7.45 mm, 3.1%) |
| 2 | Survives geographic block holdout | **FAIL** (reverses at 0.25°; +383 mm leave-region-out) |
| 3 | Survives permutation | **FAIL** (all flow covariates; only elevation passes) |
| 4 | Not carried by a few stations or one region | **FAIL** (top 1% = 66% of gain; 52.6% helped) |
| 5 | No location identity | **PASS** |
| 6 | Adds information beyond IDW | **FAIL** (+3.82 mm on leave-cell-out) |
| 7 | Physically interpretable | **PARTIAL** (right sign, 19.6 mm, no steepness dependence) |

---

## Limits on this result — it is not the last word

Stated because they cut against the conclusion, not for it:

1. **One year (2023), and a monsoon-deficient one.** No temporal holdout, and no averaging
   across years to separate the persistent orographic pattern from a single season's noise.
   **This reduces power against the hypothesis.** A real terrain effect could be partly
   buried in one year's weather.
2. **Annual totals only.** JJAS could not be isolated, so the terrain signal is diluted by
   non-monsoon rainfall, including northeast-monsoon rain whose flow direction is opposite
   to the 850 hPa JJAS field used to orient every flow covariate.
3. **The terrain range is barely sampled.** Only 48 of 3,504 stations sit above 400 m of
   relief; one above 1,000 m. The hypothesis is about mountains and this dataset is mostly
   plains — partly because Ghats districts had the lowest QC retention (Shivamogga 73.8%,
   Dakshina Kannada 76.2%).
4. **13% of joined stations were dropped by plausibility rules** inferring gauge downtime
   that KSNDMC did not publish.
5. **23.5% of stations were lost to a name-based join** with no shared stable key.
6. **Karnataka only.** No replication in a second region was possible.
7. **Independence is B, not A.** Station overlap with IMD's gridding archive could not be
   ruled out, though the direction of that bias makes a PASS harder, not easier.

Points 1–3 are the ones that could plausibly change the verdict. **Multi-year, JJAS-resolved
station data with better Ghats coverage is the experiment that would settle it** — and it is
a data request, not a modelling change.

---

## What follows, per Phase 16

The terrain-covariate line stops here. Not attempted, and not to be attempted:

- latitude / longitude, regional lookup tables, station identity, station history
- more DEM derivatives
- deeper or larger models
- tuning until the validation numbers improve
- any panchayat product built on this result

The next phase is **atmospheric**: forecast-time and analysis-time fields — vertical
velocity, specific humidity, moisture flux, CAPE — from the sources verified in
[FORECAST_INPUT_OPTIONS.md](FORECAST_INPUT_OPTIONS.md). The case for that is now stronger
and more specific than before: every covariate tested to date has been **time-invariant
geography**, and the failure mode measured here is **regime dependence** — the same terrain
producing different rainfall responses in the Ghats and the interior. Time-varying
atmospheric state is exactly the quantity that would distinguish those regimes. That is a
hypothesis, not a promise; it may fail as the last three have.

---

## Implication for panchayat-scale forecasting

Unchanged, and now tested against real observations rather than an interpolation:

**A panchayat with no rainfall record cannot currently be given a defensible fine-scale
rainfall prediction.** The within-cell structure is real and large — 328 mm standard
deviation, 121 mm typical difference between gauges 5 km apart — but no available physical
covariate locates it on unseen ground. On the test that most resembles the panchayat case,
**plain interpolation from nearby gauges beats the physical model.**

The practical consequence is worth stating plainly: for a location near a working gauge,
interpolation is the honest method and needs no model. For a location without one, nothing
in this project yet provides skill beyond the coarse field. Any panchayat-level product must
continue to say **PANCHAYAT PREDICTION DATA UNAVAILABLE**.

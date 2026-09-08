# Pre-registered gate for a higher-resolution or state-dependent forecast pathway

**Written:** 2026-09-08 · **Status: PRE-REGISTERED — committed before any higher-resolution
forecast data exists on this machine.**

This document fixes the acceptance criteria *before* the experiment, exactly as
[DECISION_CRITERION_PREREGISTERED.md](DECISION_CRITERION_PREREGISTERED.md) (git `eaed791`)
did for GFS. It exists so that a future result cannot be rationalised after the fact.

---

## 0. Full disclosure of what was known when this was written

Honesty about pre-registration requires saying what had already been seen, because a
criterion written with knowledge of the answer is not a criterion.

**Already measured and known:**

- GFS 0.25° `R_oos` = −2.25%; ECMWF 0.25° `R_oos` = −2.94%. Both fail the 10% gate.
- The within-cell MSE at a fixed 0.25° partition is 83.789 mm² for **both** sources,
  identical to 14 decimal places, because `w = y − ȳ` contains no forecast term.
- The gauge-field spatial information budget in
  [spatial_information_budget.json](spatial_information_budget.json): refining the cell to
  ~5.5 km reclassifies **at most 10.88%** of ECMWF total MSE, 95% CI [7.88, 13.22].
- The within-cell **spread** is forecast-dependent and transfers out of sample:
  2.39 → 21.64 mm across forecast-intensity bins, held-out Gaussian NLL **+0.278 nats/obs**
  against constant σ ([dynamic_predictor_probe.json](dynamic_predictor_probe.json)).

**Not known, and what this gate governs:**

- Any property of an actual higher-resolution forecast. **No convection-permitting or
  regional NWP data has been downloaded, inspected, or parsed.** Its semantics, archive
  depth, grid, skill and error decomposition are all unmeasured.
- Whether the spread relationship survives against a stronger baseline (§C4).

The measured upper bound of 10.88% straddles the 10% threshold. **The threshold is not
being moved to accommodate that**, in either direction — see §E.

---

## A. Forecast semantic validity — all must pass

Failure of any single item is disqualifying. These are the same checks GFS and ECMWF
passed, and they are not negotiable.

| # | Requirement | How it is verified |
|---|---|---|
| A1 | `run_time` read **directly** from the file's own metadata | GRIB §1 reference time, or the format's documented equivalent — **never** the filename, never the directory path |
| A2 | Significance of reference time = "start of forecast"; product is a forecast, not an analysis | GRIB §1 octet 12, §4 type-of-data |
| A3 | `valid_time` read from the record, and `valid_time > run_time` | GRIB §4 forecast time / interval end |
| A4 | `lead_time` consistent with `valid_time − run_time` | asserted per record; a mismatch is a hard stop |
| A5 | **No back-computed issue times.** `run_time` is never inferred from `valid_time − lead` | structural: the acquisition script must fail if the field is absent |
| A6 | Precipitation semantics established: instantaneous vs accumulated, accumulation window, cumulative vs per-step | read from the product definition template, not assumed |
| A7 | Units read from the record and converted explicitly | a missing ×1000 is a factor-1000 error |
| A8 | **Leads within a run differ** | ≥99% of runs must show non-identical consecutive leads |
| A9 | **Vintages differ** — the same valid day from different runs is not bit-identical | 0 bit-identical pairs permitted |
| A10 | **Independent parser agreement** | two independent decoders (e.g. hand-written reader and ecCodes) must agree on run time, valid time and values before any value is used |
| A11 | Reanalysis is **not** admissible | IMDAA, NGFS, ERA5, NCEP reanalysis are excluded by definition — a reanalysis is not a forecast |

## B. Spatial validity — all must pass

| # | Requirement |
|---|---|
| B1 | The **native** grid is read from the file (grid definition section), not from documentation |
| B2 | The native resolution is genuinely finer than 0.25°; a 0.25° product regridded to a finer mesh **does not qualify** and must be rejected |
| B3 | **No unreported interpolation.** Gauge-to-cell assignment is by index selection on the record's own axes, with an exactness assertion; if the axes do not coincide, the run stops rather than resampling |
| B4 | Longitude/latitude conventions verified explicitly, including wrapping, with a physical plausibility check on a known feature (e.g. the Western Ghats rainfall gradient) |
| B5 | The observation→cell mapping is documented and reproducible |

## C. Information value — the decision criterion

**The decomposition must be the one already used**, imported from
`analysis/error_decomposition_2025.py`, not reimplemented. Same observations, same
alignments (both carried), same split, same error definitions.

| # | Requirement |
|---|---|
| C1 | Exact squared-error decomposition `e = w + m`, cross term verified ≈ 0 |
| C2 | Report `MSE_total`, `MSE_within`, `MSE_cellmean`, and the persistent/transient split of each |
| C3 | **`R_oos` ≥ 10% of `MSE_total`** — station-persistent corrections estimated on Jun–Jul, evaluated on Aug–Sep. **UNCHANGED FROM THE ORIGINAL CRITERION.** |
| C4 | For any *spread* / distributional claim: the state-dependent σ must beat **both** a constant σ **and** a σ that is a smooth function of forecast rainfall alone, out of sample, in Gaussian NLL and in CRPS. Beating only constant σ is **not** sufficient, because rainfall's mean–variance scaling produces that for free |
| C5 | MAE is reported but **never decomposed additively** |
| C6 | Negative or near-zero results are reported as they are, with no re-specification |

## D. Generalization — all must pass, on the same fitted quantities

| # | Holdout | Requirement |
|---|---|---|
| D1 | Temporal | earlier period → later unseen period; the registered Jun–Jul → Aug–Sep split is the primary |
| D2 | Spatial | held-out regions not used in estimation |
| D3 | Block | entire administrative blocks unseen during estimation |
| D4 | Leakage controls | no station / GP / block / district IDs as predictors; no future observation reachable from a forecast-time input; scalers and any calibration fitted **inside** training folds only |
| D5 | Permutation control | the claimed signal must fail when the predictor is permuted across nodes |

---

## E. The decision rule, stated in advance

Let `R_oos` be measured under the registered split with the finer forecast's own cell
partition.

- **`R_oos` ≥ 10% of `MSE_total`, with A, B and D all passing → PROCEED** to multi-season
  acquisition, then to GAT+MDN training.
- **`R_oos` < 10% → DO NOT PROCEED** on the point-downscaling pathway. Do not acquire
  further seasons for that purpose. Do not train the GAT.
- **A separate, narrower permission:** if C4 passes (state-dependent spread beats *both*
  baselines out of sample) while `R_oos` fails, then a **distributional** product is
  justified — the MDN's σ head — but the **GAT is not**, because nothing has established
  that the within-cell *pattern* is predictable. These are different claims and are gated
  separately.

### Why the threshold is not being moved

The measured upper bound on what a ~5.5 km grid could reclassify is 10.88%, which sits
just above 10%. It would be easy, and wrong, to argue either that the gate should be
lowered because the ceiling is close to it, or raised because the ceiling is an upper
bound. Both are post-hoc reasoning from a number that was measured after the threshold was
set. The threshold stays at 10%.

What the proximity *does* legitimately mean is stated in the decision document: the
expected value of Hypothesis A is bounded and modest, so it does not deserve a large
acquisition before a small one has passed §A and §B.

### Sequencing — no large download before a small one passes

1. **Probe** (small): a handful of records. Establish A1–A11 and B1–B5. Cost: megabytes.
2. **Matched slice** (small): one season, one variable, matched to the existing JJAS 2025
   sample, so the decomposition is directly comparable. Cost: as for ECMWF, ~730 MB moved.
3. **Decomposition**: §C and §D.
4. **Only then**, and only on a pass, multi-season acquisition.

A failure at step 1 or 2 stops the pathway at negligible cost. This is the sequence that
correctly rejected two 0.25° sources for well under a gigabyte each.

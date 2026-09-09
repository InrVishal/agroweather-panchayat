# SIH26074 — System Architecture

**Downscaling of Weather Forecast from Block Level to Panchayat Level, for
Agro-Meteorological Advisory Services**

**Date:** 2026-09-08 · Diagram: [SYSTEM_ARCHITECTURE.svg](SYSTEM_ARCHITECTURE.svg) ·
[SYSTEM_ARCHITECTURE.png](SYSTEM_ARCHITECTURE.png) ·
Regenerate with `py docs/make_architecture_svg.py`

---

> ## Read this before the diagram
>
> **The modelling stages in this architecture are PLANNED. No model has been trained.**
>
> **Two operational forecast sources have now been tested and both fail the
> information-value gate.**
>
> | Source | Forecast semantics | Information value (sub-grid) |
> |---|---|---|
> | NOAA GFS 0.25° | **PASS** | **FAIL** — `R_oos` −2.25% |
> | ECMWF IFS 0.25° | **PASS** | **FAIL** — `R_oos` −2.94% |
>
> ECMWF *is* a materially better forecast: cell-mean MSE −32.2%, correlation 0.644 vs
> 0.505, bias +0.868 vs +2.461 mm/day. It still fails the downscaling gate, and the reason
> is structural: **the within-cell branch of the error decomposition is algebraically
> independent of the forecast** (`w = y − ȳ` contains no forecast term), so it is
> bit-identical between the two sources — 83.78886636890807 mm² in both.
>
> **No 0.25° forecast, however skilful, can increase the sub-grid signal available to a
> static per-location downscaler.** A better forecast shrinks total MSE while leaving the
> recoverable sub-grid part fixed, so it makes the downscaling ratio *worse*: the
> within-cell share rose from 23.5% to 31.2%.
>
> This applies to **static per-location predictors and the tested model family**. It does
> **not** prove Panchayat-level forecasting is impossible.

---

![System architecture](SYSTEM_ARCHITECTURE.png)

---

## 1. Status of each claim in this document

The project distinguishes three tiers, and every statement below is labelled:

| Tier | Meaning |
|---|---|
| **VERIFIED FACT** | Measured in this repository, with a script, a log and a checksum |
| **HYPOTHESIS** | Plausible, stated as such, not yet tested |
| **PLANNED ARCHITECTURE** | Designed and specified, not built or trained |

---

## 2. Dataset inventory

| # | Dataset | Source | Type | Spatial resolution | Temporal coverage | Purpose | Ground-truth suitability | Verification status | Known limitations |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Karnataka rainfall (Manual — Daily) | National Water Data Portal / KSNDMC, Karnataka Water Dept. | **OBSERVATION** | point gauges, ~1,050 stations | 2013–2025 (JJAS audited); 89,914 station-days in JJAS 2025 | training target, validation | **Yes — at gauge locations only.** Real point observations | **VERIFIED / AVAILABLE** | NWDP publishes **no data dictionary** and does not document the rainfall-day convention for this dataset; gauge failures/blockage would appear as sub-grid variance; network geometry uneven (737 gauges in 228 cells) |
| 2 | NOAA GFS 0.25° archive | `s3://noaa-gfs-bdp-pds` (NODD), anonymous | **FORECAST** | 0.25° × 0.25° global | archive 2021-03-23 → present; **acquired: JJAS 2025 only** (122 runs, 854 records) | baseline forecast; error decomposition | Not ground truth — it is the predictor | **VERIFIED FORECAST SOURCE · INSUFFICIENT FOR STATIC DOWNSCALING** | 0.25° cannot resolve sub-grid rainfall; lead-1 vs gauges MAE 8.379, corr 0.505, bias +2.461 mm/day; no server-side spatial subsetting on the archive |
| 3 | ECMWF IFS open data | `s3://ecmwf-forecasts` (AWS), anonymous | **FORECAST** | 0.25° oper (also 0.4° from 2023-01-18) | 0.25° from **2024-02-29** → present; **acquired: matched JJAS 2025 slice, tp only, 122 runs × 7 leads** | candidate replacement baseline | Not ground truth — it is the predictor | **SEMANTICS: PASS · INFORMATION VALUE: FAIL (`R_oos` −2.94%)** | Better cell-mean forecast (MSE −32.2%) but **zero** change to the sub-grid term, which is forecast-invariant by construction; same 0.25° as GFS; archive starts 2024; `tp` in **metres** (×1000 required); CCSDS packing needs ecCodes; bucket rate-limits |
| 4 | ETOPO 2022 DEM | NOAA NCEI, THREDDS OPeNDAP | **TERRAIN** | 30 arc-second (~900 m) | static | terrain predictors (elevation, relief, slope, curvature, upslope, orographic flux) | Not applicable | **VERIFIED / AVAILABLE** | Terrain explains little transferable signal: best R² **0.045** against persistent station offsets → **0.103%** of total MSE |
| 5 | IMD 0.25° gridded rainfall | IMD Pune, 124 NetCDF files | **BENCHMARK (interpolated)** | 0.25°, ~4,940 land cells | 1901–2024, annual and JJAS sums in the local copy | historical/scientific validation only | **NO — not Panchayat ground truth.** Shepard IDW from ≤4 gauges within 1.5° (167 km); ~59% of cells contain no gauge in a given year | **VERIFIED / AVAILABLE — BENCHMARK ONLY** | Interpolation artefacts were mistaken for fine-scale structure in earlier phases; local copy has **no daily field and stops at 2024**, so it could not serve as the JJAS 2025 daily target |
| 6 | Karnataka administrative topology | attached to the NWDP station records | **ADMINISTRATIVE** | station-level attributes | current | joining and grouping; holdout construction | Not applicable | **VERIFIED at the Karnataka-dataset level** | **Not established as national LGD codes.** Do not claim LGD equivalence without independent verification |
| 7 | Panchayat GIS boundaries | authoritative government GIS (LGD / village cadastral relationships) | **ADMINISTRATIVE GIS** | polygon / village relations | — | Panchayat-level aggregation and map display | Not applicable | **TO BE VERIFIED / ACQUIRED — nothing held** | Must not be fabricated. A Gram Panchayat may be represented through village/cadastral relationships rather than a single polygon |
| 8 | Atmospheric forecast predictors | must come from the **same** operational forecast run/valid-time system | **FORECAST** | — | — | regime predictors for the model | Not ground truth | **TO BE VERIFIED — none acquired** | **Reanalysis must never be substituted.** The NCEP R1 fields already in this project are labelled *historical atmospheric state*, are **not** forecasts, and are excluded from any forecast-time pathway |
| 9 | IDW interpolation | computed from dataset 1 | **BENCHMARK** | — | — | answers "what accuracy is possible when contemporaneous nearby observations exist?" | **NO** | **BENCHMARK ONLY** | Not a forecast, not a target, not Panchayat ground truth; unavailable at forecast time for a gauge-free Panchayat; self-inclusion caused a real leak (MAE 0.010, corr 1.000) now guarded by station-index exclusion |
| — | **`training_pairs_real.npz`** (previous forecast dataset) | — | — | — | — | — | — | **INVALIDATED — DO NOT USE** | Only JJAS 2021 present; 2022–2025 absent; 7 lead labels byte-identical duplicates; `issue_date` back-computed from `valid_date`; reported model results not reproducible from the data |

### Type legend

**OBSERVATION** (1) · **FORECAST** (2, 3, 8) · **REANALYSIS** (none in use — NCEP R1 exists
but is excluded from forecast pathways) · **TERRAIN** (4) · **ADMINISTRATIVE GIS** (6, 7) ·
**BENCHMARK** (5, 9).

---

## 3. Pipeline stages

### A · Real data sources
Datasets 1–9 above. **Real data only — no synthetic values exist anywhere in this
project.**

### B · Data ingestion, QC and alignment — *implemented and gate-tested*

| Stage | What it does | Status |
|---|---|---|
| Ingestion + QC | GRIB2 byte-range retrieval (never bulk); hand-written GRIB2 reader; gauge QC with predeclared exclusions (rain floor, peer ratio) | **VERIFIED** |
| Temporal alignment + causality | `run_time` from GRIB §1 — never from a path; `valid = run + lead` asserted per record; daily = `cum[N] − cum[N−1]` | **GATE-TESTED, 854/854** |
| Spatial grid alignment | index selection + latitude flip; longitude wrap where the source needs it | **VERIFIED EXACT** |
| Feature construction | forecast precipitation; terrain derivatives. **Station / GP / block / district IDs are prohibited as predictors** and the guard raises on violation | **ENFORCED IN CODE** |

**Grid alignment — VERIFIED FACT.** GFS 0.25° and the IMD 0.25° analysis grid place cell
centres on the *same* lattice, so mapping needs **no interpolation and no resampling** —
only index selection and a latitude flip. **ECMWF differs**: its axis starts at 180° and
wraps (180 … 359.75, 0 … 179.75). A regression test now covers both, added after a real
bug in which a Karnataka lookup on an ECMWF field resolved to 180° E in the Pacific.

**GRIB decoder — VERIFIED FACT, three independent checks.** No native ecCodes existed for
Python 3.14, so `grib2_min.py` parses GRIB2 directly. It agrees:

1. with physical expectation (global mean 2.587 mm/day; Sahara 0.00; Ghats coast 26.62);
2. with NCEP's own NOMADS subsetter across a *different packing template* (5.0 vs 5.3) —
   **max absolute difference 0.0000000000 mm**;
3. with **ecCodes 2.46.3** on the same record — **bit-identical**.

`test_grib2_min.py` carries 37 assertions including regressions for the octet-alignment
bug (unaligned decode gives min −29917 mm), the sign-magnitude scale factor, and the
longitude wrap.

### C · Forecast baseline — *the quantity a downscaler must beat*

**Naming rule, mandatory:** *"real NWP forecast (NOAA GFS 0.25°) aggregated to block
level"*. **Never "IMD block forecast"** — no IMD-issued block product is used.

```
real NWP forecast  →  sampled at real gauge coordinates  →  grouped by real Block Code
                   →  mean over the block's gauges  →  block_fc_precip
```
Aggregation runs over **forecast values only**; no observation enters the predictor.

**VERIFIED FACT (JJAS 2025, lead 1):** MAE 8.379 · RMSE 18.883 · corr 0.505 · bias
+2.461 mm/day (error = observed − forecast, so GFS under-forecasts).

### D · Spatial graph construction — *PLANNED*
Nodes are gauge locations. Edges are 8-nearest-neighbour plus same-block, with attributes
distance, bearing, elevation difference and same-block flag. **Edges come from geography
and administrative membership only — never from rainfall correlation**, which would make
the graph a function of the target.

### E · Difference-Aware GAT — *PLANNED*

```
h_i  =  x_i W_self  +  Σ_j  α_ij ( x_j − x_i ) W_nb
```

A standard GAT computes `h_i = Σ_j α_ij W h_j` with row-stochastic attention, which is a
**convex combination** of neighbour values — the output is bounded by the neighbourhood
min and max, so variance can only shrink. That is the wrong operator for downscaling,
where the point of the exercise is to depart from the neighbourhood mean.

The difference-aware form sums **differences**. The neighbourhood term vanishes on a
uniform neighbourhood and is not a convex combination, so **additive local corrections are
possible**.

**No station, Panchayat, block or district ID is an input.** Coordinates may be used only
with explicit scientific justification and strict spatial validation — raw coordinates
previously produced node-identity memorisation, caught because scrambling them *improved*
MAE (p = 0.9633).

### F · Mixture Density Network — *PLANNED*

```
p( r | x )  =  Σ_k  π_k · N( r | μ_k , σ_k ) ,   k = 1..3
π = log-softmax        σ = softplus + 1e−3        loss = NLL via logsumexp
```

Residual formulation: `target = observed rainfall − baseline forecast`, so

```
E[residual] = Σ_k π_k μ_k            prediction = baseline forecast + E[residual]
```

The system is intended to provide a point forecast, a full predictive distribution, an
uncertainty interval and a heavy-rain probability. **No calibration claim is made** — it
has not been evaluated on a valid dataset.

### G · Panchayat-level result — *PLANNED, not produced*
Rainfall estimate · uncertainty interval · heavy-rain probability.

### H · Uncertainty
Carried by the mixture, not by a post-hoc interval. Must be reported with coverage, CRPS,
PIT and reliability before any quality claim.

---

## 4. Validation architecture — *designed, not yet run*

| Regime | Question it answers |
|---|---|
| **Temporal holdout** | earlier years → later unseen years |
| **Spatial holdout** | held-out geographic regions |
| **Block holdout** | entire blocks unseen during training |
| **Spatiotemporal holdout** | unseen location **and** unseen time — the decisive regime |

### Mandatory controls

- **Node-shuffle control** — permute node features *across nodes* with topology fixed,
  same model and fold, repeated. A previous run **FAILED** this at −0.214 ± 0.043 mm:
  shuffling made the model *better*, ~5σ from zero.
- **Held-out nodes are REMOVED from the training graph**, asserted per fold — not merely
  excluded from the loss. Otherwise message passing carries their information into
  training.
- **No ID features** — station / GP / block / district, enforced by a guard that raises.
- **No future observation** reaches any forecast-time input; `run_time < valid_time`
  asserted per record.
- **Scalers, calibration and model selection fitted INSIDE training folds only.** In an
  earlier phase **74.8%** of an apparent gain was pure bias correction; fitting that
  offset on all data would have been leakage on top of an illusion.

---

## 5. Metrics — report all, never MAE alone

| Class | Metrics |
|---|---|
| Point | MAE · RMSE · bias · correlation |
| Probabilistic | NLL · CRPS · prediction-interval coverage · calibration · heavy-rain probability reliability |
| Spatial | spatial variance recovery |
| Per-lead | every metric broken out by lead 1–7 |

**Why this matters, from measurement:** the previous GAT+MDN improved MAE by 1.7% while
posting the **worst RMSE and worst correlation of any model tested**, because it shifted
toward the conditional median of a ~51%-dry target. Reporting MAE alone would have hidden
that. The same tension reappeared in the error decomposition: the best-case sub-grid
correction improved MSE by 2.27% while making **MAE worse by 0.315 mm/day**.

---

## 6. Scientific evidence and lessons learned

### 6.1 The invalidated dataset
`training_pairs_real.npz` → **INVALID** → **do not use**, and do not cite `MODEL_RESULTS.md`
or `MODEL_LEAKAGE_AUDIT.md`. Only JJAS 2021 existed; the seven leads were byte-identical
duplicates; `issue_date` was computed as `valid_date − lead + 1`, so the causality gate
passed **formally while being substantively wrong**.

### 6.2 The verified GFS route, and where it stops

```
verified 0.25° GFS  →  real causal forecast  →  exact error decomposition
                    →  76.5% cell-mean MSE  →  negative out-of-sample correction
                    →  static downscaling insufficient
```

**Lead-1 decomposition (VERIFIED FACT, cross term −3.26e−16, exact):**

| Component | MSE (mm²) | Share |
|---|---|---|
| **MSE_total** | **356.549** | 100.0% |
| ├ within-cell | 83.789 | 23.5% |
| │ ├ station-persistent (in-sample) | 10.097 | 2.8% |
| │ └ transient | 73.692 | 20.7% |
| └ cell-mean | 272.760 | **76.5%** |
| ⠀⠀├ systematic bias (in-sample) | 46.398 | 13.0% |
| ⠀⠀└ transient | 226.362 | **63.5%** |

**MAE is NOT additively decomposable.** Never subtract MAEs and call the difference an
error component.

### 6.3 Station structure is real but does not transfer

| Diagnostic | Value |
|---|---|
| corr(odd days, even days) | **+0.897** |
| corr(Jun–Jul, Aug–Sep) | +0.641 |
| offset amplitude Jun–Jul → Aug–Sep | **4.503 → 2.467 mm/day** |
| offset SD vs sampling-noise expectation | 3.178 vs 0.832 |

Persistent per-station structure is unambiguous. It is **not stationary**: the amplitude
collapses by 45% across the season, so an early-season correction over-corrects later.
Registered out-of-sample **R_oos = −2.25%**; best-case interleaved +2.27%, which still
worsens MAE.

### 6.4 The 4.130 mm/day within-cell figure

Correct wording: **"within-cell variability not resolved by the 0.25° forecast"**.

**Do not call it irreducible.** That word was used earlier in this project and has been
formally withdrawn — the analysis shows the structure is real and partly persistent, just
non-stationary and not terrain-explicable.

### 6.5 What these experiments establish
They are **not wasted**. They bound the problem: terrain-only residual models failed
leave-region-out (+383 mm); terrain×flow interactions failed permutation testing;
`upslope_day` scored worse than its own scramble. **Increasing model capacity cannot
supply information that is absent from the inputs.** That is the justification for
investigating a different forecast source rather than a different architecture.

---

## 7. The scientific pivot

```
CURRENT VERIFIED ROUTE                     NEXT ROUTE
0.25° GFS (verified semantics)             higher-quality operational NWP
        ↓                                          ↓
static predictors (terrain, geometry)      forecast-semantic validation
        ↓                                          ↓
statistical downscaling                    error decomposition, SAME protocol
        ↓                                          ↓
INSUFFICIENT TRANSFERABLE SIGNAL           IF sufficient signal → multi-season
                                           acquisition → GAT + MDN → Panchayat
```

**Gate: no multi-season acquisition and no model training until a source passes both the
semantic test and the information-value test.**

**TESTED 2026-09-08 — the hypothesis was half right, and the useful half did not help.**
ECMWF did reduce the cell-mean transient term, by **32.2%** (226.362 → 153.508 mm²), which
confirms that the term is forecast quality and not resolution. But the sub-grid term it
would need to move is **algebraically independent of the forecast**, so it did not move at
all: within-cell MSE is bit-identical between the two sources. `R_oos` went from −2.25% to
**−2.94%** — worse, because the denominator shrank while the recoverable numerator did not.

**Revised conclusion:** the binding constraint is not which NWP model is used. Under a
static per-location downscaling formulation at 0.25°, **the sub-grid ceiling is a property
of the gauge field, not of the forecast.** See
[analysis/ECMWF_GFS_COMPARISON_2025.md](../analysis/ECMWF_GFS_COMPARISON_2025.md).

---

## 7A. Scientific decision layer — the information bottleneck

*Added 2026-09-08 after the spatial information-budget analysis. Rendered in the diagram as
the bottom band; see [analysis/NEXT_RESEARCH_DIRECTION.md](../analysis/NEXT_RESEARCH_DIRECTION.md).*

```
      0.25° GFS  ──►  ERROR DECOMPOSITION  ──►  FAIL  (R_oos −2.25%)
                                                  │
      0.25° ECMWF ─►  ERROR DECOMPOSITION  ──►  FAIL  (R_oos −2.94%)
                                                  │
                                                  ▼
                                   ┌───────────────────────────┐
                                   │   INFORMATION BOTTLENECK  │
                                   │  within-cell MSE 83.789   │
                                   │  identical for both, and  │
                                   │  31.2% of ECMWF total MSE │
                                   └───────────────────────────┘
                                                  │
                            ┌─────────────────────┴─────────────────────┐
                            ▼                                           ▼
          A · HIGHER-RESOLUTION NWP                    B · FORECAST-STATE-DEPENDENT
             (hypothesis, bounded)                        SPREAD  (measured, transfers)
          ≤10.9% of total MSE at ~5.5 km               spread 2.39 → 21.64 mm (9.05×)
          95% CI [7.9, 13.2] — UPPER BOUND             held-out NLL +0.278 nats/obs
          65% of within-cell variance is                SPREAD only — the point value
          below 4.5 km and stays unresolved             remains unpredictable
                            └─────────────────────┬─────────────────────┘
                                                  ▼
                              PRE-REGISTERED GATE  (git `38a3dc7`)
                              A semantics · B spatial · C information value
                              D generalization · R_oos ≥ 10% — UNCHANGED
                                                  │
                                          ONLY IF PASSED
                                                  ▼
                    MULTI-SEASON DATA ─► GAT ─► MDN ─► PANCHAYAT ─► ADVISORY
                       (not started)   (not justified today)   (not produced today)
```

### Status of each element

| Element | Status |
|---|---|
| 0.25° GFS | **VERIFIED but insufficient** — semantics pass, information value fails |
| 0.25° ECMWF | **VERIFIED, better forecast, still insufficient** — cell-mean MSE −32.2%, sub-grid term unchanged |
| Higher-resolution NWP | **HYPOTHESIS** — ceiling measured at ≤10.9% of total MSE, archive access unverified |
| Dynamic forecast-state predictors | **HYPOTHESIS for pattern; MEASURED for spread** |
| Difference-Aware GAT | **PLANNED — not justified by present evidence** (it predicts pattern) |
| 3-component MDN | **PLANNED — the σ head has measured support, not yet a gate pass** |
| Panchayat forecast | **FUTURE OUTPUT — not produced, not operational** |

### The scope limit of the invariance identity

The bit-identical within-cell term holds **only** for forecasts scored on the **same cell
partition and the same observation field**. GFS and ECMWF share a 0.25° grid on identical
axes, so `w = y − ȳ` is literally the same vector for both.

**A finer-grid forecast changes the cells, so the decomposition changes and the identity
does not carry over.** Nothing here says higher resolution cannot help — §7A's Hypothesis A
measures exactly how much it could, and the answer is "some, bounded, and close to the
gate". What the identity establishes is narrower and still decisive: *at fixed resolution*,
forecast quality and sub-grid signal are independent axes, so a third 0.25° source is
pointless.

### What the gauge field says about resolution

Measured from 1,054 Karnataka gauges (median nearest-neighbour spacing **8.50 km**), using a
partition-free semivariogram with day-bootstrapped confidence intervals, because the
box-based estimate becomes meaningless below 0.10° where 97% of boxes hold a single gauge:

| Forecast cell | Projected within-cell MSE | Reclassified | % of ECMWF total MSE |
|---|---|---|---|
| 27.7 km (0.25°) | 83.789 | — | — |
| 13.8 km (0.125°) | 63.095 | 20.694 | 7.70% |
| 11.1 km (0.10°) | 58.462 | 25.327 | 9.42% |
| 5.5 km (0.05°) | 54.542 | 29.247 | **10.88%** [7.88, 13.22] |

**Upper bound only** — it assumes perfect resolution of every scale between the grid spacing
and 27.7 km. **About 65% of today's within-cell variance lies below ~4.5 km**, which is finer
than the mean Panchayat itself (31.85 km², equivalent side **5.64 km**), and no grid
refinement reaches it.

### Administrative scale — verified

Karnataka: **6,022 Grama Panchayats** (CAG of India ATIR 2019 & 2020, Chapter I), 191,791 km²,
mean GP area **31.85 km²**, so **≈ 23.4 Panchayats per 0.25° forecast cell**. No Panchayat
polygons are held and none were invented; the gauge network covers **969 distinct GPs, 16.1%
of the state's total**.

---

## 8. Frontend / GIS architecture — *prototype shell*

```
INDIA → STATE → DISTRICT → BLOCK → PANCHAYAT → agro-meteorological advisory
```

Intended capability: search or select a Panchayat, choose a forecast period, view rainfall,
uncertainty and heavy-rain probability, inspect the map location, receive an advisory.

**Constraints, absolute:**

- **Do not populate the interface with fabricated Panchayat forecasts.**
- **Do not invent live data.**
- **Do not create synthetic Panchayat boundaries.** Panchayat GIS is **PENDING** and must
  be marked so wherever it appears.
- The current frontend is a **prototype shell** — not proof of operational forecasting
  capability.

**Hackathon product (2026-09-08):** `product/` + `backend/product_server.py`.
Map-first dashboard with Real Data vs labelled Demo scenario. Real Data samples
verified ECMWF 0.25° cells and never emits a Panchayat rainfall number.
See [DEMO_DATA_CONTRACT.md](DEMO_DATA_CONTRACT.md),
[HACKATHON_PRODUCT_FLOW.svg](HACKATHON_PRODUCT_FLOW.svg).

---

## 9. Language rules enforced throughout

Never claim Panchayat-level forecasts are accurate unless validated · never claim
real-time Panchayat forecasting unless implemented against a real operational source ·
never claim terrain solves downscaling · never call the 4.130 mm/day within-cell
variability irreducible · never call IDW a ground-truth forecast · never substitute
reanalysis for an operational forecast · never fabricate Panchayat rainfall, boundaries,
uncertainty, forecast accuracy or advisory accuracy.

---

## 10. Evidence index

| Report | Contents |
|---|---|
| [FORECAST_SOURCE_INVESTIGATION.md](../FORECAST_SOURCE_INVESTIGATION.md) | source comparison; GFS selection; why Open-Meteo was rejected |
| [FORECAST_ACQUISITION_PLAN.md](../FORECAST_ACQUISITION_PLAN.md) | acquisition specification and cost control |
| [GFS_JJAS2025_ACQUISITION.md](../GFS_JJAS2025_ACQUISITION.md) | 122 runs, 854 records, provenance and manifest schema |
| [GFS_JJAS2025_DATA_QUALITY.md](../GFS_JJAS2025_DATA_QUALITY.md) | parser verification, temporal/accumulation/lead/vintage checks |
| [GFS_JJAS2025_DECISION.md](../GFS_JJAS2025_DECISION.md) | PASS — forecast data path verified |
| [analysis/FORECAST_ERROR_DECOMPOSITION_2025.md](../analysis/FORECAST_ERROR_DECOMPOSITION_2025.md) | the decomposition and the DO NOT PROCEED decision |
| [analysis/DECISION_CRITERION_PREREGISTERED.md](../analysis/DECISION_CRITERION_PREREGISTERED.md) | criterion fixed before the numbers existed (git `eaed791`) |
| [DATA_LEAKAGE_AUDIT.md](../DATA_LEAKAGE_AUDIT.md) | four real leaks found, three in this project's own code |
| [ECMWF_SEMANTIC_PROBE.md](ECMWF_SEMANTIC_PROBE.md) | the candidate source's semantic acceptance test |
| [analysis/ECMWF_ERROR_DECOMPOSITION_2025.md](../analysis/ECMWF_ERROR_DECOMPOSITION_2025.md) | ECMWF decomposition and the information-value gate |
| [analysis/ECMWF_GFS_COMPARISON_2025.md](../analysis/ECMWF_GFS_COMPARISON_2025.md) | matched GFS vs ECMWF comparison |
| [analysis/NEXT_RESEARCH_DIRECTION.md](../analysis/NEXT_RESEARCH_DIRECTION.md) | information-budget analysis; candidate sources; the two remaining hypotheses |
| [analysis/HIGHER_RESOLUTION_GATE_PREREGISTERED.md](../analysis/HIGHER_RESOLUTION_GATE_PREREGISTERED.md) | the next gate, fixed before any higher-resolution data exists (git `38a3dc7`) |
| [analysis/spatial_information_budget.py](../analysis/spatial_information_budget.py) | scale-resolved within-cell budget and semivariogram |
| [analysis/dynamic_predictor_probe.py](../analysis/dynamic_predictor_probe.py) | out-of-sample test of forecast-state-dependent within-cell spread |
| [DEMO_DATA_CONTRACT.md](DEMO_DATA_CONTRACT.md) | What the product UI may show as real vs demo vs pending |
| [HACKATHON_PITCH.md](HACKATHON_PITCH.md) | Judge slides — no fabricated metrics |
| [HACKATHON_DEMO_SCRIPT.md](HACKATHON_DEMO_SCRIPT.md) | 3-minute walkthrough |

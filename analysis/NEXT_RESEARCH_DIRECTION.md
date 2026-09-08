# What information pathway could actually support Panchayat-level forecasting?

**SIH26074** · Date **2026-09-08** · Machine-readable:
[NEXT_RESEARCH_DIRECTION.json](NEXT_RESEARCH_DIRECTION.json)

**No model was trained. No data was downloaded beyond a few kilobytes of documentation
pages. No synthetic rainfall, no fabricated Panchayat values, no fabricated boundaries, no
reanalysis used as a forecast.** The GFS and ECMWF cubes were opened read-only and are
unchanged.

Scripts: [`spatial_information_budget.py`](spatial_information_budget.py) ·
[`dynamic_predictor_probe.py`](dynamic_predictor_probe.py)
Gate: [`HIGHER_RESOLUTION_GATE_PREREGISTERED.md`](HIGHER_RESOLUTION_GATE_PREREGISTERED.md)
(git `38a3dc7`, committed before any higher-resolution data exists)

---

## 1. What GFS established

NOAA GFS 0.25°, JJAS 2025, 122 runs / 854 records, every one semantically verified from
GRIB metadata rather than from filenames.

| Quantity | Value |
|---|---|
| Lead-1 MAE / RMSE / correlation | 8.379 mm/day · 18.883 · 0.505 |
| Total MSE | 356.549 mm² |
| Within-cell MSE | 83.789 mm² (23.5%) |
| Cell-mean MSE | 272.760 mm² (76.5%) |
| **`R_oos`** | **−2.25%** — fails the 10% gate, and is *negative* |

The forecast path was real; the information was not. Three quarters of the error was the
forecast getting the *cell average* wrong — which downscaling cannot fix — and the
station-persistent structure that a downscaler would exploit did not transfer across the
season (interleaved correlation +0.897, but seasonal correlation +0.641 with offset
amplitude collapsing 4.503 → 2.467 mm/day).

## 2. What ECMWF established

ECMWF IFS 0.25°, a matched JJAS 2025 slice, identical observations, alignment, aggregation,
split and criterion — with the decomposition functions *imported* from the GFS analysis so
that ECMWF could not be flattered by a redefinition of error.

| Quantity | GFS | ECMWF | change |
|---|---|---|---|
| Lead-1 MAE | 8.379 | **8.045** | −0.334 |
| Lead-1 RMSE | 18.883 | **16.396** | −2.486 |
| Lead-1 correlation | 0.505 | **0.644** | +0.140 |
| Lead-1 bias | +2.461 | **+0.868** | −1.593 |
| Total MSE | 356.549 | **268.830** | −87.720 |
| Cell-mean MSE | 272.760 | **185.041** | **−32.2%** |
| **Within-cell MSE** | 83.789 | **83.789** | **±0.000** |
| `R_oos` | −2.25% | **−2.94%** | worse |

ECMWF is genuinely the better forecast. **Every one of the 87.720 mm² it gained landed in
the cell-mean term and none in the sub-grid term.** The forecast improved and the
downscaling case got *weaker*, because the recoverable numerator is fixed while the
denominator shrank.

## 3. Why the within-cell term is forecast-invariant

The decomposition is exact:

```
e  =  y − f  =  (y − ȳ)  +  (ȳ − f)  =  w  +  m
```

Within any cell-day, `Σᵢ w = 0` and `m` is constant, so the cross term vanishes
identically — measured at −1.63×10⁻¹⁶ (ECMWF) and −3.26×10⁻¹⁶ (GFS).

The within-cell deviation

```
w  =  yᵢ  −  ȳ₍c,t₎
```

is a function of the **observations and the cell partition only**. It contains no forecast
term. The forecast enters exclusively through `m = ȳ − f`. So changing the forecast source
can move error only between `m`-derived quantities, and the entire sub-grid branch is
algebraically unchanged. That is why the two numbers agree to 14 decimal places —
83.78886636890807 mm² for both — rather than merely being close.

### The exact scope of that identity — and its limit

**The identity holds only for forecasts evaluated on the SAME spatial cell partition and
the same observation field.** GFS and ECMWF are both 0.25° on the same axes, so their cells
are literally the same boxes, and `w` is literally the same vector of numbers.

**A finer-grid forecast changes the cells themselves, so the decomposition changes and the
identity does not apply.** With smaller cells, `ȳ₍c,t₎` is an average over fewer, closer
gauges; `w` shrinks and `m` absorbs what `w` gave up. Nothing in §3 says a finer forecast
cannot help. It says that *at fixed resolution*, forecast quality and sub-grid signal are
independent axes. Section 5 measures how much a finer partition would actually move.

## 4. Why another 0.25° provider will not solve this

Two independent 0.25° systems — one American, one European, different dynamical cores,
different data assimilation, different physics, a 32.2% difference in cell-mean skill —
produced **bit-identical** sub-grid budgets. That is not a coincidence to be re-tested with
a third provider; it is the algebra of §3.

A third 0.25° source could beat ECMWF on cell-mean MSE. It still could not change `w`, and
so could not change the numerator of `R_oos`. If it were *better*, it would shrink
`MSE_total` and make `R_oos` **worse**, exactly as ECMWF did.

**Recommendation: stop swapping 0.25° providers.** Adopt ECMWF as the baseline; the
question it answers is already answered.

---

## 5. Spatial information-budget analysis

### 5.1 The scale problem, quantified

**0.25° cell geometry over Karnataka (WGS84, computed — not "1 degree ≈ 111 km"):**

| Latitude | N–S | E–W | Area |
|---|---|---|---|
| 11.666°N (south) | 27.66 km | 27.26 km | 754 km² |
| 14.509°N (centre) | 27.66 km | 26.95 km | 745 km² |
| 18.372°N (north) | 27.67 km | 26.42 km | 731 km² |

**Administrative scale — VERIFIED ADMINISTRATIVE STATISTIC:**

Karnataka has **6,022 Grama Panchayats**, 176 Taluk Panchayats and 30 Zilla Panchayats
(Comptroller and Auditor General of India, *Annual Technical Inspection Report for the
years ended March 2019 & March 2020*, Chapter I, sourced to RDPR Annual Report 2018-19; the
figure 6,022 recurs in five independent tables of that report).

| Quantity | Value | Evidence class |
|---|---|---|
| Karnataka area | 191,791 km² | official statistic |
| Grama Panchayats | **6,022** | **verified administrative statistic** |
| Mean GP area | **31.85 km²** | derived from the two above |
| Equivalent square side | **5.64 km** | geometric derivation |
| 0.25° cell area | 745 km² | computed, WGS84 |
| **Panchayats per 0.25° cell** | **≈ 23.4** | derived ratio |

**No Panchayat polygons were used, and none were fabricated.** Authoritative GP boundary
geometry was not available to this analysis, so no individual Panchayat area is claimed —
only the state mean implied by two verified scalars. One bias is stated rather than hidden:
GPs cover **rural** area only, so dividing total state area by the GP count *overstates*
mean GP area and therefore *understates* Panchayats per cell. The true figure is somewhat
above 23.4.

**Gauge spacing — measured** from the 1,054 QC-passed gauge coordinates (haversine, every
gauge's nearest neighbour):

| p25 | median | mean | p75 | p95 |
|---|---|---|---|---|
| 6.30 km | **8.50 km** | 8.78 km | 10.91 km | 15.30 km |

The gauges carry `gp_code`, so the network is itself a partial Panchayat-scale sample:
**969 distinct Grama Panchayats hold a QC-passed gauge — 16.1% of the state's 6,022.**

**The three scales are therefore separated by roughly an order of magnitude each:**
forecast cell 745 km² · gauge spacing ~8.5 km · Panchayat ~31.85 km².

### 5.2 Unresolved variance versus aggregation scale

Gauges binned to progressively finer boxes, JJAS 2025, the **same 89,177 station-days** used
in the GFS/ECMWF lead-1 decomposition, cells centre-aligned on the same convention.
**Self-check: the 0.25° row reproduces the published 83.789 mm² exactly.**

| Scale | Cell | Occupied cells | Cell-days | Gauges/cell-day | % station-days in multi-gauge cell-days | Within MSE (naive) | Within MSE (multi-gauge) | Unbiased variance |
|---|---|---|---|---|---|---|---|---|
| 0.25° | 27.7 km | 228 | 27,588 | 3.23 | **94.3%** | **83.789** | 88.852 | 121.321 |
| 0.125° | 13.8 km | 554 | 67,034 | 1.33 | 45.7% | 23.570 | 51.546 | 94.923 |
| 0.10° | 11.1 km | 632 | 76,472 | 1.17 | 27.0% | 18.277 | 67.690 | 128.289 |
| 0.05° | 5.5 km | 723 | 87,483 | 1.02 | **3.8%** | 2.087 | 54.941 | 109.882 |
| 0.025° | 2.8 km | 734 | 88,814 | 1.00 | **0.8%** | 0.283 | 34.740 | 69.479 |

**The "naive" column collapsing from 83.789 to 0.283 is an artefact, not a finding, and it
must not be quoted as one.** As boxes shrink, almost every box holds exactly one gauge, and
a single gauge's deviation from its own mean is **zero by construction**. At 0.025° only
0.8% of station-days are in a box with any companion at all. That column measures gauge
density, not rainfall.

The multi-gauge and unbiased columns do not collapse — they wander between 35 and 128 mm²
with no trend, because at fine scales they are computed from a handful of unusually
close-together gauge pairs that are not representative of the state. **At and below 0.10°
this gauge network cannot support a partition-based estimate**, and the honest conclusion
from this table alone is *"unknown at fine scales"*.

### 5.3 The partition-free estimate

Because the box statistics fail at fine scales, the defensible estimator is the
**semivariogram**, which uses gauge *pairs* at their true separation and never bins anything
onto a grid:

```
γ(h) = ½ · E[ (yᵢ − yⱼ)² ]   over same-day gauge pairs separated by h
```

The plain variogram is geographically confounded: Karnataka's densest gauge clusters sit in
the Western Ghats, which is also its wettest and most variable terrain, so short lags are
drawn from high-variance country and long lags from the drier plateau. Restricting to
**anchor gauges that have a partner in every distance band** makes the lags comparable,
because the same stations contribute to each one. Uncertainty is bootstrapped over **whole
days** (400 replicates), since pairs sharing a day are driven by the same storm and are not
independent.

**Anchored profile, 118 anchor gauges, ratios relative to the ~27.7 km lag:**

| Separation | γ (mm²) | Ratio | 95% CI |
|---|---|---|---|
| 4.54 km | 113.29 | **0.620** | [0.539, 0.732] |
| 9.45 km | 145.59 | 0.797 | [0.712, 0.902] |
| 16.32 km | 184.61 | 1.011 | [0.944, 1.081] |
| 27.66 km | 182.65 | 1.000 | — |

A stricter band definition (49 anchors) gives the same shape — 0.525 at 3.68 km rising to
1.000 — so the profile is not an artefact of which gauges happen to be closely paired. Only
the *ratios* are used; the anchor set's absolute level is inflated by its Ghats bias and is
not quoted as a state-wide value.

**The decisive feature is that γ does not approach zero at short range.** Two gauges 4.5 km
apart still differ by an RMS of about 15 mm on a monsoon day. That floor — the *nugget* — is
sub-4-km rainfall variability plus gauge measurement error, and no grid refinement of any
kind reaches it.

---

## 6. Estimated effect of a higher-resolution forecast

Applying those ratios to the **measured** 83.789 mm² (only the ratio comes from the anchor
gauges; the level comes from the full network), with the day-bootstrap propagated through:

| Forecast cell | Intra-cell separation | Projected within-cell MSE | Reclassified | **% of ECMWF total MSE** | 95% CI |
|---|---|---|---|---|---|
| 27.7 km (0.25°) | 14.42 km | 83.789 | — | — | — |
| 13.8 km (0.125°) | 7.21 km | 63.095 | 20.694 | **7.70%** | [5.63, 9.47] |
| 11.1 km (0.10°) | 5.77 km | 58.462 | 25.327 | **9.42%** | [6.97, 11.46] |
| 5.5 km (0.05°) | 2.88 km | 54.542 | 29.247 | **10.88%** | [7.88, 13.22] |
| 2.8 km (0.025°) | 1.44 km | 54.542 | 29.247 | 10.88% | flat below the shortest measured lag |

**Read this as an upper bound and nothing else.** It assumes a forecast at that resolution
would resolve *perfectly* every scale between its grid spacing and 27.7 km. Real models
resolve considerably less than their grid spacing suggests — the effective resolution of a
convection-permitting model is several grid lengths. The achievable figure is a fraction of
the number in that column.

Three conclusions follow:

1. **Going all the way to ~5 km buys at most ~10.9% of current total MSE**, with a
   confidence interval straddling the 10% gate from a value that is already optimistic.
2. **About 65% of today's within-cell variance (54.5 of 83.8 mm²) lies below ~4.5 km** and
   is not reclassified by *any* of these grids. At the Panchayat's own scale — 5.64 km
   equivalent side — most of the current sub-grid variability is still *within* the
   Panchayat.
3. Returns diminish sharply: 0.125° captures 7.70 of the 10.88 percentage points. Most of
   the available gain arrives by ~14 km, and going from 11 km to 5.5 km adds only 1.5 pp.

This is not a claim that higher resolution is worthless. It is a measurement that its
ceiling is modest, bounded, and close enough to the gate that it must be *tested* rather
than *assumed*.

---

## 7. Observation scale ≠ forecast scale ≠ administrative scale

This distinction is load-bearing, and conflating the three is the most likely way for this
project to fool itself.

| | What it is | What it is **not** |
|---|---|---|
| **Observation scale** | Where gauges physically are: median 8.50 km apart, 969 of 6,022 GPs covered | Not a gridded truth field. §5.2's 0.05° aggregation is **not** 0.05° ground truth — it is mostly one gauge per box |
| **Forecast grid scale** | The NWP model's own mesh, read from the file | Not the model's *effective* resolution, which is coarser; and a 0.25° field regridded to 0.05° carries no new information |
| **Panchayat administrative scale** | A legal boundary, mean 31.85 km², no polygons held | Not a meteorological scale, and not something a gauge or a grid cell corresponds to |

Specifically, **§6 does not say "a 5 km forecast would achieve 54.5 mm² within-cell MSE."**
It says the *observed field's* variance partitions that way by scale. A forecast has to
also predict the finer cell means — and finer cells are *harder* to predict, so `MSE_cellmean`
would rise even as `MSE_within` falls. **Total error need not improve at all.** Refining the
grid relocates the boundary between "resolved" and "unresolved"; it does not by itself
reduce error, and only an actual experiment can say what a real model does.

---

## 8. Candidate higher-resolution forecast pathways

Research level only. **Nothing was downloaded.** Evidence classes are kept strictly
separate.

### VERIFIED FACT

| Source | Finding |
|---|---|
| **ECMWF open data** | 0.25° **only**. Higher-resolution products (9 km HRES) require a Real-time Dissemination Service Agreement. The ECMWF-hosted endpoint is a rolling archive of the **most recent 12 runs (~2–3 days)**. Licence CC-BY-4.0. Models: IFS and AIFS |
| **ECMWF via AWS Open Data** | Retains far more history than the ECMWF-hosted rolling archive — this project successfully retrieved all 122 JJAS 2025 runs from `ecmwf-forecasts.s3.amazonaws.com` in September 2026. The two endpoints have different retention; the ECMWF page's "12 runs" statement describes its own dissemination service, not the AWS mirror |
| **Karnataka administrative** | 6,022 Grama Panchayats (CAG ATIR 2019 & 2020, Chapter I) |
| **NCUM-R** | NCMRWF's regional Unified Model, operational since 2012, **4.4 km**, domain ~6°S–41°N, 62–106°E, run to 3 days — covers Karnataka comfortably |
| **IMDAA / NGFS** | Distributed via `rds.ncmrwf.gov.in` under CC BY-NC-SA 4.0. **Both are REANALYSIS. Excluded by project rule — a reanalysis is not a forecast** |

### POTENTIAL CANDIDATE — plausible, needs verification before any acquisition

| Candidate | Native res. | Type | Why it is a candidate | What is unknown |
|---|---|---|---|---|
| **NCMRWF NCUM-R** | 4.4 km | regional, deterministic | The single best resolution/domain match found; India-specific, convection-permitting-adjacent, ~Panchayat scale | Whether **archived past forecast runs** (not reanalysis) are downloadable at all; registration and licence terms; precipitation accumulation semantics; whether run/valid/lead metadata is exposed |
| **IMD Mausamgram / GP-level forecast** | reported "6 km" — **unverified** | operational service | **IMD and MoPR launched Gram Panchayat-level forecasts on 24 Oct 2024** for ~2.5 lakh GPs via Mausamgram and the Meri Panchayat app. This is the incumbent system for exactly this problem | Underlying model and true resolution; whether it is dynamical downscaling or statistical post-processing; whether any *archive* exists; whether it is retrievable programmatically. The "6 km" figure came from secondary reporting, not an IMD technical document |
| **ECMWF HRES 9 km** | 9 km | global deterministic | The natural next step from the verified ECMWF path — same semantics, same parser, same pipeline | Requires a licensed dissemination agreement; §6 puts a 9 km grid's ceiling below the 0.10° row (~9.4%), i.e. likely *below* the gate |
| **ECMWF AIFS** | 0.25° | global, ML | Freely available, different error structure | **Does not qualify under B2** — it is 0.25°, so it is a third 0.25° swap, which §4 rules out |

### UNKNOWN / NEEDS VERIFICATION

- Whether **any** freely accessible archive of *past* convection-permitting forecast runs
  covering Karnataka exists. This is the single question that decides Hypothesis A's
  feasibility, and it is unresolved. `ncmrwf.gov.in` refused connection during this
  session; `rds.ncmrwf.gov.in` requires interactive login to enumerate holdings.
- Whether IMD's GP-level product could serve as a **benchmark to beat** rather than a data
  source. If it is already operational nationwide, the project's contribution must be
  defined relative to it — this matters for the hackathon framing regardless of the science.
- `IndiaWeatherBench` (arXiv 2509.00653), a regional India forecasting benchmark. Likely
  built on IMDAA reanalysis, which would exclude it as a forecast source, but it may
  document access routes worth reading. Not verified.

---

## 9. The dynamic-predictor hypothesis, tested rather than asserted

Previous atmospheric-residual experiments in this project found weak transfer, and
repeating that search with cosmetic changes would be worthless. So a different and much
cheaper question was asked — one that has not been tested before and that follows directly
from the architecture already planned:

> A distribution has more than a mean. Even if the *location* of rainfall inside a cell is
> unpredictable, is its *spread* forecast-dependent?

This matters because an MDN's σ head does not need to know *where* inside a cell the rain
fell. It needs to know *how much rainfall varies* inside that cell today.

**Method** ([`dynamic_predictor_probe.py`](dynamic_predictor_probe.py)): station-days binned
into 10 quantile bins of ECMWF lead-1 forecast rainfall. Bin edges and per-bin within-cell
spread estimated on **Jun–Jul only** and applied unchanged to **Aug–Sep** (44,957 held-out
station-days). Scored by Gaussian NLL, which is what an MDN actually optimises. **No model
was trained** — this is a binned conditional moment, the same class of diagnostic as
`R_oos`.

| Bin | Mean forecast (mm) | Within-cell SD, train | Within-cell SD, **held out** |
|---|---|---|---|
| 0 | 0.23 | 2.393 | **2.005** |
| 2 | 1.17 | 3.849 | 3.715 |
| 4 | 2.75 | 3.745 | 5.370 |
| 6 | 6.68 | 8.566 | 7.960 |
| 8 | 17.58 | 14.071 | 11.668 |
| 9 | 42.09 | 21.642 | **18.222** |

| | |
|---|---|
| Constant σ (training half) | 9.814 mm |
| State-dependent σ range | 2.393 → 21.642 mm — a **9.05× ratio** |
| Held-out NLL, constant σ | 3.573739 |
| Held-out NLL, state-dependent σ | **3.295869** |
| **Held-out NLL improvement** | **+0.278 nats/observation** |
| R² of σ² against individual w² | 0.0225 |

**Result: the within-cell spread is strongly forecast-dependent and it transfers out of
sample.** Held-out spread rises monotonically with forecast intensity across nearly nine-fold
range, and the calibration gain is large and unambiguous.

### What this does and does not license

**It does not rescue point downscaling.** The R² of 0.0225 against individual `w²` is the
honest reminder: this predicts the *width* of the distribution, never which side of the
cell mean a given village falls on. `R_oos` is unchanged at −2.94%.

**And most of this effect is probably not atmospheric insight.** Rainfall is non-negative
and right-skewed, so its variance scales with its mean almost mechanically. A σ that is a
smooth function of forecast rainfall alone would capture much of the +0.278 nats. That is
precisely why the pre-registered gate's **§C4** requires a state-dependent spread to beat
*both* a constant σ **and** a σ = f(forecast rainfall) baseline before any richer dynamic
predictor is credited. Beating constant σ is not evidence of anything interesting.

**What it does establish** is that the project's own uncertainty output is not a formality.
A system that reports "18 mm, ±18 mm" on a heavy day and "0.5 mm, ±2 mm" on a dry one is
delivering real, verified, decision-relevant information — and agro-advisory decisions
(spray, irrigate, sow, harvest) are threshold decisions under uncertainty, which is exactly
what a calibrated distribution serves and a point value does not.

**Verdict on Hypothesis B:** *supported for spread, not established for pattern.* The
within-cell **pattern** remains unexplained — terrain reaches R² 0.0455, station offsets do
not transfer across the season, and terrain×flow interactions previously failed permutation
tests.

---

## 10. The proposed gate

Pre-registered in full at
[HIGHER_RESOLUTION_GATE_PREREGISTERED.md](HIGHER_RESOLUTION_GATE_PREREGISTERED.md), git
`38a3dc7`, **committed before any higher-resolution forecast data exists on this machine**,
with §0 disclosing exactly what had already been measured.

- **A — semantics** (11 checks): genuine run/valid/lead from file metadata, no
  back-computed issue times, precipitation semantics and units read not assumed, leads
  differ, vintages differ, two independent parsers agree, reanalysis inadmissible.
- **B — spatial** (5 checks): native grid read from the file; **a 0.25° product regridded
  finer does not qualify**; no unreported interpolation; conventions verified with a
  physical plausibility check.
- **C — information value**: the *same imported* decomposition; **`R_oos` ≥ 10% of
  `MSE_total`, unchanged**; and §C4, requiring any spread claim to beat a
  σ = f(forecast rain) baseline, not merely constant σ.
- **D — generalization**: temporal, spatial and block holdouts; leakage controls; a
  permutation control that the claimed signal must fail.

**The 10% threshold is not moved.** The measured ceiling of 10.88% sits just above it, and
it would be equally easy — and equally wrong — to argue for lowering the gate because the
ceiling is close, or raising it because the ceiling is optimistic. Both would be reasoning
backwards from a number measured after the threshold was set.

## 11. What would justify each next step

| Step | Justified only when |
|---|---|
| **A small semantic probe** of a candidate source | Always permissible — costs megabytes, and it is what correctly rejected two sources cheaply |
| **A matched one-season slice** | Gate §A and §B pass on the probe |
| **Multi-season acquisition (2021–2024)** | Gate §C passes on the matched slice: `R_oos` ≥ 10% of `MSE_total`, with §D holding |
| **Training the Difference-Aware GAT** | Gate §C passes. **Not justified today** — nothing has established that the within-cell *pattern* is predictable, and the GAT exists to predict pattern |
| **Training the MDN's σ head** | §C4 passes: state-dependent spread beats *both* baselines out of sample. §9 is promising evidence, not yet a pass |
| **Publishing any Panchayat-level number** | A verified forecast source, authoritative GP polygons from LGD/village cadastre, and a passed gate. None of the three is held today |

## 12. What would cause the project to stop or pivot again

- **No accessible archive of past convection-permitting forecast runs over India exists.**
  Then Hypothesis A is untestable with public data, and the project must pivot to the
  distributional product (§9) or to a different problem statement.
- **A ~4 km source passes semantics but `R_oos` still falls below 10%.** Then the
  point-downscaling formulation is finished — three independent forecast sources, spanning
  a 6× resolution range, would have failed the same gate — and §6 predicted it.
- **§C4 fails**: state-dependent σ does not beat σ = f(forecast rain). Then the within-cell
  branch carries no usable information of any kind, and the honest deliverable is a
  well-engineered, well-calibrated *block-level* advisory system with explicit uncertainty,
  presented as such.
- **IMD's existing GP-level service already does this well.** Then the contribution must be
  redefined — as validation, as a Karnataka-specific calibration, or as the uncertainty
  layer the existing service lacks. This should be checked early, because it affects the
  project's framing more than any of the above.

---

## Language rules observed throughout

- The 83.789 mm² within-cell term is **"within-cell variability not represented by the
  forecast grid"** — never *"irreducible"*. §5.3 and §6 in fact measure part of it to be
  reducible by grid refinement, which is the direct disproof of that word.
- IDW-interpolated fields are **never** called ground truth or a forecast.
- The GAT+MDN system is **planned architecture**. No model has been trained at any point in
  this project.
- No Panchayat-level forecast value has been produced, and no Panchayat boundary has been
  invented.

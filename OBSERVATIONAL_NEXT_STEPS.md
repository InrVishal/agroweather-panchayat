# Observational audit — next steps and decision

**Date:** 2026-09-08 · Companion to
[OBSERVATIONAL_DATA_AUDIT.md](OBSERVATIONAL_DATA_AUDIT.md)

No model was trained. No production, frontend or frozen file was touched. No credentials
requested. Frozen baseline **86.8099 / 123.9227 / 199.6597** verified unchanged.

---

## 1. Exact specification of the data to acquire

Per §11 of the brief, nothing large was downloaded. This is the precise shopping list.

### 1.1 ERA5 — training-time atmospheric state

| | |
|---|---|
| Dataset | `reanalysis-era5-pressure-levels-monthly-means` + `reanalysis-era5-single-levels-monthly-means` |
| Provider | Copernicus Climate Data Store (verified reachable) |
| Variables (pressure) | `u_component_of_wind`, `v_component_of_wind`, `vertical_velocity`, `specific_humidity`, `temperature`, `geopotential` |
| Levels | 925, **850**, 700, 500 hPa |
| Variables (single) | `total_column_water_vapour`, `convective_available_potential_energy`, `mean_sea_level_pressure`, `total_precipitation` (diagnostic only, never target) |
| Period | **1940–2024**, months **June–September** |
| Domain | 6.0–39.0 N, 66.0–100.5 E (identical to `prepare_dem.py`) |
| Access | CDS API, free registration, documented Python client |
| Size | Monthly means at 0.25°, 4 levels, 6 variables, 4 months × 85 years ≈ **1–2 GB**. Acceptable |

Start with **monthly means**, not hourly. The current target is annual/JJAS totals; hourly
ERA5 for 85 years is terabytes and would be unjustified before any signal is demonstrated.

### 1.2 KSNDMC Karnataka telemetric rain gauge rainfall

| | |
|---|---|
| Provider | Karnataka State Natural Disaster Monitoring Centre |
| Already held | **Station locations verified** — `data/obs_audit/karnataka_trg_locations.kml`, 5,929 coordinates, public domain, SHA-256 `0221e12654777f84…` |
| Needed | **Daily rainfall per station, 2014–2025**, with station ID, coordinates, and missing/QC flags |
| Access | Written request to KSNDMC. Free for research use; nominal fee otherwise |
| Size | 5,929 stations × ~4,000 days ≈ 24 M rows ≈ **0.5–1 GB** as CSV |
| Must also request | Station commissioning/decommissioning dates, and the QC procedure — **~54% of gauges were reported defunct in 2025** and this cannot be inferred from the data alone |

**This requires a human request and is the critical path.** It is the only item that cannot
be scripted.

### 1.3 ECMWF Open Data — deployment-time only

Verified working, anonymous, CC-BY-4.0. Nothing to acquire in advance: it is a rolling feed.
Fetch only when a prototype is ready to be driven.

### 1.4 Optional, only if the above succeeds

- **GPM IMERG V07 Late**, monthly, 0.1°, 2000–2024, India window (free Earthdata login) —
  to test whether satellite adds fine-scale skill over ERA5.
- **Telangana TGDPS** per-station daily — replication in a second region.

---

## 2. Validation design — designed, **not executed**

The experiment that would test whether the Karnataka gauge network resolves the blocker.
Written now so it cannot be adjusted after seeing results.

### Step 0 — preconditions, run and reported *before* any modelling

These are gates. If a gate fails, the experiment stops and is reported as blocked.

**0a. Overlap / circularity test.** Compare the KSNDMC cell mean against the IMD4 cell value
for the 305 covered cells, per year. Near-perfect agreement (r > 0.98, negligible bias) would
indicate the same stations drive both and the target is not independent — **report and stop**.
Realistic scatter supports independence B. *Report the number either way.*

**0b. Station availability.** Per year, count reporting stations per cell. Exclude
cell-years with fewer than 5 reporting gauges. Report how many cells survive per year. If
post-2020 attrition leaves too few, restrict the period and say so.

**0c. Sanity.** Confirm KSNDMC gauges reproduce the known Western Ghats windward/leeward
contrast. If they do not, the data is suspect, not the physics.

### Step 1 — the target

For each covered 0.25° cell and each JJAS season, the target is each **station's deviation
from its own cell's gauge mean**:

```
target(station s, year y) = R_gauge(s, y) − mean over stations in cell(s) of R_gauge(·, y)
```

This is the observed within-cell structure — the quantity that IMD4 cannot contain and
that three phases of covariate work were unknowingly chasing in an interpolation artifact.
It is measured, not interpolated. **No IDW anywhere in target construction.**

### Step 2 — models

| | Model | Purpose |
|---|---|---|
| A | Coarse only — predict 0 deviation | The baseline to beat |
| B | + terrain (elevation, slope, relief, laplacian) | The already-failed hypothesis, re-tested against a **real** target |
| C | + terrain × **climatological** flow | The terrain-flow features, re-tested against a real target |
| D | + terrain × **year-specific ERA5** flow, `q`, `w`, `tcwv`, CAPE | **The new hypothesis** |
| E | IDW from surrounding gauges | **Mandatory comparison** |
| F | Per-station historical mean deviation | The memorisation ceiling — *reported, never claimed as a result* |

Ridge with standardisation and unpenalised intercept, as established. **At most one**
controlled nonlinear formulation. No hyperparameter search.

Models B and C are the same hypotheses that failed before. Re-running them against an
observed target is the cleanest possible test of the audit's central claim: if they now
succeed where they previously failed, the problem was the target, and that is a real
scientific finding.

### Step 3 — validation regimes

1. **Spatial block holdout** — 1° blocks, 5-fold. Entire regions unseen.
2. **Leave-cell-out** — hold out all stations in whole 0.25° cells. The panchayat case:
   predict deviations where no gauge was ever seen.
3. **Temporal holdout** — hold out whole years. *Expected to be optimistic* — the
   memorisation regime identified at 2° in the terrain phase. Reported, not relied on.
4. **Permutation** — scramble each covariate spatially, preserving its marginal
   distribution, 20 draws. `p = (#{null ≤ real} + 1) / (n + 1)`.
5. **Replication** — repeat over Telangana. The terrain phase showed that a result at one
   configuration (`w_orog`, p = 0.048 at 2°) can reverse at another; replication is the check
   that caught it.

### Step 4 — banned features

Enforced in code with a hard failure, as in `TERRAIN_FLOW_TEST.py`:

```
lat, lon, station ID, cell ID, district / taluk / panchayat ID,
per-station rainfall history or climatology, any target-derived statistic,
distance-to-domain-edge
```

Model F uses per-station history by construction and is therefore **excluded from every
comparison** and reported only as a ceiling.

### Step 5 — what counts as success

**All** of the following, or the result is FAIL:

1. Model D beats A under **spatial block holdout** by a margin large relative to fold spread.
2. Model D beats A under **leave-cell-out**.
3. Model D beats **IDW (E)**. *This one is decisive.* The audit showed IDW previously won
   because the target was made by IDW; against a **gauge** target that advantage disappears,
   so this becomes a fair test for the first time.
4. Key covariates beat their spatial scrambles, p ≤ 0.05.
5. It **replicates in Telangana**.
6. Effects are physically interpretable with the right sign.
7. No banned feature; no covariate correlating strongly with position.
8. Skill is broad — helps a clear majority of held-out stations, not a few percent.

**A small numerical improvement is not success.** The terrain phase produced a 7.13 mm
apparent gain and a p = 0.048 permutation result that both evaporated under replication.

### Step 6 — what a failure would mean, decided in advance

If D fails against a **measured** target with **year-specific atmospheric state**, then the
conclusion is that within-cell rainfall deviation over India is not predictable from
available covariates at all — and that panchayat-scale prediction is not achievable with
public data. That is a legitimate and valuable result, and it must be reported as such
rather than triggering another covariate cycle.

Per §14 of the previous brief, a failing hypothesis is not rescued: no latitude/longitude,
no station history, no administrative IDs, no per-region models, no tuning against the
held-out blocks.

---

## 3. Conceptual forecast architecture

Offered **conceptually only**, as the brief requires. Each stage is annotated with whether
its inputs are verified. Nothing here is claimed to work.

```
    ECMWF Open Data IFS 0.25°           [VERIFIED accessible, class 5 FORECAST]
    u, v, w, q, tcwv, mucape, tp
                 |
                 v
    COARSE QUANTITATIVE PRECIPITATION   [tp exists; SKILL OVER INDIA UNVERIFIED]
    0.25°, to 10 days
                 |
                 v
    FINE-SCALE CORRECTION               [*** THE UNVERIFIED STEP ***]
    terrain x year-specific flow           this is exactly what has failed
    trained on ERA5 + gauge deviations     three times against an
                                           interpolated target
                 |
                 v
    PANCHAYAT AGGREGATION               [LGD codes available; see
    area-weighted over LGD polygons      PANCHAYAT_READINESS_AUDIT.md]
                 |
                 v
    UNCERTAINTY                         [IFS ensemble available;
    ensemble spread + residual variance  residual variance from step 3]
```

| Component | Source | Status |
|---|---|---|
| Coarse forecast input | ECMWF Open Data IFS 0.25° | **Verified accessible.** Skill over India unverified |
| Fine-scale information | ERA5 year-specific flow/moisture × terrain | Accessible; **value unproven** |
| Training target | KSNDMC per-station JJAS rainfall | **Identified, not obtained** |
| Validation target | Held-out KSNDMC stations + Telangana replication | Same |
| Forecast-time inputs | Class 1–5 only; no JJAS-of-the-target-year | Available |
| Uncertainty | IFS ensemble spread + held-out residual variance | Available |

**The weak link is the third box, and it is the same box that has failed three times.**
What is different is that it would for the first time be trained and tested against measured
rainfall rather than against an interpolation. That is a reason to test it. It is not a
reason to expect it to work.

**Two honest limits on this diagram:**
- It would be demonstrated **in Karnataka**, over ~305 cells and ~12 seasons. Extending to
  the Himalaya or the northeast requires dense gauges there, which do not exist.
- The current annual/JJAS framing is not a forecast at all (see
  [FORECAST_INPUT_OPTIONS.md](FORECAST_INPUT_OPTIONS.md) §1). Moving to this architecture
  means changing the prediction task, not just the covariates.

---

## 4. Recommended sequence

1. **Send the KSNDMC data request.** Longest lead time; everything observational depends
   on it. Requires a human.
2. **Meanwhile, acquire ERA5 JJAS monthly means** (1–2 GB, scriptable, no blocker).
3. **Run precondition 0a** the moment gauge data arrives. If the overlap test fails, stop
   and report — do not proceed to modelling.
4. **Re-run models B and C against the observed target.** This is the cheapest and most
   informative single experiment available: it directly tests whether the audit's central
   claim about the target is correct.
5. **Only then** test model D.
6. **Replicate in Telangana** before reporting anything as a result.
7. **Monitor WINDS.** If its ~55,570 gram-panchayat ARGs are delivered and opened, it is the
   national version of this dataset. It is not actionable now.

---

# 5. FINAL DECISION

## B. NEW FORECAST-TIME ATMOSPHERIC SOURCE IDENTIFIED — READY FOR PROTOTYPE DESIGN

**Why B and not A.** Option A requires a new *observational* source verified and ready for
small-scale validation. The Karnataka network is the strongest finding in this audit and it
very nearly qualifies: 5,929 gauge locations verified against our own grid, 305 covered
cells, a median of 18 gauges per cell, spanning plains to the Western Ghats. But **we have
verified the station geometry, not the rainfall data**. Access is a written request to
KSNDMC, not a download. The brief says not to declare a source verified when it has not
been, and rainfall records we do not hold are not verified.

**Why B is genuinely met.** ECMWF Open Data was verified end to end in this audit: a real
145 MB GRIB2 file retrieved anonymously, its index parsed, 184 messages enumerated, and
`tp`, `w`, `q`, `u`, `v`, `tcwv` and `mucape` confirmed present on 14 pressure levels under
CC-BY-4.0 with no credentials. Paired with ERA5 for the training half — same institution,
same grid, same variable definitions, 1940–present — this is a complete and open
forecast-time input chain, which the project did not have before.

**Why C is wrong.** The data blocker has not merely persisted; it has been **diagnosed**.
The audit found the reason three phases of covariate work failed — the target is an
inverse-distance interpolation from at most four gauges up to 167 km away, over a network
too sparse to contain the structure being sought — and identified a verified network dense
enough to replace it. That is progress, not a dead end.

**What would move this to A:** KSNDMC returning the 2014–2025 daily per-station rainfall
with QC flags and station status. One email is the critical path.

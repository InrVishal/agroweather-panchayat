# Atmospheric features — definitions

**Date:** 2026-09-08 · Implemented in `ATMOSPHERIC_TEST.py :: build_features()`

Every feature is evaluated **per station-day**. This is the first phase in the project
where a covariate changes from one day to the next.

---

## 1. What changed from the four failed phases

| | Phases 1–4 | **This phase** |
|---|---|---|
| Terrain | 0.25° then 30″ | 30″ (unchanged, now a **control**) |
| Wind | **1981–2010 JJAS mean**, 2.5° | **the day's actual wind**, 2.5° |
| Time variation in covariates | **none** | daily |
| Rows | one per cell-year / station-year | one per **station-day** |

The features below are not new *physics*. They are the same orographic quantities the
terrain phase used, re-evaluated against the wind that was actually blowing. If the
hypothesis has content, the difference lives entirely in that substitution.

---

## 2. Inputs

| Symbol | Source | Units |
|---|---|---|
| `u850`, `v850` | NCEP/NCAR R1 daily, 850 hPa | m/s, eastward / northward |
| `w500` | NCEP omega, 500 hPa | Pa/s — **negative is ascent** |
| `q850` | NCEP specific humidity, 850 hPa | kg/kg |
| `t850` | NCEP air temperature, 850 hPa | K |
| `z500` | NCEP geopotential height, 500 hPa | m |
| `pwat` | NCEP precipitable water, whole column | kg/m² |
| `slp` | NCEP mean sea level pressure | Pa |
| `prate` | NCEP precipitation rate, T62 Gaussian | converted to **mm/day** |
| `∇e = (ge, gn)` | ETOPO 2022 30″ elevation gradient at the station | m/m |
| `H = (exx, exy, eyy)` | elevation Hessian at the station | m/m² |

Atmospheric fields are matched by **nearest 2.5° cell** and **exact calendar day**. No
spatial or temporal interpolation — at 2.5° with ~20 grid points over Karnataka,
interpolating would invent gradients the data does not resolve.

---

## 3. Static terrain — the control set (model B)

`elev_mean`, `elev_std`, `elev_relief`, `slope_mag`, `laplacian`

Identical definitions to `TERRAIN_FLOW_TEST.build_fields`, sampled at each station from the
30″ DEM, with `elev_std` and `elev_relief` computed in a ±2.8 km window.

These **already failed** — twice against the IMD grid, once against observed gauges. They
are retained solely so the experiment can answer whether atmospheric state adds anything
*beyond* them. Model B is the bar model C and D must clear.

---

## 4. Atmospheric state — raw fields (model C, part 1)

```
speed = sqrt(u850² + v850²)
```

plus `u850`, `v850`, `w500`, `q850`, `t850`, `z500`, `pwat`, `slp`.

Nine quantities describing the day's synoptic situation: how fast and from where the air is
arriving, how moist it is, whether the large scale is ascending or subsiding, and where the
monsoon trough sits.

**These are almost spatially uniform over Karnataka** (2.5° resolution). Their information is
essentially *temporal*. That is deliberate — see §7.

---

## 5. Terrain × the day's flow — the actual hypothesis (model C, part 2)

```
fu, fv   = u850 / speed , v850 / speed          unit flow vector, per day

upslope_day    = ge·fu + gn·fv                  m per m
aspect_cos_day = upslope_day / (slope_mag + ε)
w_orog_day     = speed × upslope_day            m/s   -- V·∇h
qflux_orog     = q850 × w_orog_day              moisture × forced ascent
curv_day       = fu²·exx + 2·fu·fv·exy + fv²·eyy
```

Each is the terrain-phase quantity with the climatological wind replaced by the day's wind.

- **`upslope_day`** — is this slope facing into today's wind, or away from it? A slope that
  is windward in a westerly surge is **leeward** in an easterly one. A climatology cannot
  express that; this can.
- **`w_orog_day`** — the classical linear-theory orographic forcing `V·∇h`. This was the most
  physically defensible feature in the terrain phase and it failed there. It is the single
  most important feature here.
- **`qflux_orog`** — forced ascent is only useful if the rising air carries moisture. This is
  the physically complete term: **the same terrain lifting dry air produces no rain, and
  lifting a moist monsoon surge produces a great deal.** If regime dependence is the
  explanation for the terrain failure, this is the feature that should capture it.
- **`curv_day`** — terrain curving upward along today's flow concentrates ascent.

---

## 6. Coarse component

**NCEP `prate`, converted to mm/day, at the station's Gaussian cell.**

This is **model precipitation, not ground truth**, and is never described otherwise. It is
independence rating **A**: NCEP R1 does not assimilate precipitation, so it shares no
information with the gauge target.

The residual being modelled is

```
observed gauge rainfall (mm/day)  −  coarse model precipitation (mm/day)
```

and the question is whether atmospheric state explains it at stations and on days the model
never saw.

**Calibrated baselines A1 (offset) and A2 (linear) are mandatory.** In the previous phase,
74.8% of an apparent improvement turned out to be pure bias correction; reporting against a
raw, uncalibrated coarse field would overstate any result. A2 is the reference.

All predictions are clipped at zero — rainfall cannot be negative — applied identically to
every model including the baselines.

---

## 7. Honest characterisation

**Resolution.** The atmospheric fields are 2.5° (~275 km); roughly 20 grid points span
Karnataka. So they carry **temporal** regime information and almost no spatial gradient.
All spatial variation in `upslope_day`, `w_orog_day` and `qflux_orog` comes from the
**terrain**; the atmosphere supplies a smoothly varying, mostly time-dependent multiplier.

This is a real limitation. It is also a **safeguard**: a fine-scale atmospheric field could
act as a spatial lookup table — the leakage trap this project has hit repeatedly. At 2.5°
the atmosphere cannot encode station identity, which is why the permutation test can be run
in two independent modes (§8).

**Consequence for interpretation.** This experiment tests *"does the day's weather regime
modulate the terrain response?"* It cannot test *"does fine-scale atmospheric structure
locate rainfall."* A negative result here does not close the second question, and that
distinction is preserved in the decision document.

**Timing.** Reanalysis daily means are centred on the calendar day; gauge daily totals run
roughly 08:30–08:30 IST. This **±½-day mismatch is real and uncorrected**, because
correcting it would require assumptions about reporting practice that the publisher does not
document. It adds noise; it cannot manufacture signal.

**Causality.** Reanalysis is a same-time analysis, not a forecast. Every result is labelled
**HISTORICAL ATMOSPHERIC-STATE SPATIAL GENERALISATION**. Whether the useful variables exist
in operational forecast products is a separate question, addressed in
[ATMOSPHERIC_DECISION.md](ATMOSPHERIC_DECISION.md).

---

## 8. Permutation controls — two modes

Because the covariates now vary in both space and time, one scramble is not enough:

| Mode | What is shuffled | What it destroys |
|---|---|---|
| **spatial** | the covariate across **stations** | the space–covariate link |
| **temporal** | the covariate across **whole days** | the **time**–covariate link |

**The temporal mode is the one that matters for this phase.** If `qflux_orog` helps only
because it is a re-badged static terrain field, shuffling days will not hurt it. If the
day-to-day variation genuinely carries regime information, shuffling days must destroy it.

---

## 9. Excluded, and why

| Excluded | Reason |
|---|---|
| `lat`, `lon` | position; proven to memorise |
| station code, GP code, district | identity |
| station rainfall history or climatology | a per-station intercept by another name; undefined for an unmeasured panchayat |
| any target-derived statistic | leakage |
| CAPE | not carried in NCEP R1 dailies at this level; **not substituted with a proxy** |
| per-region or per-state fitted models | recreates the identity trap |
| everything else NCEP publishes | the brief asks for a compact physical set, not a feature dump |

Enforced in code: `ATMOSPHERIC_TEST.py` raises `SystemExit` if any banned name reaches the
covariate set, and prints every covariate's correlation with latitude, longitude, the coarse
field and the target.

# IMD API — next steps and credential decision

Based on [IMD_API_MATRIX.md](IMD_API_MATRIX.md) (read from the official reference,
2026-09-07) and [FORECAST_DATA_ARCHITECTURE.md](FORECAST_DATA_ARCHITECTURE.md).

---

## Credential decision

# NO — do not register for IMD credentials yet.

**No credential is required for the next implementation phase, and obtaining one now
would not unblock anything that is actually blocked.**

Three reasons, in order of weight:

1. **The API has no historical data.** No `date`, `from`, `to`, `year`, `start` or `end`
   parameter is documented on any of the 20 documented endpoints. Every one returns
   current state. Model development needs history; the API cannot supply any. All
   training and validation data must keep coming from the IMD Pune gridded download
   portal, which is **already acquired and needs no credentials**.

2. **The rainfall forecasts are not quantitative.** Both
   `subdivision_rainfall_forecast` and `state_district_rainfall_forecast` return a
   coverage *category* (`"Widespread"`, `"Stations [76-100]%"`) and a hex colour — **no
   millimetres**. They cannot serve as the numeric coarse component the additive
   architecture needs.

3. **The current blocker is scientific, not access-related.** The gridded experiment
   returned **FAIL**: no covariate carries transferable fine-scale signal
   (spatial-CV R² = 0.006 at 2°, −0.008 at 1°). That work runs entirely on data already
   on disk. A credential does not help find a covariate that transfers.

**When the answer would change to YES:** when we want (a) a live user-facing product,
(b) a prospective validation series at district scale, or (c) the schemas of the 8
undocumented APIs — particularly **Mausamgram** and the **All India Bulletin**, which
could contain quantitative point forecasts. All are downstream of the science.

**When that time comes** (do not act on this yet): register an account at
`https://api.imd.gov.in/public/register.php`, then configure locally in `.env`:

```
IMD_API_KEY=      # static key, sent as the x-api-key header
IMD_USERNAME=     # exchanged server-side for the short-lived Bearer JWT
IMD_PASSWORD=
```

> Create and register the IMD API account yourself and configure the credentials locally
> in `.env`. **Do not send the key, password, or any JWT in chat, in code, or in a
> commit.** `.env` is git-ignored; `.env.example` holds placeholder names only. The
> frontend must never receive them.

---

## What to do instead — ranked

### 1. Find a covariate that transfers ← the real blocker

The gridded experiment showed the signal is **there** (78% of within-unit variation is a
stable spatial pattern; a per-cell offset recovers 59.4% of variance) but that elevation,
terrain roughness, elevation anomaly and geometric position **cannot locate it on unseen
ground**.

Physically motivated candidates, none of which is a coordinate:

| Candidate | Why it might transfer |
|---|---|
| **Windward/leeward aspect** — terrain gradient dotted with prevailing monsoon flow | Directly encodes the orographic mechanism, and has the sign reversal built in (Western Ghats windward vs. Himalayan rain shadow) — the failure mode a single linear elevation term cannot represent |
| **Upslope distance / fetch** along the flow direction | Distinguishes a first-ridge cell from one behind two ranges |
| **Terrain convergence / curvature** | Concave terrain focuses moisture flux |
| **Land cover, vegetation index** | Surface control on evapotranspiration and convection |
| **Distance to coast along the flow vector** (not isotropic `dist_edge`, which failed) | The isotropic version was worse than its own scramble; a directional version is a different quantity |

**Same acceptance bar as before, no exceptions:** permutation against a spatial scramble,
leave-units-out, spatial block CV, replication across coarse-unit sizes, and it must beat
IDW interpolation. Anything that only improves in-sample fit is the node-identity trap.

Needs no credentials. Data already on disk.

### 2. Verify `basinqpf` units — the one open quantitative question

`basinqpf` is the **only** IMD forecast that looks quantitative (`Day1…Day5` plus `AAP`,
Average Areal Precipitation, with basin `Area (Sq. Km.)`). Its **units are not
documented**. QPF is conventionally mm, but that is a convention, not evidence.

If `AAP` is mm, it is the only quantitative coarse rainfall forecast IMD offers — which
would change the forecast architecture. Resolving it requires either a credential or a
documentation update, so it is **parked as a known unknown**, not assumed either way.

### 3. Investigate an open NWP source separately

For a genuine quantitative coarse forecast field, ECMWF open data or NOAA GFS are more
likely routes than the IMD API. **Do not start this while item 1 is open** — §23's rule
against changing multiple data sources at once applies, and a quantitative coarse field
is worthless without a covariate that can refine it.

### 4. Panchayat geometry — parallel, independent

LGD codes and hierarchy, village polygons, dissolve to GPs, **measure and publish coverage
per state**. Independent of everything above and unblocked. Yields stable IDs regardless
of how the science resolves.

### 5. Correct `imd_endpoints.py` — deferred

Its three endpoint paths are wrong, and its expected fields (`rainfall_day1…day5`,
`rainfall_mm` from AWS/ARG) **do not exist in the documented schemas**. Correcting it
needs a live key to verify against, so it stays as-is with its own
`VERIFIED_AGAINST_OFFICIAL_DOCS = False` flag doing its job.

---

# API STATUS

**Credentials required:** **NO** — not for the next phase.

### Best IMD API for rainfall observations

**`districtrainfall`** (`/api/v1/districtrainfall`) — the only documented endpoint giving
quantitative rainfall in mm at an administrative unit: daily, weekly, cumulative and
monthly actual plus normal and departure, per district (~780 units). **Caveat: current
state only, no history**, so a validation series can be accumulated going forward but
never backfilled.

For **point** observations, **`current_wx`** carries `Last 24 hrs Rainfall` in mm.

### Best IMD API for forecasts

**`basinqpf`** (`/api/v1/basinqpf`) — the only forecast product that appears quantitative
(`Day1…Day5`, `AAP` = Average Areal Precipitation, basin area in km²), 5-day horizon.
**Units are not documented and must be verified before use.**

If a quantitative field is required and `basinqpf` does not deliver it, **IMD documents no
usable numeric rainfall forecast at all**. `state_district_rainfall_forecast` (5-day,
~780 districts) is the best *categorical* forecast and serves only as a **baseline**.

### Best IMD API for station data

**`current_wx`** — station observations *including* `Last 24 hrs Rainfall` in mm.

Notably **not** `aws_data`: despite ARG meaning Automatic Rain Gauge, **its documented
payload contains no rainfall field** (temp, dew point, RH, wind, MSLP, min/max temp,
lat/lon, weather code, nebulosity, feels-like). `aws_data` is useful for meteorological
covariates and station coordinates, not for rainfall.

### Panchayat ground truth available?

# NO

Nothing at panchayat scale exists in the IMD API or in any source identified. The
arithmetic is decisive: resolving a ~3.6 km panchayat needs roughly **253,600** stations;
IMD's real-time network has **2,395** — short by **106×**. At 37 km mean spacing the
AWS/ARG network is **sparser than the 0.25° gridded product already in hand (~26 km)**, so
interpolating it would yield a coarser, noisier target, not a finer one. And an
interpolated field is not independent ground truth — validating a downscaler against our
own smoothing assumption is circular.

### Can we build genuine Panchayat forecasting now?

# NO

Three independent blockers, any one of which is sufficient:

1. **No panchayat-scale ground truth** — cannot train, cannot validate.
2. **No transferable covariate** — proven by experiment, spatial-CV R² ≈ 0.
3. **No quantitative coarse forecast field** from IMD — the forecasts are categorical, and
   there is no history to train a forecast model on.

### What is the actual blocker?

**Ranked, and none of them is the API key:**

1. **A covariate that transfers to unseen geography.** The signal exists (59.4% recoverable
   with per-cell history) and the architecture can carry it. Nothing available can locate
   it on ground the model has not seen. **This is the live scientific problem.**
2. **Panchayat-scale ground truth**, which does not exist and is not created by any
   amount of interpolation.
3. **A quantitative coarse forecast field**, absent from the IMD API as documented.
4. Panchayat geometry — real, but tractable and independent.

*Not* a blocker: the IMD API key.

### What should we build next?

**Directional and terrain-flow covariates on the 0.25° grid** — windward/leeward aspect
relative to monsoon flow, upslope distance, terrain convergence — tested under the exact
protocol that produced the FAIL: permutation against spatial scrambles, leave-units-out,
spatial block CV, replication at 1° and 2°, and beating IDW interpolation.

It uses data already on disk, needs no credentials, and attacks the one blocker that
actually stands between here and a defensible fine-scale model. If a covariate finally
survives that bar, the ground-truth question becomes worth revisiting. If none does, that
is a real result too, and it should be reported as one rather than routed around with
frontend work.

---

**Frozen baseline untouched:** `train_model.py`, `residual_test.py`, `resolution_test.py`,
`model_artifacts.npz` unmodified; metrics remain **86.8099 / 123.9227 / 199.6597**.
No frontend code written. No credentials requested. No panchayat prediction claimed.

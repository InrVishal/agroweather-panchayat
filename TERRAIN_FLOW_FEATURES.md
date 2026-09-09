# Terrain-flow features — definitions

Every formula implemented in `TERRAIN_FLOW_TEST.py :: build_fields()`.
All fields are computed on the 0.25° IMD grid and are **time-invariant** — they describe
geography, not weather in any particular year.

---

## 1. Inputs

| Symbol | Source | Notes |
|---|---|---|
| `e(lat,lon)` | `elev_mean` from `imd_grid_dem.npz` (ETOPO 2022 60″, aggregated) | metres |
| `u, v` | `flow_u`, `flow_v` from `imd_grid_flow.npz` | NCEP/NCAR R1 850 hPa JJAS climatology 1981-2010, m/s, eastward/northward |
| `ever` | land / in-domain mask | from the IMD rainfall analysis |

**Ocean and no-DEM cells are set to `e = 0` (sea level) before differentiation.** This is
physically correct at a coastline — the terrain genuinely does fall to sea level — and it
is what makes coastal orographic slope a meaningful quantity rather than an edge artifact.
17 cells (0.34% of rows) have `land_frac = 0`: the 60″ DEM found no above-sea-level
sample although IMD's rainfall analysis covers them. They are filled at 0 m and the count
is printed in the leakage audit rather than hidden.

Grid spacing in metres, with the cosine correction applied per latitude row:

```
dy = 0.25° × 111,320 m
dx = 0.25° × 111,320 m × cos(lat)
```

---

## 2. Terrain derivatives (no flow information)

```
ge = ∂e/∂x        eastward gradient   (m/m)
gn = ∂e/∂y        northward gradient  (m/m)

slope_mag = √(ge² + gn²)

exx = ∂ge/∂x      eyy = ∂gn/∂y      exy = ∂ge/∂y
laplacian = exx + eyy
```

`laplacian` < 0 over ridges (convex), > 0 over valleys and basins (concave). It is a pure
terrain-geometry measure with no directional information.

These, plus `elev_mean`, `elev_std` and `elev_relief` from the existing DEM product, form
the **terrain control set** (model B). They are the "elevation alone" hypothesis that
already failed, retained here so the experiment can answer whether flow-relative features
add anything *beyond* them.

---

## 3. Flow direction

```
speed = √(u² + v²)
fu = u / max(speed, ε)      fv = v / max(speed, ε)        ε = 1e-9
```

`(fu, fv)` is the unit vector pointing **in the direction the air travels**. It is a
per-cell field from the reanalysis — **not one globally constant direction**, which the
brief explicitly warns against. Over India in JJAS it ranges from strongly westerly over
the Arabian Sea to southwesterly over the Bay of Bengal, so the three broad regimes the
brief mentions (Arabian Sea branch, Bay of Bengal branch, Himalayan interaction) emerge
from the data rather than being hand-encoded.

Observed on the grid: speed 0.1–14.6 m/s (median 4.6), 81.3% of cells with a westerly
component.

---

## 4. Flow-relative features

### 4.1 `upslope` — the core orographic quantity

```
upslope = ge·fu + gn·fv          (m/m)
```

The directional derivative of elevation **along the flow**: how much the terrain rises
per metre the air travels.

- `upslope > 0` — terrain **rises into** the flow → **windward** → ascent → enhancement
- `upslope < 0` — terrain **falls away** from the flow → **leeward** → descent → rain shadow

Observed range: **−0.0478 … +0.0747 m/m**.

### 4.2 `aspect_cos`, `aspect_sin` — orientation independent of steepness

```
aspect_cos = upslope / (slope_mag + ε)
aspect_sin = (ge·(−fv) + gn·fu) / (slope_mag + ε)
```

`aspect_cos` is the cosine of the angle between the terrain gradient and the flow
direction: **+1** = slope faces directly into the wind (windward), **−1** = directly away
(leeward), **0** = slope runs parallel to the flow. `aspect_sin` is the cross-flow
component.

This is the `cos(aspect − flow_direction)` / `sin(aspect − flow_direction)` representation
the brief asks for, expressed as a normalised dot product rather than via an angle
subtraction so it stays numerically stable where the terrain is flat.

Separating orientation (`aspect_cos`) from steepness (`slope_mag`) matters: it lets the
model distinguish "steep but sideways-on" from "gentle but facing the wind".

### 4.3 `w_orog` — orographic uplift velocity

```
w_orog = speed × upslope         (m/s)
```

The vertical velocity forced on the air by the terrain — the classical linear-theory
orographic forcing term, `w = V·∇h`. Physically this is the most direct predictor of
orographic precipitation: it combines *how fast* the air arrives with *how steeply* the
ground rises into it.

Observed range: **−0.228 … +0.275 m/s**.

### 4.4 `curv_flow` — terrain convergence along the flow

```
curv_flow = fu²·exx + 2·fu·fv·exy + fv²·eyy
```

The second directional derivative of elevation along the flow (`f·H·f`, H the Hessian).
Positive means the terrain is curving upward along the flow — ascent is *increasing*,
which concentrates uplift. Negative means the slope is easing off.

This is the defensible DEM-derived convergence measure the brief asks for in §2C. It is
not an invented index: it is the second-order term of the same Taylor expansion whose
first-order term is `upslope`.

### 4.5 `upwind_rise_50`, `upwind_rise_100` — accumulated ascent

```
upwind_rise_D = e(here) − e(point D km upwind along the flow)
```

with the upwind point at

```
Δlat = −fv · D / 111.32          Δlon = −fu · D / (111.32 · cos lat)
```

sampled by nearest neighbour and clipped to the grid. Positive means the air has climbed
to reach this cell. This distinguishes a first-ridge cell from one sitting behind two
ranges that have already rained the moisture out.

This is the brief's §2D "exposure / distance to rising terrain", expressed as an
**elevation difference over a fixed distance** rather than as a "distance to rising
terrain" search. That choice is deliberate: a distance-to-first-rise search needs an
arbitrary threshold for what counts as "rising", and its output is discontinuous. An
elevation difference over a fixed fetch needs no threshold and is continuous everywhere.
Two fetches (50 km, 100 km) are used because the relevant scale is not known a priori.

### 4.6 `land_fetch` — directional over-land distance

Stepping **upwind** in 25 km increments (max 1500 km), the distance at which the path
first leaves the observed domain:

```
land_fetch = distance travelled over land before this cell, along the flow
```

Physically: how much moisture has already been rained out en route. A coastal cell with
the sea immediately upwind gets fresh maritime air; a cell 800 km inland does not.

**This is a directional replacement for `dist_edge`**, the isotropic distance-to-edge
covariate that failed badly in the previous experiment (scrambling it *improved* MAE by
7.2 mm). Isotropic distance carries no physics — it is a proxy for "how far inland,
in any direction", which is close to a coordinate. `land_fetch` is measured along the
actual flow and is a different quantity. `dist_edge` itself is on the banned list.

---

## 5. Feature groups

| Group | Features | Question it answers |
|---|---|---|
| **B — terrain control** | `elev_mean`, `elev_std`, `elev_relief`, `slope_mag`, `laplacian` | does terrain alone help? (already expected to fail) |
| **C — flow-relative** | `aspect_cos`, `aspect_sin`, `upslope`, `w_orog`, `curv_flow`, `upwind_rise_50`, `upwind_rise_100`, `land_fetch` | does orienting terrain to the monsoon flow add transferable signal? |
| **D — both** | B ∪ C | the full physical hypothesis |

Every model additionally carries each feature's **interaction with the coarse rainfall
level** (inherited from `covariate_block` in the established architecture): orographic
enhancement scales with how wet the incoming air is, so a fixed additive offset in mm
would be the wrong functional form.

---

## 6. Excluded, and why

| Excluded | Reason |
|---|---|
| `lat`, `lon`, `dlat`, `dlon` | pure position — proven to memorise (p = 0.9633 previously) |
| `cell`, `cid`, subdivision / administrative IDs | identity |
| per-cell rainfall history, climatological offset | a per-cell intercept by another name; unavailable for an unseen location |
| any target-derived statistic | leakage |
| `dist_edge` (isotropic) | already failed; replaced by the directional `land_fetch` |
| distance-to-first-rising-terrain | needs an arbitrary threshold and is discontinuous — §2D says omit rather than proxy |
| per-region or per-state fitted models | recreates the identity trap (§10) |

---

## 7. Honest characterisation of the flow field

- It is a **1981-2010 climatology**, so it describes the *average* JJAS circulation, not
  any particular year. This is deliberate: the hypothesis is about persistent terrain
  geometry relative to prevailing flow, and a year-varying wind would let the residual fit
  meteorology instead.
- Its native resolution is **2.5° (~275 km)**, far coarser than the 0.25° terrain. So all
  fine-scale variation in these features comes from the **terrain**, with the wind
  supplying a smoothly varying orientation. That is the intended design, and it is also
  why the flow field cannot itself act as a fine-scale spatial coordinate.
- 850 hPa is a **standard diagnostic level** for the low-level monsoon jet, not a tuned
  choice. No other level was tried, so no selection has occurred on this axis.

# Atmospheric regime analysis

**Date:** 2026-09-08 · `atmospheric-1.0.0`, seed `20260907`
Regimes are defined **from predictor variables only** — never from observed rainfall, and
never by clustering on the held-out target. All values **mm/day**, spatial block CV.

---

## 1. Why this section exists

The terrain phase failed for a specific, measured reason: **the same terrain produces
different rainfall responses in different regions.** A model fitted on the Western Ghats was
+383 mm worse than nothing on the interior.

The hypothesis was that atmospheric state supplies the missing regime information. So the
question is not only *"is the model better on average?"* but **"is it better specifically
where the static terrain model failed?"**

---

## 2. Performance by regime

`A2` = calibrated block baseline · `B` = + terrain · `D` = + terrain + atmosphere.
**`D − B` is the quantity of interest: what atmosphere adds beyond terrain.**

| Regime (predictor-defined) | n | MAE A2 | MAE B | MAE D | D−A2 | **D−B** |
|---|---|---|---|---|---|---|
| **flow speed low (<p33)** | 499,708 | 8.754 | 8.693 | 7.493 | −1.262 | **−1.200** |
| **flow speed high (>p67)** | 499,675 | 15.169 | 13.612 | 14.451 | −0.718 | **+0.838** |
| moist `q850` > p67 | 499,354 | 13.510 | 11.959 | 11.942 | −1.568 | −0.017 |
| dry `q850` < p33 | 499,032 | 8.185 | 8.117 | 7.754 | −0.431 | −0.362 |
| ascent `ω₅₀₀` < 0 | 889,237 | 12.573 | 11.612 | 11.569 | −1.004 | −0.043 |
| subsidence `ω₅₀₀` > 0 | 624,091 | 8.439 | 7.920 | 7.509 | −0.930 | −0.411 |
| westerly flow (225–315°) | 38,091 | 11.130 | 11.148 | 10.699 | −0.432 | −0.450 |
| other flow direction | 1,476,278 | 10.861 | 10.062 | 9.874 | −0.987 | −0.188 |
| windward `upslope_day` > 0 | 691,093 | 11.529 | 10.788 | 10.748 | −0.781 | −0.041 |
| leeward `upslope_day` < 0 | 823,276 | 10.312 | 9.503 | 9.179 | −1.133 | −0.324 |

---

## 3. The result contradicts the mechanism it was meant to confirm

**Atmosphere helps most when the flow is weak (−1.200) and actively hurts when the flow is
strong (+0.838).** That is a 2.0 mm/day swing, and it is the largest regime effect in the
table — but it points the wrong way.

Orographic reasoning predicts the opposite. Forced ascent is `w = V·∇h`: it scales with wind
speed. If terrain×flow interaction were supplying regime information, its value should be
**greatest during strong monsoon flow**, when air is being driven hardest against the hills.
Instead the model degrades in exactly those conditions and earns its keep in weak, low-wind
situations where orographic forcing is weakest.

The other rows say the same thing more quietly. Where orographic physics should be most
active, atmosphere adds nothing beyond terrain:

- **windward** (`upslope_day` > 0): **−0.041** — essentially zero
- **moist** (high `q850`): **−0.017** — essentially zero
- **ascent** (`ω₅₀₀` < 0): **−0.043** — essentially zero

Where the physics should be least active, it does more:

- **leeward**: −0.324 · **subsidence**: −0.411 · **dry**: −0.362 · **low flow**: −1.200

A moisture-times-uplift mechanism cannot produce that ordering.

**The more economical explanation:** the atmospheric fields carry information about *how much
rain fell overall that day* — the coarse magnitude — and the model uses it to scale its
corrections. On quiet, low-rainfall days that scaling is easy and reliable (MAE A2 8.75).
On heavy monsoon-surge days the totals are large (MAE A2 15.17), the corrections are large,
and they overshoot. This is amplitude control, not orographic physics.

---

## 4. Permutation — the terrain×flow interactions fail; only the bulk fields survive

20 spatial and 20 temporal scrambles each, under spatial block CV. Real MAE = 9.895.

| Covariate | mode | scrambled | diff | p | verdict |
|---|---|---|---|---|---|
| **`w_orog_day`** (`V·∇h`) | spatial | 9.898 | −0.004 | 0.190 | no signal |
| | temporal | 9.897 | **−0.002** | 0.048 | real better |
| **`qflux_orog`** (`q·V·∇h`) | spatial | 9.899 | −0.005 | 0.095 | no signal |
| | temporal | 9.897 | **−0.002** | 0.048 | real better |
| **`upslope_day`** | spatial | 9.895 | −0.000 | 0.524 | no signal |
| | temporal | 9.893 | **+0.002** | 1.000 | **SCRAMBLED BETTER** |
| `q850` | spatial | 9.920 | −0.025 | 0.048 | real better |
| | temporal | 9.902 | −0.007 | 0.095 | no signal |
| **`pwat`** | spatial | 9.932 | −0.037 | 0.048 | real better |
| | **temporal** | 9.950 | **−0.055** | 0.048 | **real better** |
| `w500` | spatial | 9.894 | +0.001 | 0.619 | no signal |
| | temporal | 9.893 | +0.002 | 0.810 | no signal |
| `u850` | spatial | 9.917 | −0.022 | 0.048 | real better |
| | temporal | 9.905 | −0.010 | 0.048 | real better |
| **`speed`** | spatial | 9.932 | −0.037 | 0.048 | real better |
| | temporal | 9.924 | −0.029 | 0.048 | real better |

**The three features carrying the hypothesis all fail.** `w_orog_day` and `qflux_orog` reach
p = 0.048 on the temporal shuffle while improving MAE by **0.002 mm/day** — 0.02% of the
error, on a target averaging 8.28 mm/day. Statistically significant and scientifically
meaningless. `upslope_day` is **worse than its own scramble** (p = 1.000).

**What does carry signal is bulk moisture and wind** — `pwat` (−0.055 temporal), `speed`
(−0.037), `u850`, `q850`. These are real and pass in both modes. They are also **0.2–0.6% of
MAE**, and they are not terrain interactions: they describe how wet and windy the day was,
which is amplitude information, exactly as §3 inferred.

**`w500` — large-scale vertical motion — carries no signal at all**, in either mode. At 2.5°
it is too coarse to say anything about a 5 km gauge.

### One apparent contradiction, resolved

`pwat` passes the **temporal** shuffle (−0.055, p = 0.048), yet the temporal *holdout* shows
atmosphere making the model **worse** (+0.195). Both are true and they measure different
things.

The permutation runs under **spatial** block CV, where every test day is also a training day.
Shuffling days breaks the day-to-day matching *within a period the model has already seen*,
and that matching does help. The temporal **holdout** asks whether the fitted relationship
carries to *years never seen at all* — and it does not.

So: the atmospheric fields contain genuine day-to-day information, and that information does
not generalise across years.

---

## 5. Does it help where terrain failed?

| | |
|---|---|
| Station-days where atmosphere beats terrain-only | **52.7%** |
| **Stations** helped | **61.2%** |
| Top 1% of stations account for | 12.2% of the gain |
| Top 5% | 44.5% |
| Top 10% | **76.2%** |

Broader than the annual Karnataka experiment (52.6% of stations, top 1% = 66% of the gain),
so this is a real improvement in breadth. But **station-days are a coin flip (52.7%)**, and
**76% of the total gain still comes from a tenth of the stations.**

And the leave-region-out test — the direct re-run of the failure this phase set out to fix —
shows terrain-only (B) beating terrain+atmosphere (D) in **both** directions, with D **worse
than the coarse baseline** when the Ghats are held out (+0.368).

**The specific failure this phase was designed to repair is not repaired.**

---

## 6. Summary

| Question | Answer |
|---|---|
| Do atmospheric variables distinguish regimes? | **Yes** — a 2.0 mm/day swing between low- and high-flow conditions |
| Is the pattern physically interpretable? | **Yes, and it contradicts the hypothesis** — help where orographic forcing is weakest, harm where it is strongest |
| Do terrain×flow interactions carry signal? | **No.** `upslope_day` is worse than its scramble; `w_orog_day` and `qflux_orog` are worth 0.002 mm/day |
| Does anything carry signal? | Bulk moisture and wind (`pwat`, `speed`, `u850`), worth 0.02–0.06 mm/day — amplitude, not orography |
| Does it help where terrain failed? | **No.** Terrain-only wins both leave-region-out directions |

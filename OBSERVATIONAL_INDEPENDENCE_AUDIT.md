# Independence audit

**Date:** 2026-09-08 · Companion to
[OBSERVATIONAL_DATA_AUDIT.md](OBSERVATIONAL_DATA_AUDIT.md)

Rating scale, as specified:

| | |
|---|---|
| **A** | Genuinely independent physical observation or forecast |
| **B** | Partially independent |
| **C** | Substantially dependent on IMD / gauge data |
| **D** | Derived or interpolated from the same information — **unsuitable as independent validation** |

No dataset rated C or D is described anywhere in this project as independent ground truth.

---

## 1. What the target actually is — the reference point for every rating

Everything here is judged against **IMD4**, the 0.25° gridded daily rainfall we hold:

- Built by **Shepard (1968) inverse-distance interpolation**
- From **6,955 archived stations**, of which **~2,600 report in a typical year**
- Using **minimum 1, maximum 4** neighbouring stations
- Within a **1.5° (167 km)** radius
- **5,840 of the 6,955 stations are State Government rainfall reporting stations**

That last line is the crux of most of the ratings below. IMD4 is not "IMD's own gauges" —
it is **overwhelmingly a state-government gauge product**, interpolated by IMD. Any Indian
gauge dataset therefore carries a real risk of partial overlap with our target's inputs,
and it is not usually possible to prove otherwise from published documentation.

**The strongest single conclusion of this audit is a D rating on our own target for the
purpose we were using it.** IMD4 is fine as a *coarse* rainfall field. It is **D** as a
fine-scale validation target, because at 0.25° it is largely the interpolation's own
geometry rather than observed rainfall (audit §0).

---

## 2. Ratings

### A — genuinely independent

**ECMWF Open Data (IFS / AIFS forecasts) — A.**
Physics-based NWP from ECMWF's assimilation system. Assimilates global observations
(satellite radiances, radiosondes, aircraft, surface pressure) — **not Indian rain gauges,
and not rainfall at all**: precipitation is a model *output*, never assimilated. Contains no
information derived from IMD4. Fully independent as an input, and structurally incapable of
being circular with a rainfall target.

**ERA5 — A.** Same reasoning. ERA5 assimilates surface pressure, wind, temperature and
humidity observations; precipitation is free-running model output. Independent of IMD4.
*Caveat:* ERA5 precipitation being independent does **not** make it good — it is a modelled
field that smooths extremes and mishandles convection. Independent and unreliable are
different axes.

**ERA5-Land — A**, and irrelevant for precipitation (see matrix §3).

**GSMaP standard (MVK) — A.** Microwave + infrared retrieval, no gauge adjustment. Genuinely
independent satellite observation of precipitation.

**IMD Doppler radar, raw reflectivity — A.** An independent physical measurement of the
atmosphere. Rated A only in its *raw* form; see C below for adjusted QPE.

### B — partially independent

**GPM IMERG Early / Late — B (close to A).**
Near-real-time; carries only a **monthly climatological** calibration inherited from the
Final run's gauge combination. No concurrent gauge information enters. The residual
dependence is a slowly varying bias correction, not a per-event or per-year adjustment. This
is the version to prefer wherever independence matters — and it is also the forecast-time
version.

**GPM IMERG Final — B.**
Adjusted to a monthly satellite-gauge combination built on **GPCC**. GPCC assembles national
met-service reports, and India contributes to GPCC. So Final carries **indirect, monthly,
large-scale** dependence on the same national gauge stream that feeds IMD4. It is not
derived from IMD4, and the adjustment is monthly and coarse, so sub-monthly and within-cell
structure remains substantially satellite-driven. Usable as a training target **only with
the circularity caveat stated**, and never as the sole validation.

**IMDAA — B.**
Assimilates observations including Indian surface data, so not fully independent of the
national observing system. But it does **not** assimilate IMD4, and precipitation is model
output rather than an assimilated field. Its *dynamical* variables (w, q, u, v at 12 km) are
safe as inputs. Its precipitation should not be used as a target.

**IMD AWS / ARG — B.**
A physically separate network from the manual gauges that built IMD4, installed from
~2006–2010 under IMD modernisation. Genuinely different instruments at different sites.
Downgraded from A because both are run by IMD, siting practice may correlate, and we cannot
verify from documentation whether any AWS/ARG feeds have since entered the gridding archive.

**KSNDMC Karnataka telemetric rain gauges — B.** *This rating carries the most weight, so
the reasoning is set out in full in §3.*

**Telangana TGDPS AWS — B.** Same structure of argument as Karnataka: a state disaster/
planning network distinct from the revenue-department gauges that feed IMD4, but with
unverifiable overlap. Additionally, TGDPS explicitly states it produces *integrated
AWS + DES + IMD* mandal rainfall — so **the published mandal product is a merged field and is
rated C**; only the raw per-AWS station series would be B.

**WINDS — B (provisional).** Explicitly designed to integrate IMD, state and private
networks into one pool. That integration is its purpose, so overlap with IMD sources is
certain by design. Rateable properly only once the data model is published.

### C — substantially dependent

**CHIRPS v3.0 — C.**
Infrared satellite estimates blended with **in-situ station observations**, on a
station-derived high-resolution climatology. Its Indian station inputs come from the same
global archives that carry Indian national data. Fine-scale detail derives substantially
from the climatology, which is itself station-built. **Not independent ground truth over
India.**

**GSMaP_Gauge / GSMaP_CPC / GSMaP_ISRO — C.** Adjusted to the NOAA/CPC unified gauge
analysis, which incorporates Indian gauge reports.

**Gauge-adjusted radar QPE — C.** Operational QPE is bias-corrected against rain gauges. The
adjustment is what makes it quantitative and is also what removes its independence.

**India-WRIS rainfall layers — C to D.** Largely a redistribution of IMD gridded products and
state agency data. Whatever is IMD-derived is **D**; CWC and state-WRD station holdings could
be B, but nothing was verified (both endpoints timed out).

**Telangana published mandal rainfall — C.** Integrated AWS + DES + IMD by TGDPS's own
description.

### D — unsuitable as independent validation

**IMD National Data Centre gauge archive — D.**
The best rainfall data in India, and it **is** the source of IMD4. Comparing our model
against it would compare a model against its own target's inputs. (It would be an excellent
*training* source — that is a different use, and it is not obtainable anyway.)

**IMD 0.25° gridded rainfall (IMD4) as a fine-scale target — D.**
See §1. It is a legitimate coarse rainfall field and an illegitimate 25 km truth.

**Any IDW / kriging / spline interpolation of gauges onto panchayats — D.**
This is the trap the brief names explicitly and it deserves restating with the audit's
evidence behind it: **IMD4 already is such an interpolation, and building another one on top
would compound the artifact rather than measure anything.** A model validated against
interpolated panchayat rainfall would be scored on its ability to imitate an interpolation
algorithm. That is not validation.

---

## 3. The Karnataka overlap question, in full

This matters because the whole proposed next step rests on it.

**The risk.** IMD4 draws 5,840 of 6,955 stations from state government networks. Karnataka
is one of the most densely gauged states in India — IMD's paper singles out the south
peninsula as its highest-density region. If KSNDMC's telemetric gauges are in IMD's
gridding archive, then validating a downscaling model on KSNDMC data while training on IMD4
is partly circular.

**What is known.** The KSNDMC telemetric network at gram panchayat level dates from
~2014. IMD4 as published by Pai et al. covers 1901–2010 and is extended operationally with
the same station archive; that archive is built from long-record, quality-controlled
stations with the daily varying network averaging ~2,600 reports. Karnataka's contribution
to *that* stream is its revenue/DES taluk-level gauges (~750 taluks), not 6,495 telemetric
GP-level units. **We could not verify this from documentation and therefore do not claim
it.** Rating stays **B**.

**Why the experiment is still valid even under the worst case.** Three independent reasons:

1. **Scale.** Even if every KSNDMC gauge fed IMD4, IMD4 uses **at most 4 stations within
   1.5°** per grid point. The within-cell *deviations* among 18 gauges in one cell cannot be
   present in a field constructed from ≤4 stations up to 167 km away. The information we
   would validate against is, by construction, absent from the target.

2. **Direction.** The circularity that matters is target→feature leakage. Here the gauges
   would be the **target** and IMD4 the coarse **input**. The failure mode this creates is a
   *pessimistic* one — an inflated coarse baseline — not an optimistic one. It would make a
   PASS harder to obtain, not easier.

3. **Testable.** The overlap is measurable rather than assumed. Comparing the KSNDMC cell
   mean against the IMD4 cell value gives the answer directly: near-perfect agreement would
   indicate the same stations drive both; realistic scatter would indicate they do not. That
   check is written into the experiment design as a **precondition**, not an afterthought —
   see [OBSERVATIONAL_NEXT_STEPS.md](OBSERVATIONAL_NEXT_STEPS.md) §2, step 0.

**What we will not do.** We will not describe KSNDMC as independent ground truth in any
report until check 3 has been run and reported. It is "the densest verified gauge network
available, independence B, overlap untested."

---

## 4. Circularity risks, named

| Proposed use | Risk | Verdict |
|---|---|---|
| CHIRPS or IMERG Final as fine-scale target, validated against Indian gauges | Both are gauge-calibrated; the model is scored on reproducing gauge-derived information using gauge-derived information | **Do not do without a gauge-independent held-out set** |
| IDW of gauges → panchayat rainfall as target | Validating a model against an interpolation | **Prohibited** |
| IMD4 as fine-scale target | Target is ≤4-station IDW; ~59% of cells contain no station | **Prohibited at 0.25°; fine at coarse scale** |
| ERA5 precipitation as target | Model output, not observation | **Input only, never target** |
| ERA5 / ECMWF dynamics as input, gauges as target | None — different physical quantities, different institutions, no shared rainfall data | **Clean** |
| IMERG Early/Late as input, gauges as target | Weak monthly climatological dependence only | **Acceptable, state the caveat** |
| KSNDMC gauges as target, IMD4 as coarse input | Possible station overlap | **Test first (§3), then proceed** |

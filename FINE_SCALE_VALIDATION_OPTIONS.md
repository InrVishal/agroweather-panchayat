# Fine-scale validation options

**Date:** 2026-09-08 · Companion to
[OBSERVATIONAL_DATA_AUDIT.md](OBSERVATIONAL_DATA_AUDIT.md)

The question for each source, answered explicitly as the brief requires:

> **Can this produce a legitimate fine-scale validation target?**

"Fine-scale" means: capable of resolving rainfall variation **inside** a 0.25° cell
(706 km², ~51.6 gram panchayats).

---

## 1. Verdicts

### IMD 0.25° gridded rainfall (IMD4) — **NO**

Already in use, and the audit's central finding is that it **cannot become a fine-scale
target**, not merely that it has not yet.

It is Shepard IDW from **at most 4 stations within 167 km**, from a network averaging
~2,600 stations/year over 3.49 M km². Roughly **59% of cells contain no gauge in a given
year**. Its effective information spacing (36.6 km) is **1.38× coarser than the grid it is
published on** (26.6 km).

Sub-cell variation in this field is therefore substantially **interpolation geometry** —
an artifact of where stations sit — not observed rainfall. This is why the persistent
residual is ~78% stable, why per-cell history recovers 59.4% of it, and why IDW beat every
physical model: the target was made by IDW.

**A finer grid was never finer information.** No modelling choice can extract from this
field information it does not contain.

### IMD National Data Centre station archive — **YES in principle, at station locations. Not obtainable.**

Real point measurements, 1901–present, ~6,955 stations. As *point* observations these are
legitimate fine-scale truth at the locations observed — and they are the one dataset that
would let us bypass the interpolation entirely.

Blocked on two counts: **not downloadable** (paid request workflow at `dsp.imdpune.gov.in`,
no programmatic access), and **independence D for validating a model trained on IMD4**,
since it is that product's own source. Usable for training if obtained; not for independent
validation.

### IMD AWS / ARG — **NO, for a structural reason**

2,590 stations → **36.7 km mean spacing → 0.52 stations per 0.25° cell**.

**The network is sparser than the grid it would have to refine.** With half a station per
cell it cannot describe within-cell variation under any processing. It is a second
coarse-scale observation, not a fine-scale target. Independent of the resolution problem,
the public API documents no rainfall field and offers no historical access.

This is worth stating plainly because it was the open question from the previous phase:
**IMD API credentials would not have unblocked this.**

### KSNDMC Karnataka telemetric rain gauges — **YES. The only verified option.**

Measured in this audit against our own grid:

| | |
|---|---|
| Gauge locations verified | **5,929**, all inside our analysed land cells |
| Usable 0.25° cells covered | **305** (6.2% of 4,940) |
| Gauges per covered cell | **median 18**, mean 19.4, max 83 |
| Cells with ≥ 10 gauges | 249 |
| Mean spacing | **5.4 km** |
| Terrain span | plains → Western Ghats, relief to **1,470 m** |

With ~18 gauges in a 706 km² cell, the within-cell rainfall distribution is **measured**.
That is what nothing else in this project has offered.

**Legitimate for:**
- Per-station rainfall as a point target at ~5 km scale
- The **within-cell distribution** — mean, spread, and each station's persistent deviation
  from its cell mean
- Honest spatial-transfer testing: fit on some cells, predict stations in cells never seen

**Not legitimate for:**
- Claiming national capability. 305 cells in one state.
- Panchayat *forecasting* on its own — it is an observation record, not a forecast input.
- Assuming full coverage: **~54% of gauges reported defunct in 2025**. Station availability
  must be checked per year and reported, not assumed.
- Being called "independent ground truth" before the overlap test in
  [OBSERVATIONAL_INDEPENDENCE_AUDIT.md](OBSERVATIONAL_INDEPENDENCE_AUDIT.md) §3 has run.

### Telangana TGDPS — **PARTIALLY**

831 AWS → 11.6 km spacing → **~5.2 stations per cell**. Enough to detect within-cell
variation, not enough to characterise its shape. Useful as a **second, independent region**
for confirming a Karnataka result — which is exactly the replication test the terrain phase
showed to be indispensable.

Caveat: the *published* mandal product is an **integrated AWS + DES + IMD** field
(independence C). Only raw per-station series would qualify.

### GPM IMERG — **NO, not directly. YES as a candidate input, and as a hypothesis to test.**

0.1° (~11 km) is genuinely finer than a 36.6 km station network, and it is a real
observation of precipitation. But it is a **retrieval, not a measurement**: passive
microwave over land infers rainfall from ice scattering, degrades over warm land surfaces
and complex terrain, and is documented to underestimate the shallow orographic rainfall of
the Western Ghats — the regime we most need.

Using it as a target while validating against Indian gauges is partly circular (Final is
GPCC-adjusted; §4 of the independence audit).

**The right role:** a fine-scale *input*, whose skill is first measured against the
Karnataka gauges. That test is itself valuable — "does IMERG resolve real within-cell
rainfall structure over India?" is a publishable question and is answerable with the data
identified here.

### CHIRPS v3.0 — **NO**

0.05° is the resolution trap in its purest form. The fine scale comes from a station-derived
climatology plus infrared cold-cloud duration, not from 5 km observations of a given year.
Station-anchored (independence C). Published comparisons find it agrees with IMD regionally
while performing poorly against *station* annual totals — poor at exactly our scale.

### GSMaP — **NO as target; standard version is a clean input**

Same retrieval limitations as IMERG. The standard (MVK) product is genuinely
gauge-independent (**A**) which makes it a useful *input* and a useful cross-check on IMERG,
but it is not truth.

### Weather radar — **YES scientifically, NO practically**

Radar QPE at ~1 km would be the strongest fine-scale precipitation field available anywhere,
and would resolve structure no gauge network can. Three blockers:

1. **No public archive.** Published research states DWR data must be requested directly from
   IMD, New Delhi. Only ISRO's single SHAR radar is freely downloadable (MOSDAC).
2. **Reflectivity is not rainfall.** `Z = aR^b` coefficients vary by regime; raw reflectivity
   must never be presented as rainfall, and gauge-adjusted QPE loses independence (C).
3. **Coverage gaps** over central India, the northeast interior and much of the Himalaya.

Revisit only if IMD opens an archive.

### ERA5, ERA5-Land, IMDAA — **NO**

All model-generated precipitation. Independent of gauges, and not observations. ERA5-Land's
9 km grid adds no precipitation information over ERA5 at all. These are **inputs**.

### Any interpolation of gauges onto panchayat polygons — **NO. Prohibited.**

Named explicitly in the brief, and the audit gives it a sharper edge: **IMD4 is already
exactly such an interpolation, and its artifacts are what three phases of covariate work were
unknowingly chasing.** Building a second interpolation on top and calling it panchayat
rainfall would compound the artifact and produce a validation that measures only how well a
model imitates an IDW kernel.

Panchayat *aggregation* of a validated model output is a legitimate final step. Panchayat
*truth* by interpolation is not.

---

## 2. Summary

| Source | Fine-scale target? | Why |
|---|---|---|
| IMD 0.25° grid | **NO** | ≤4-station IDW, 59% of cells gauge-free; sub-cell detail is interpolation geometry |
| IMD NDC station archive | **YES in principle** | Real points — but not obtainable, and independence D |
| IMD AWS/ARG | **NO** | 0.52 stations per cell — sparser than the grid |
| **KSNDMC Karnataka** | **YES** | **18 gauges per cell, verified; 305 cells; plains → Ghats** |
| Telangana TGDPS | **PARTIALLY** | ~5.2 per cell; published product is merged |
| IMERG | **NO** (input yes) | Retrieval, not measurement; partly gauge-calibrated |
| CHIRPS | **NO** | Fine grid, coarse information; station-anchored |
| GSMaP | **NO** (input yes) | Retrieval; standard version independent |
| Radar | **YES scientifically** | No public archive; reflectivity ≠ rainfall |
| ERA5 / ERA5-Land / IMDAA | **NO** | Modelled precipitation |
| Gauge interpolation → panchayat | **NO** | Validating a model against an interpolation |

**One source qualifies. It covers one state and starts in 2014.**

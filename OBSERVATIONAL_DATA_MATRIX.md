# Observational data matrix — scorecard

**Date:** 2026-09-08 · Companion to
[OBSERVATIONAL_DATA_AUDIT.md](OBSERVATIONAL_DATA_AUDIT.md)

Scores are 0–5. The overall column is a plain sum out of 35 and is **descriptive, not
decisive** — §3 below records where scientific judgment overrides the arithmetic, as the
brief requires.

---

## 1. Full matrix

| | **KSNDMC Karnataka TRG** | **ECMWF Open Data (IFS/AIFS)** | **ERA5** | **IMDAA** | **GPM IMERG V07** | **CHIRPS v3.0** | **GSMaP** | **IMD DWR radar** | **IMD AWS/ARG** | **IMD NDC gauge archive** | **Telangana TGDPS** | **WINDS** | **ERA5-Land** |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Provider** | KSNDMC (Karnataka) | ECMWF | ECMWF / Copernicus | NCMRWF + UKMO + IMD | NASA/JAXA | UCSB Climate Hazards Center | JAXA | IMD | IMD | IMD Pune NDC | TGDPS (Telangana) | MoA&FW / PMFBY | ECMWF / Copernicus |
| **Observation or forecast** | Observation (gauge) | **Forecast** | Reanalysis | Regional reanalysis | Satellite retrieval | Satellite + station | Satellite retrieval | Observation (remote) | Observation (gauge) | Observation (gauge) | Observation (gauge) | Observation (gauge) | Land-surface reanalysis |
| **Spatial resolution** | Point, **5.4 km spacing** | 0.25° (~28 km) | 0.25° | **0.12° (~12 km)** | 0.1° (~11 km) | 0.05° (~5.5 km) | 0.1° | ~250 m–1 km | Point, 36.7 km spacing | Point, 22–37 km spacing | Point, 11.6 km spacing | Point, 7.9 km planned | 9 km |
| **Temporal resolution** | 15 min | 3 h to 144 h, 6 h to 240 h | Hourly | Hourly | 30 min | Daily | Hourly | 10–15 min | 15 min / hourly | Daily | Daily | 15 min (planned) | Hourly |
| **Historical coverage** | **2014–** (~12 yr) | Rolling few days | **1940–** | 1979–2018 (ext. 2020) | 2000– (V07 to 1998) | 1981– | 2000– | Not archived publicly | ~2010– (not published) | **1901–** | ~2008– | 2023– (deploying) | 1950– |
| **Forecast availability** | No | **Yes, to 10 d** | No (5 d latency) | No (ends 2020) | Early 4 h / Late 14 h | Prelim ~2 d | Near-real-time | In principle | Current obs only | No | No | No | No |
| **India coverage** | **Karnataka only** (305 of 4,940 cells) | Global | Global | Full monsoon domain | Full | Full | Full | ~39 sites, major gaps | National, sparse | National, non-uniform | Telangana only | National (planned) | Global land |
| **Rainfall variable** | **Yes — measured** | Yes (`tp`, `tprate`) | Yes (modelled) | Yes (modelled) | **Yes** | Yes | Yes | Reflectivity → QPE | Yes (not in public API) | **Yes** | Yes | Yes | Yes (= ERA5's) |
| **Atmospheric variables** | T, RH, wind | **u,v,w,q,r,t,gh,z,d,vo ×14 levels; tcwv, mucape, soil** | Full, 37 levels | **57+ vars, 63 levels** | No | No | No | Doppler wind | T, RH, P, wind | Limited | T, RH, wind | Planned | Land surface |
| **Independence** | **B** | **A** | **A** | **B** | **B** (Final) / **A–B** (Early/Late) | **C** | **A** (std) / **C** (gauge-adj) | **A** (raw) / **C** (adj. QPE) | **B** | **D** (is the target's source) | **B** | **B** | **A** |
| **Potential target?** | **YES — the only verified one** | No | No | No | Only after gauge validation | No | No | Only after gauge validation | Coarse-scale only | Yes, if obtainable | Partially | Yes, if delivered | No |
| **Potential forecast input?** | No (obs) | **YES** | Training only | Training only | **Yes** (Early/Late) | Prelim only | Yes | Yes if accessible | Yes | No | No | No | Training only |
| **Access method** | Application to KSNDMC | **Anonymous HTTPS — verified** | CDS API + registration | rds.ncmrwf.gov.in + registration | GES DISC + free Earthdata login | **Anonymous HTTPS — verified** | JAXA + registration | Direct request to IMD | IMD API (credentialed) | dsp.imdpune.gov.in, paid | Public web pages + AIKosh | None public | CDS API |
| **Licence / restriction** | Free for research; small fee otherwise | **CC-BY-4.0** | Copernicus licence | NCMRWF terms | NASA open | Public domain | JAXA terms | Restricted | IMD API terms | Paid, restricted | Open (GoI) | Unknown | Copernicus |
| **Main limitation** | One state; 2014+; **~54% gauges defunct**; not bulk-downloadable | **No archive** — rolling window only | Same 0.25° as target; modelled precip | Ends 2020; registration; 42 yr | Not ground truth; weak over warm land / shallow orography | Fine grid ≠ fine information; station-anchored | Land retrieval weak | **No public archive** | **Sparser than the grid (36.7 km)**; no rainfall in public API | **Not downloadable**; is the target's own source | Mandal ≠ panchayat; ~5 obs/cell | **Not yet a dataset** | **Adds no precipitation information over ERA5** |

---

## 2. Scores (0–5)

| Dataset | Spatial info | Temporal info | Forecast use | Independence | Historical | India coverage | Reproducibility | **Total /35** |
|---|---|---|---|---|---|---|---|---|
| **ECMWF Open Data** | 3 | 5 | **5** | 5 | 0 | 5 | **5** | **28** |
| **GPM IMERG V07** | 4 | 5 | 4 | 3 | 4 | 5 | 4 | **29** |
| **ERA5** | 3 | 5 | 2 | 5 | 5 | 5 | 5 | **30** |
| **IMDAA** | 4 | 5 | 1 | 3 | 3 | 4 | 3 | **23** |
| **KSNDMC Karnataka TRG** | **5** | 5 | 0 | 3 | 2 | **1** | 2 | **18** |
| **CHIRPS v3.0** | 3 | 3 | 1 | 2 | 5 | 5 | 5 | **24** |
| **GSMaP (standard)** | 4 | 5 | 3 | 5 | 4 | 5 | 3 | **29** |
| **ERA5-Land** | 2 | 5 | 1 | 5 | 5 | 5 | 5 | **28** |
| **IMD DWR radar** | **5** | 5 | 2 | 4 | 1 | 2 | 0 | **19** |
| **IMD AWS/ARG** | 1 | 5 | 3 | 3 | 1 | 3 | 1 | **17** |
| **Telangana TGDPS** | 3 | 4 | 0 | 3 | 2 | 1 | 2 | **15** |
| **IMD NDC gauge archive** | 3 | 4 | 0 | **0** | **5** | 4 | 1 | **17** |
| **WINDS** | 4 | 5 | 0 | 3 | 0 | 4 | 0 | **16** |

Scoring notes:
- *Spatial info* is **usable information**, not advertised grid spacing. CHIRPS scores 3 at
  0.05° and ERA5-Land scores 2 at 9 km for exactly that reason.
- *Independence* is the A/B/C/D rating mapped A=5, B=3, C=2, D=0.
- *Reproducibility* asks whether another person could obtain the identical bytes from a
  script. Anonymous HTTPS scores 5; "apply and wait" scores 2; "not archived" scores 0.

---

## 3. Where judgment overrides the score

The brief requires that a number not decide this. Three places it must not:

**ERA5-Land scores 28 and is nearly useless here.** It scores well on independence, record
length, coverage and reproducibility — every axis except the one that matters. Its
precipitation is ERA5's, interpolated; the 9 km grid adds no rainfall information. A
resolution-driven reading of this table would pick it. That would be the exact mistake the
brief warns against.

**KSNDMC scores 18 — near the bottom — and is the most important dataset in the audit.**
It is punished on coverage (one state), history (12 years) and reproducibility (apply, don't
download). But it is the **only verified source that can measure rainfall inside a 0.25°
cell**, and §0 of the audit shows that an observed fine-scale target is the single missing
ingredient. A source that is uniquely capable of the one thing needed outranks a source
that is convenient on six axes and incapable on that one.

**ECMWF Open Data scores 28 with a zero on historical coverage, and that zero is real.**
It cannot train anything. Its value is entirely as the *deployment-time* half of an
architecture whose training half is ERA5 — the same variables, the same 0.25° grid, from the
same modelling system. Neither is useful alone; together they are a coherent forecast chain.
The table cannot express that pairing, which is why it is written out in
[FORECAST_INPUT_OPTIONS.md](FORECAST_INPUT_OPTIONS.md).

**A note on IMD's own archive.** It scores 17 and rates independence **0** — not because
the data is poor (it is the best rainfall data in India) but because it *is* the source of
our target. It cannot validate what it generated.

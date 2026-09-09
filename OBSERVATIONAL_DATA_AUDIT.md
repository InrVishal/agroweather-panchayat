# Observational data audit — India

**Date:** 2026-09-08 · **Phase:** information audit, no modelling
**Companion documents:** [OBSERVATIONAL_DATA_MATRIX.md](OBSERVATIONAL_DATA_MATRIX.md) ·
[OBSERVATIONAL_INDEPENDENCE_AUDIT.md](OBSERVATIONAL_INDEPENDENCE_AUDIT.md) ·
[FINE_SCALE_VALIDATION_OPTIONS.md](FINE_SCALE_VALIDATION_OPTIONS.md) ·
[FORECAST_INPUT_OPTIONS.md](FORECAST_INPUT_OPTIONS.md) ·
[OBSERVATIONAL_NEXT_STEPS.md](OBSERVATIONAL_NEXT_STEPS.md)

No model was trained. No production or frontend file was touched. No credentials were
requested or used. Frozen baseline **86.8099 / 123.9227 / 199.6597** unchanged.

---

# 0. The finding that reframes the previous three phases

The audit set out to find a *new* source. It first found something about the source
already in use, and this changes how every previous negative result should be read.

**Our target is not an observation. It is an inverse-distance interpolation from at most
four rain gauges up to 167 km away.**

From the primary reference for the dataset we downloaded — Pai et al. (2014), *MAUSAM*
65(1), 1–18, the paper IMD itself links from the download portal — quoted verbatim:

> "To speed up the computation, we used only rainfall data from few nearest neighbour
> stations (**minimum of 1 point and maximum of 4 points**) within a **radial distance of
> 1.5 degree** around the grid point to calculate weighted average. The scheme was locally
> modified by including the directional effects and barriers as proposed by Shepard (1968)."

> "Out of these 6955 stations, 547 are IMD observatory stations, 494 are hydro-meteorology
> observatories and 74 are Agromet observatories. **The remaining are rainfall reporting
> stations maintained by the State Governments.** … **the spatial density of the station
> points is not uniform throughout the country.** The density of the stations is relatively
> high in the south Peninsula and relatively low over northern most areas of the country,
> northwest India, northeast India, and eastern parts of central India."

> "On an average, data from ab[o]ut **2600 stations per year** were [used]"

### What that arithmetic implies

| Quantity | Value |
|---|---|
| Analysed land area (our own land mask) | 3,486,562 km² |
| 0.25° cell | 706 km² → **26.6 km** across |
| Stations in the archive (6,955) | 22.4 km mean spacing |
| **Stations actually used in a typical year (~2,600)** | **36.6 km mean spacing** |
| Stations per 0.25° cell, typical year | **0.53** |
| P(a given cell contains no station at all in a given year), Poisson | **≈ 59%** |
| Interpolation radius | 1.5° = **167 km** |
| Effective information spacing ÷ published grid spacing | **1.38×** |

**The 0.25° grid is published finer than its own information content.** In a typical year
roughly six cells in ten contain no gauge whatsoever, and their value is a weighted average
of up to four stations that may be over a hundred kilometres away.

### Three previous results now have a simpler explanation

1. **Why IDW beat every physically-motivated terrain model** (+3.89 / +14.32 / +3.42 mm,
   never once beaten). Not a coincidence and not a modelling failure. **The target was
   manufactured by IDW.** Our IDW baseline reproduces the target's own generating process;
   no physics can compete with the algorithm that made the data.

2. **Why the within-cell residual is ~78% persistent yet no covariate predicts it.**
   A large part of that persistent pattern is the fixed geometry of *where the stations
   are* — which cells sit near a gauge and which are extrapolated from 100 km away. Station
   geometry is persistent across years, so the residual is persistent. It is not physics,
   so terrain cannot predict it. Elevation, terrain geometry and terrain × real monsoon flow
   all failed because **a substantial share of what they were asked to predict is sampling
   geometry, not rainfall**.

3. **Why per-cell history "recovered" 59.4% of it.** A per-cell offset is exactly the right
   estimator for a fixed interpolation artifact. It worked because it was memorising the
   station network, not learning meteorology.

**Consequence for this audit:** the IMD 0.25° grid cannot serve as a fine-scale validation
target, and no amount of covariate engineering against it can succeed. This is stated
formally in [FINE_SCALE_VALIDATION_OPTIONS.md](FINE_SCALE_VALIDATION_OPTIONS.md).

This does not invalidate the earlier work. The coarsening experiments used a perfect-model
design in which the coarse value is the mean of its own fine cells, so those results are
internally valid. What changes is the interpretation of the *fine* scale: at 0.25° the
IMD product is substantially interpolated rather than observed, so "fine-scale structure
exists" must be narrowed to "fine-scale *structure in the IMD analysis* exists, part of
which is interpolation geometry."

---

# 1. Rain gauges and surface observations

## 1.1 IMD historical rain-gauge archive (National Data Centre, Pune)

| Field | Finding |
|---|---|
| Coverage | National, non-uniform (dense south peninsula, sparse NW/NE/N) |
| Stations | 6,955 in the IMD4 archive; **~2,600 reporting in a typical year** |
| Temporal coverage | 1901–present for the network as a whole; individual records vary |
| Temporal resolution | Daily (also hourly for a subset) |
| Historical available | Yes — **but by paid request**, not download |
| Downloadable | No. Request → quote → payment → delivery |
| Programmatic access | **No.** `dsp.imdpune.gov.in` (verified HTTP 200) is a request-and-payment workflow, operational since 2019, v5.0 since 2024-10-01 |
| Actual gauge measurements | **Yes** — this is the real thing, not a derived product |
| Station metadata / coordinates | Held by IMD; not published openly |
| Missing data documented | Partly — Pai et al. document the daily varying network but not per-station gaps |
| QC flags | QC applied (typing/coding, duplicates, extreme-value tests); **flags not published** |
| Licence | Paid, restricted redistribution |
| Independent of the 0.25° grid | **No — it is the grid's source.** Independence **D** for validation |

**This is the single most valuable dataset in the audit and the one we cannot get.** Station
point values would let us bypass the interpolation entirely. They are not open.

## 1.2 IMD AWS / ARG / AGRO-AWS network

| Field | Finding |
|---|---|
| Network size | **1,008 AWS + 200 AGRO-AWS + 1,382 ARG = 2,590** |
| Mean spacing over our analysed area | **36.7 km** |
| Stations per 0.25° cell | **0.52** |
| Temporal resolution | 15-minute / hourly telemetry; hourly and daily-cumulative rainfall fields |
| Historical archive | Raw data decoded and archived at IMD Pune since ~2006–2010; **not openly published** |
| Programmatic access | Only current observations via the IMD API — and see below |
| Rainfall field documented in the API | **No.** The `AWS/ARG Data` endpoint in `api.imd.gov.in` documents no rainfall field (recorded in [IMD_API_MATRIX.md](IMD_API_MATRIX.md)) |
| Independent of the 0.25° grid | Partially — AWS/ARG are a *separate* network from the manual gauges used for IMD4. Rating **B** |

**Critical, and it settles the question the previous phase left open.** The brief warned
against assuming ARG gives historical rainfall because of its name. It does not, and there
is a second problem that matters more:

> **The national IMD automatic network is sparser (36.7 km) than the grid it would have to
> refine (26.6 km).** Even with full historical access and perfect coverage, 2,590 stations
> cannot resolve structure *inside* 0.25° cells. It is not a fine-scale target. It is, at
> best, a second coarse-scale target.

This means obtaining IMD API credentials would not have unblocked panchayat prediction —
consistent with what [IMD_API_NEXT_STEPS.md](IMD_API_NEXT_STEPS.md) already concluded, now
for a second and independent reason.

## 1.3 State government networks — **the one place the density exists**

### Karnataka (KSNDMC) — verified in this audit

KSNDMC operates telemetric rain gauges **at gram panchayat level**. We did not take this on
trust. We downloaded the public-domain station-location KML from the Open City data portal
(`data.opencity.in`, licence "Other (Public Domain)", 3,470,021 bytes, SHA-256
`0221e12654777f84…`, saved to `data/obs_audit/karnataka_trg_locations.kml`) and measured it
against our own grid:

| Measured | Value |
|---|---|
| Gauge locations with coordinates in the file | **5,929** |
| Longitude / latitude span | 74.108–78.565 E, 11.649–18.389 N |
| Gauges falling inside our analysed land cells | **5,929 / 5,929 (100%)** |
| **Usable IMD 0.25° cells covered** | **305** (6.2% of our 4,940) |
| Gauges per covered cell | **median 18, mean 19.4, max 83** |
| Cells with ≥ 5 gauges | 273 |
| Cells with ≥ 10 gauges | 249 |
| Cells with ≥ 20 gauges | 137 |
| Mean spacing | **5.4 km** |
| Relief of covered cells | median 182 m, **max 1,470 m** |
| Terrain mix | 11.8% plains, 72.1% low hills, 11.5% hills, **4.6% mountains** |

**This is the first dataset in the entire project with enough density to observe rainfall
structure *inside* a 0.25° cell.** With a median of 18 gauges per cell, the within-cell
distribution is measured, not interpolated. And the domain spans the Western Ghats — the
exact steep-terrain regime where the terrain-flow model failed worst (+37.99 mm on
mountains).

Other characteristics:
- **Record starts 2014** at panchayat level. Roughly 12 seasons.
- **Access:** by application to KSNDMC. Free for researchers, students, NGOs; a nominal
  fee (reported ~₹250/year of data) for private use. **Not a bulk download, not an API.**
  Site verified reachable; data request is a human process.
- **Maintenance is a serious problem.** Press reporting in 2025 indicates **over 3,533 of
  6,533 gauges (54%) defunct**. A working subset near ~2,962 gives ~8.0 km spacing, still
  ~11 gauges per cell — degraded but usable. Any experiment must handle station dropout
  explicitly and must not assume the advertised count.
- **Independence: B, not A.** IMD4 draws 5,840 of its 6,955 stations from state government
  networks. Karnataka's *departmental* (taluk-level, revenue/DES) gauges are plausibly among
  them. The 6,495 KSNDMC **telemetric** gauges are a distinct, newer (2014+) network and are
  unlikely to be in IMD's climate-gridding archive, but **we could not verify this from
  documentation** and must not claim independence we have not demonstrated. See
  [OBSERVATIONAL_INDEPENDENCE_AUDIT.md](OBSERVATIONAL_INDEPENDENCE_AUDIT.md) §3 for the
  mitigation.

### Telangana (TGDPS) — verified reachable

- ~831 AWS installed 2008-09 and 2011-12; ~584 stations reporting in recent archives.
- **Mandal-wise rainfall is published openly and needs no login** — verified live at
  `tgdps.telangana.gov.in/mandaldata.jsp` (HTTP 200, district-selectable, dated
  07/09/2026 at time of check).
- Mean spacing **11.6 km** → **~5.2 stations per 0.25° cell**. Enough to say something
  about within-cell variation; far less than Karnataka.
- Daily station data for 2018–2025 has been published on the national AI dataset hub
  (AIKosh). The dataset detail pages returned an empty client-side shell to our fetch, so
  **file-level availability is stated but not verified**; it needs a browser session to
  confirm.
- Mandal ≈ sub-district, typically several panchayats. **Mandal is not panchayat.**

### Other states

Andhra Pradesh (APSAC / APWRIMS), Gujarat (state water resources), Maharashtra (Mahavedh,
~2,000+ AWS at revenue-circle level) and others run comparable networks. They are
heterogeneous in access, format, QC and licensing, and none was verified in this audit.
They are a plausible extension **after** a single-state result exists, not before.

## 1.4 WINDS (Weather Information Network and Data Systems) — the right programme, not yet a dataset

Launched July 2023 by the Ministry of Agriculture & Farmers' Welfare, under PMFBY.

| Field | Finding |
|---|---|
| Design | AWS at block/taheel level + **ARG at gram panchayat level** |
| Planned scale | **~55,570 ARGs**, 308 AWS in selected blocks (per the WINDS manual and programme reporting) |
| Implied spacing at full deployment | **7.9 km → ~11 gauges per 0.25° cell** |
| Portal | `pmfby.gov.in/winds` — **verified HTTP 200** |
| Public data access | **None found.** The portal is a programme/onboarding site for States and UTs; no open data download, no documented public API |
| Status | Deployment is state-by-state and incomplete; actual operational counts not published |

**Assessment.** If WINDS is delivered as designed *and* the data is opened, it is the
dataset that solves this problem nationally. Today it is a procurement and integration
programme, not an accessible archive. It is the single most important thing to monitor, and
it is **not** something to build on now. Its planned density (7.9 km) is almost exactly
Karnataka's current working density (8.0 km) — which is a useful way to see it: **Karnataka
today is a working preview of what WINDS would be nationally.** That is a strong argument
for doing the experiment in Karnataka now.

## 1.5 India-WRIS

Aggregates rainfall from CWC, state water resources departments and IMD gridded/NRSC
products. Both `indiawris.gov.in` endpoints we tried **timed out** from this machine, so
nothing was verified. On documentation it re-serves IMD gridded data and state station data
— i.e. mostly a **redistribution** layer. Independence **C/D** for anything IMD-derived.
Its CWC and state-WRD *station* holdings could be independent, but were not verified.

---

# 2. Weather radar

| Field | Finding |
|---|---|
| Network | **~39 DWRs** operational (X-, C-, S-band); expanding under IMD modernisation |
| Coverage | Radial ~250 km (S-band) around each site; **major gaps** over central India, the northeast interior and much of the Himalaya |
| Spatial resolution | ~250 m–1 km radially — genuinely finer than anything else here |
| Temporal resolution | ~10–15 min volume scans |
| Reflectivity available | Yes, as **images** on `mausam.imd.gov.in` (site did not complete a TLS handshake from this machine; access reported via regional centre pages) |
| **Quantitative QPE / accumulation products** | Generated operationally (surface rainfall intensity, PAC accumulation) but **not published as open gridded data** |
| Historical archive | **Not publicly archived.** Published work states DWR data must be obtained by direct request to IMD, New Delhi |
| API | None found |
| Exception | **ISRO's SHAR S-band polarimetric DWR** (Sriharikota) is freely downloadable from MOSDAC — **one radar, one location** |
| Tooling | `pyiwr` (Python Indian Weather Radar Toolkit) exists for processing IMD DWR volumes — which confirms researchers do get data, by request |

### Reflectivity is not rainfall

Reflectivity `Z` is converted to rain rate `R` through an empirical `Z = aR^b` relation
whose coefficients vary by precipitation regime. Uncalibrated radar QPE carries large,
spatially structured bias, and operational QPE is normally gauge-adjusted — which
reintroduces gauge dependence. **Radar reflectivity must never be treated as ground-truth
rainfall**, and gauge-adjusted radar QPE is not independent of gauges.

### Verdict

Radar is the **best physical instrument** for the problem and the **least accessible**.
It would give genuinely new fine-scale precipitation *structure* that the 0.25° grid cannot
contain. But with no open archive, no API, coverage gaps over much of the country, and a
short useful record, it cannot be acted on now. **Blocked by access, not by science.**

---

# 3. Satellite precipitation

| Product | Res. | Record | India coverage | Gauge dependence |
|---|---|---|---|---|
| **GPM IMERG V07 Final** | 0.1°, 30 min | 2000– (TRMM-era back to 1998 in V07) | full | **Yes** — adjusted to a monthly satellite-gauge combination using GPCC |
| **GPM IMERG V07 Early / Late** | 0.1°, 30 min | 2000– | full | **Weak** — a *monthly climatological* calibration derived from Final; no concurrent gauge |
| **GSMaP standard (MVK)** | 0.1°, 1 h | 2000– | full | **No** — microwave/IR only |
| **GSMaP_Gauge / _CPC / _ISRO** | 0.1°, 1 h | 2000– | full | **Yes** — NOAA/CPC gauge analysis (GSMaP_ISRO via MOSDAC) |
| **CHIRPS v3.0** | **0.05°**, daily | 1981– | full | **Yes** — infrared + in-situ stations, now with Legates–Willmott undercatch correction |
| **INSAT-3D/3DR IMSRA** | ~4 km, 30 min | 2013– | full disc | Satellite-only retrieval |

Access verified live in this audit: **CHIRPS v3.0 directory listing HTTP 200** at
`data.chc.ucsb.edu/products/CHIRPS/v3.0/` (daily/final and daily/prelim present);
**NASA GES DISC** and **JAXA GSMaP** reachable (both require free registration);
**MOSDAC** reachable (free registration).

### The resolution trap, stated plainly

The brief warns against choosing a dataset because its advertised resolution is finer.
That warning applies with full force here:

- **CHIRPS at 0.05° is not 5 km of rainfall information.** Its fine scale comes from a
  high-resolution *climatology* plus infrared cold-cloud duration; the interannual signal
  is far coarser, and it is anchored to stations. Published comparisons over southern
  peninsular India find CHIRPS agrees with IMD regionally (r ≈ 0.888) but performs poorly
  against *station* annual totals — which is precisely the scale we care about.
- **IMERG at 0.1° is a genuine ~11 km satellite retrieval**, and this is a real gain in
  spatial information over a 36.6 km station network.
- **Passive microwave over land is a weak rainfall instrument.** Retrievals rely on ice
  scattering, degrade over warm land surfaces and complex terrain, and are known to
  underestimate the shallow orographic rainfall of the Western Ghats — exactly the regime
  we most need.

### Circularity risk if a satellite product were used as target

Using **IMERG Final** or **CHIRPS** as a fine-scale training target while validating against
IMD gauges would be partly circular: both are calibrated to gauge analyses that draw on the
same national observations. The model would be scored on its ability to reproduce a
gauge-adjusted field using gauge-derived information. **IMERG Early/Late** is much cleaner
in this respect (climatological calibration only) and is also the version available at
forecast time.

### Verdict

Satellite is the **only fine-scale, nationally complete, openly accessible rainfall
information that exists**. It is genuinely new relative to IMD grid + DEM + climatological
wind. It is **not ground truth**, and it must be validated against dense gauges before any
use as a target — which is exactly what the Karnataka network makes possible.

---

# 4. Numerical weather prediction, analysis and reanalysis

Separated as the brief requires.

## A. Reanalysis

### ERA5 (ECMWF, via Copernicus CDS — verified reachable)
0.25°, hourly, **1940–present**, ~5-day latency. Full atmospheric state on 37 pressure
levels: wind, vertical velocity, humidity, temperature, geopotential, divergence,
vorticity, plus total column water vapour, CAPE, soil moisture and modelled precipitation.
Free with registration; a documented Python API. **Overlaps our 1901–2024 target for
1940–2024 (85 years).** ERA5 precipitation is *model-generated*, not observed — it smooths
extremes and handles convection poorly, so it is an **input, never a target**.

### ERA5-Land (9 km)
The resolution trap again, and worth stating explicitly: **ERA5-Land does not add
precipitation information.** It runs a land-surface model driven by ERA5 forcing with an
elevation correction applied to the *thermodynamic near-surface state*; precipitation is
essentially ERA5's, interpolated. Its 9 km grid is genuinely valuable for soil moisture and
land-surface variables — and worthless as a finer rainfall field.

### IMDAA (NCMRWF / UK Met Office / IMD) — the strongest reanalysis candidate
**12 km (0.12°) regional reanalysis, hourly, 1979–2018 (extended to 2020)**, domain
30°E–120°E, 15°S–45°N. Met Office Unified Model with 4D-Var. **57+ variables on 63 vertical
levels.** Portal `rds.ncmrwf.gov.in` verified HTTP 200 — a single-page application titled
IMDAA; **registration required**, no anonymous bulk download confirmed.

Why it matters: at 12 km it is **finer than the IMD 0.25° grid**, so it resolves orographic
circulation — mountain-scale ascent, moisture convergence, lee subsidence — that our
2.5° climatological wind could not represent. That is a *different kind* of information from
another DEM derivative, which is precisely what the previous phase concluded was needed.
Caveat: IMDAA assimilates Indian surface observations, so it is **B**, not A; and 42 years
is a third of our record.

## B. Historical analysis / current observation

IMD and NCMRWF run operational analyses and NWP (NCUM, GFS-based systems). Products are
published as **images and bulletins**; we found no open gridded archive and no public API.
Treat as inaccessible.

## C. Forecast — **verified working, no credentials**

**ECMWF Open Data.** This was checked at the byte level, not read about:

- `https://data.ecmwf.int/forecasts/20260906/00z/ifs/0p25/oper/…` returned **HTTP 206** on a
  ranged request for a real GRIB2 file: `145,322,347 bytes`, magic `GRIB`.
- The accompanying `.index` was parsed: **184 GRIB messages**, listing
  **`tp` (total precipitation)**, `tprate`, **`u`, `v`, `w` (vertical velocity)**,
  **`q` (specific humidity)**, `r`, `t`, `gh`, `z`, `d`, `vo` on **14 pressure levels**
  (of 18 present: 1000, 925, **850**, 700, 600, 500, 400, 300, 250, 200, 150, 100, 50, 10 …),
  plus **`tcwv`**, **`mucape`**, `msl`, `sp`, `2t`, `2d`, `10u`, `10v`, `100u`, `100v`,
  `ptype`, `ssr`, `ssrd`, `str`, `strd`, `ro`, `sf`, `lsm`, and soil `sot` / `vsw` on 4 layers.
- **No login, no API key, no registration.** CC-BY-4.0.

Horizon: to 10 days at 0.25° (3-hourly to 144 h, 6-hourly to 240 h); AIFS single also
published. **Latency ~7–9 h after cycle time. Archive is a rolling window of a few days
only** — this is a real-time feed, not a historical archive.

This matters more than its resolution suggests. Our terrain experiment used a **1981–2010
climatological** wind at **2.5°**. ECMWF gives the **actual, time-varying** wind, moisture,
vertical velocity and instability at **0.25°**, at forecast time. The hypothesis "terrain
response depends on the year's flow and moisture, not on a fixed coefficient" is
**testable for the first time** — but with ERA5, not ECMWF Open Data, because that test
needs history.

---

# 5. Temporal causality

Classified per the brief. Only 1–5 can support a forecast; 6 cannot be an input.

| Source / variable | Class | Available at forecast time? |
|---|---|---|
| DEM, terrain derivatives, land fetch | **1 STATIC** | Yes |
| Climatological JJAS 850 hPa flow (used already) | **1 STATIC** | Yes |
| Panchayat / LGD boundaries | **1 STATIC** | Yes |
| IMD 0.25° gridded rainfall, prior years | **2 HISTORICAL** | Yes, for past years only |
| KSNDMC / TGDPS gauge records, prior years | **2 HISTORICAL** | Yes, for past years only |
| Per-cell rainfall climatology | **2 HISTORICAL** | Yes — but unavailable for an *unseen* panchayat, which is the whole problem |
| IMD AWS/ARG current obs | **3 CURRENT** | Yes (API, credentialed) |
| IMERG Early / Late | **3 CURRENT** (4 h / 14 h latency) | Yes |
| GSMaP near-real-time | **3 CURRENT** | Yes |
| Radar reflectivity / QPE | **3 CURRENT** | In principle; not accessible |
| ERA5 / ERA5-Land | **4 ANALYSIS** | **No** — ~5-day latency; training only |
| IMDAA | **4 ANALYSIS** | **No** — ends 2020; training only |
| **ECMWF Open Data IFS/AIFS** | **5 FORECAST** | **Yes — verified** |
| IMERG Final | **6 POST-EVENT** | **No.** ~3.5 months latency. Training/validation only |
| CHIRPS final | **6 POST-EVENT** | No (prelim is class 3) |
| **IMD 0.25° grid for the year being predicted** | **6 TARGET-DERIVED** | **No — this is the target** |

**A structural problem this exposes.** Our current experiment maps JJAS rainfall → annual
rainfall *of the same year*. JJAS is class 6 relative to the annual total it is used to
predict: it is part of the answer. **The existing setup is not a prospective forecast
architecture at all** — it is a within-year decomposition. Any genuine forecast needs class
1–5 inputs only, and that is what makes ECMWF Open Data (class 5) and ERA5 (class 4, for
training the same variables) important.

---

# 6. Panchayat-scale reality check

Computed against our own land mask, not asserted.

| | Value |
|---|---|
| Analysed land area | 3,486,562 km² |
| Usable 0.25° cells | 4,940 |
| Gram panchayats | ~255,000 |
| Mean panchayat area | **13.7 km² → ~3.7 km across** |
| **Panchayats per 0.25° cell** | **51.6** |

| Network | n | Spacing | Obs per 0.25° cell | Resolves within-cell? |
|---|---|---|---|---|
| IMD AWS + AGRO + ARG | 2,590 | **36.7 km** | 0.52 | **No — coarser than the grid** |
| IMD daily gauges actually used (~2,600/yr) | 2,600 | 36.6 km | 0.53 | **No** |
| IMD4 full archive | 6,955 | 22.4 km | 1.41 | Marginal |
| **WINDS ARG (planned 55,570)** | 55,570 | **7.9 km** | **11.3** | **Yes, if delivered** |
| **Karnataka TRG (5,929 measured)** | 5,929 | **5.4 km** | **19.4 (median 18)** | **Yes — verified** |
| Karnataka working subset (~46%) | 2,962 | 8.0 km | 10.9 | Yes, degraded |
| Telangana AWS | 831 | 11.6 km | 5.2 | Partially |
| Satellite IMERG pixel | — | 11 km | ~5.9 pixels/cell | Yes, but not gauge truth |
| ECMWF / ERA5 grid | — | 27.8 km | 1 | No — same scale as target |
| IMDAA grid | — | **12 km** | ~5 | Yes, for atmosphere (not rainfall truth) |

### Coverage gaps

- Even the full 6,955-station archive is **non-uniform by IMD's own statement**: dense in
  the south peninsula, sparse over northwest, northeast, the north, and eastern central
  India — which are also where orography and rainfall gradients are strongest.
- Radar leaves large interior and Himalayan gaps.
- No source gives one observation per panchayat, and none plausibly will: 255,000
  observations is two orders of magnitude beyond any operating network, and 4.6× the full
  WINDS design.

### Why a sparse network is still enough — and this is the important part

**We do not need one gauge per panchayat, and framing it that way is the error.** A gauge
network is needed for two different jobs, and they have different density requirements:

1. **As a per-location readout** — one observation per panchayat, forever. Impossible, and
   also unnecessary: if it existed we would not need a model.
2. **As a training and validation sample for a spatial model** — enough locations, spanning
   enough terrain and climate regimes, to *fit and honestly test* a function from
   (coarse rainfall + atmospheric state + terrain) → local rainfall. That function is then
   evaluated at panchayats that were never observed.

Job 2 is what a dense regional network buys. Karnataka's 5,929 gauges over 305 cells give
~18 within-cell samples per cell across plains, hills and the Western Ghats. That is enough
to estimate a within-cell correction function and — critically — to **hold out entire
regions and test whether it transfers**, which is the exact test everything has failed so
far. What makes this different from every previous attempt is not the model. It is that
**for the first time the fine-scale target would be measured rather than interpolated.**

The honest limit: a function fitted in Karnataka is demonstrated **in Karnataka**. Extending
it to the Himalaya or the northeast requires dense gauges there, and those do not exist.

---

# 7. Strongest candidates for genuinely new information

Ranked by what they add over **IMD 0.25° grid + DEM + climatological wind**.

**1. KSNDMC Karnataka telemetric rain gauges — new *target* information.**
The only verified dataset that measures rainfall *inside* 0.25° cells. Directly attacks the
central defect identified in §0: it replaces an interpolated target with an observed one.
Regional, 2014+, access by application, 54% attrition. Independence B.

**2. ERA5 (historical) + ECMWF Open Data (forecast) — new *time-varying physics*.**
Vertical velocity, specific humidity, moisture flux, CAPE, wind on pressure levels — at
forecast time and through 85 years of history. Everything previously tested was
time-invariant geography multiplied by a 40-year-mean wind. This is a different class of
predictor and it is fully open. Independence A.

**3. IMDAA 12 km regional reanalysis — new *fine-scale atmospheric structure*.**
Finer than the target grid; resolves orographic circulation. 1979–2020, registration
required, independence B.

**4. GPM IMERG (Early/Late for forecast-time; Final for training) — new *fine-scale
spatial rainfall structure*, nationally complete.**
11 km, open, 25-year record. Not ground truth, and must be validated against dense gauges
first — which candidate 1 enables.

**Explicitly not prioritised:** another static geographic feature. Soil, land cover, NDVI,
distance-to-coast and similar are all class 1, all correlate with location, and would repeat
the identity trap the last three phases were designed to detect. The evidence says the
missing ingredient is **time-varying atmospheric state** and **an observed fine-scale
target**, not more geography.

**Deliberately excluded: radar.** Scientifically the strongest instrument for this problem;
practically unobtainable. Revisit only if IMD opens an archive.

---

# 8. What this audit did not do

- No model was trained; no covariate was fitted; no metric was computed against the target.
- No large dataset was downloaded. Total acquisition: one 3.5 MB public-domain KML plus
  metadata/index files of a few kilobytes each.
- No IMD credentials were requested or used.
- No panchayat observation was fabricated or interpolated.
- No frontend, production ML file, or frozen artifact was touched.
- Nothing was committed.

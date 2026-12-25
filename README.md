# AgroWeather Panchayat — SIH26074

**Downscaling of Weather Forecast from Block Level to Panchayat Level, for Agro-Meteorological Advisory Services.**

Hackathon product: probabilistic weather intelligence for local agricultural decisions.

> The current 0.25° static downscaling pathway did not pass the information-value gate. The hackathon prototype therefore separates the verified forecast/data infrastructure from the research-stage Panchayat distributional model.

The website **never** fabricates rainfall forecasts and presents them as real.

![AgroWeather workstation in demo mode](docs/screenshot.png)

*Demo scenario shown. The rainfall values are illustrative, as the banner in the app states.*

---

## 1. Problem

Agricultural decisions (irrigation, spraying, sowing, fertiliser, harvest) happen at **Panchayat** scale. Operational NWP is issued at **0.25°** (~700 km²). A cell-mean millimetre is the wrong object for a threshold decision.

## 2. Existing limitation

**NOAA GFS 0.25°** and **ECMWF IFS 0.25°** are verified forecast sources (GRIB semantics PASS).

ECMWF is the better cell-mean forecast (lead-1 MAE **8.045** mm/day, RMSE **16.396**, correlation **0.644** vs GFS 8.379 / 18.883 / 0.505).

Both **fail** the information-value gate for static sub-grid downscaling (ECMWF `R_oos` **−2.94%**). The within-cell error `w = y − ȳ` does not contain the forecast, so a better 0.25° model cannot add static Panchayat skill.

**This prototype does not claim validated Panchayat-level forecasts.**

## 3. Scientific discovery

Within-cell **spread** changes strongly with forecast rainfall intensity (~**2.39 → 21.64 mm**, ~9×). Held-out Gaussian NLL improved by **+0.278 nats/observation** versus constant σ. Point-pattern R² remains **0.0225**.

Distributional forecasting is **promising and not fully validated**. Next scientific step is `σ = f(P)` vs `σ = f(P + dynamic forecast state)` — **before** an MDN. MDN is shown as a **planned research component**; it was not trained for this demo.

## 4. Product concept

**AgroWeather Panchayat**

India → State → District → Block → Panchayat → forecast period → rainfall distribution → uncertainty → risk → agro-met advisory.

Two modes:

| Mode | Behaviour |
|---|---|
| **Real Data** | Verified ECMWF cell samples, gauge topology, provenance. Panchayat forecast / probabilities / advisory = pending. |
| **Demo scenario** | Bannered *DEMONSTRATION SCENARIO — NOT A LIVE FORECAST*. Illustrates the full UI path. |

## 5. Architecture

```
RAW DATA → VALIDATION → NORMALIZATION → FEATURE STORE
  → FORECAST ENGINE → DISTRIBUTIONAL ENGINE → ADVISORY ENGINE → API → WEB APP
```

Deployed today: observations + operational forecast + terrain + QC + alignment + 0.25° baseline + product UI.

Research roadmap (not deployed): higher-resolution NWP → information-value gate → difference-aware GAT → MDN → Panchayat predictive distribution.

Diagrams: [docs/SYSTEM_ARCHITECTURE.svg](docs/SYSTEM_ARCHITECTURE.svg) · [docs/HACKATHON_PRODUCT_FLOW.svg](docs/HACKATHON_PRODUCT_FLOW.svg)

## 6. Datasets

| Dataset | Role | Honesty note |
|---|---|---|
| Karnataka NWDP / KSNDMC gauges | Observations + admin names | Point truth at gauges only |
| ECMWF IFS 0.25° JJAS 2025 | Operational forecast | Cell-level; not Panchayat |
| NOAA GFS 0.25° JJAS 2025 | Verified comparison source | Information-value FAIL |
| ETOPO 2022 | Terrain | Weak transferable signal |
| IMD 0.25° historical rainfall | Benchmark | **Interpolated. Not Panchayat ground truth.** |
| Panchayat polygons | GIS | **Not held. Not fabricated.** |

Contract: [docs/DEMO_DATA_CONTRACT.md](docs/DEMO_DATA_CONTRACT.md)

## 7. Current validation status

| Item | Status |
|---|---|
| Forecast semantics | PASS |
| 0.25° information-value | FAIL |
| Panchayat model | RESEARCH / NOT VALIDATED |
| Distributional pathway | PROMISING / UNDER VALIDATION |
| Panchayat boundaries | PENDING VERIFIED GIS |
| MDN | PLANNED, not deployed |

## 8. Demo instructions

```bash
py backend/product_server.py
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/) in Chrome.

1. Real Data: Karnataka → Hassan → Belur → Arehalli → ECMWF cell metadata.
2. Toggle **Demo scenario** (read the banner).
3. Data & Methodology + Architecture.
4. Optional scientific 3D instrument (historical IMD subdivisions, frozen): [http://127.0.0.1:8765/instrument](http://127.0.0.1:8765/instrument)

3-minute script: [docs/HACKATHON_DEMO_SCRIPT.md](docs/HACKATHON_DEMO_SCRIPT.md)  
Pitch: [docs/HACKATHON_PITCH.md](docs/HACKATHON_PITCH.md)

```bash
py product_api_test.py
node product_smoke.js
```

## 9. Research roadmap

Higher-resolution NWP → pre-registered information-value gate → only then difference-aware GAT / MDN → Panchayat distribution → verified GIS.

## 10. Known limitations

- No validated Panchayat rainfall engine
- No Panchayat polygons
- Real Data topology is Karnataka-only
- Leaflet tiles need network; a local SVG scatter is the fallback
- Historical `index.html` 3D viewer is a **separate** scientific instrument (IMD 1901–2017 subdivisions), not the Panchayat product
- IMD API Gateway live path remains unverified (see previous `imd_endpoints.py` notes); it is **not** used by the hackathon UI

---

### Start (hackathon)

```bash
py backend/product_server.py --port 8765
```

No API keys in the frontend. Do not commit `.env`.

## License

[MIT](LICENSE)

# Demo data contract — SIH26074 / AgroWeather Panchayat

This document states, for every metric the hackathon UI can show, whether it is
**REAL**, **DEMONSTRATION**, or **PENDING**. There are no hidden fake values.

The current 0.25° static downscaling pathway did not pass the information-value
gate. The prototype therefore separates verified forecast/data infrastructure
from the research-stage Panchayat distributional model.

---

## REAL DATA

Shown only in **Real Data** mode, and only when the API finds the record.

| Displayed item | Source | Notes |
|---|---|---|
| State / district / block / Panchayat **names** | `data/sih26074/stations_meta.json` (NWDP/KSNDMC gauge topology) | Names attached to gauges. **Not** official LGD polygons. |
| Gauge coordinates | Same file | Verified point locations |
| District / block counts | Derived from that topology | Karnataka only |
| ECMWF cell rainfall (mm) | `data/sih26074/ecmwf/jjas2025_cum_lead*.npz` | Nearest 0.25° grid point, **no interpolation** |
| Forecast run, valid time, lead, resolution | Cube metadata + GRIB-verified archive | JJAS 2025, 00 UTC oper `tp` |
| ECMWF lead-1 MAE / RMSE / correlation | `analysis/ECMWF_ERROR_DECOMPOSITION_2025.json` | Gauge/cell skill, **not** Panchayat skill |
| Information-value `R_oos` −2.94% | Same analysis, registered split | Gate **FAIL** |
| GFS lead-1 MAE 8.379 mm/day | GFS JJAS 2025 comparison | Verified source; gate FAIL |
| Distributional NLL gain ~0.278 nats | `analysis/heteroscedastic_baseline.json` / `NEXT_RESEARCH_DIRECTION.json` | Spread model; point R² ~0.0225 |
| Terrain product name | ETOPO 2022 (project DEM path) | Not a live map layer in the product UI |
| IMD 0.25° historical rainfall | Project IMD grid copy | **Gauge-derived / interpolated. Not Panchayat ground truth.** |

Real Data mode **does not** display a Panchayat rainfall number, a threshold
probability, or an agro-advisory recommendation.

---

## DEMONSTRATION DATA

Shown only when the header toggle is **Demo scenario**.

Banner (mandatory):

> DEMONSTRATION SCENARIO — NOT A LIVE FORECAST

| Displayed item | Origin | Must be labelled |
|---|---|---|
| Illustrated expected rainfall (18.4 mm) | `GET /api/demo/scenario` | `data_class: demonstration` |
| Illustrated σ and 50% interval | Same payload | Not a validated distribution |
| Illustrated P(>10), P(>25), P(>50) | Same payload | Not a probability engine output |
| Illustrated advisory sentences | Same payload | “NOT AN OPERATIONAL RECOMMENDATION” |
| Location names in the demo path | Real Hassan / Belur / Arehalli topology | Names are real; rainfall numbers are not |

Demo numbers must never appear on Real Data mode cards.

---

## PENDING DATA

Returned as structured `status: "pending_validation"` (or equivalent UI copy).

| Item | API / UI copy |
|---|---|
| Panchayat-level forecast | “Panchayat-level forecast pending validated model deployment.” |
| Predictive uncertainty at Panchayat | “Predictive uncertainty pending validated distributional model.” |
| Threshold probabilities | “Probability calculation pending validated distributional model.” |
| Agro-advisory recommendations | “Advisory unavailable until validated forecast is available.” |
| Panchayat polygons | “Panchayat boundary data pending integration.” |
| Fine-resolution forecast map layer | “Fine-resolution forecast layer will appear after validated downscaling deployment.” |
| MDN | Planned research component — not deployed |
| Difference-aware GAT for this product | Research roadmap — not deployed |
| States other than Karnataka | Topology not loaded |

---

## Modes

| Mode | What the judge should believe |
|---|---|
| Real Data | This system is connected to verified gauges and a verified ECMWF archive. It does **not** claim a validated Panchayat downscaler. |
| Demo scenario | This is a walkthrough of the intended product. Numbers are illustrations. |

---

## Explicit non-claims

- GFS 0.25° and ECMWF IFS 0.25° are **verified forecast sources**.
- Both **failed** the 0.25° information-value gate for static downscaling.
- No Panchayat polygon dataset is held.
- No MDN was trained for this hackathon prototype.

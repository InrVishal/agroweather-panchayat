# 3-minute demo script — AgroWeather Panchayat

**Start command:** `py backend/product_server.py`  
**Open:** [http://127.0.0.1:8765/](http://127.0.0.1:8765/)  
**Browser:** Chrome, desktop.

Stay in **Real Data** until 1:35, then switch to **Demo scenario**. Never present demo millimetres as live forecasts.

---

### 0:00 — Open dashboard

“This is AgroWeather Panchayat — probabilistic weather intelligence for local agricultural decisions. SIH 26074: downscale weather from block to Panchayat for agro-met advisories.”

Point to the map of **verified Karnataka gauges**, not invented polygons.

---

### 0:20 — Problem

“Farmers do not farm a 25-kilometre grid cell. They farm a Panchayat. Irrigation and spraying fail if we only quote a coarse average. We also refuse to invent a precise local millimetre we have not validated.”

---

### 0:40 — Karnataka

Breadcrumb: India → Karnataka.  
“Verified administrative topology is loaded for Karnataka from the gauge network.”

---

### 0:55 — District

Select **Hassan** (or click a cluster). Map zooms to real stations.

---

### 1:10 — Block

Select **Belur**.

---

### 1:20 — Panchayat

Select **Arehalli**.  
Say: “These names come from gauge topology. **Panchayat boundary polygons are not held** — we will not draw fake shapes.”

---

### 1:35 — Forecast interface (Real Data)

Show date + lead.  
“This number is the **ECMWF IFS 0.25° cell**, nearest grid point, JJAS 2025 archive — source, run, valid time, lead, resolution on screen. It is **not** a Panchayat forecast. That engine is labelled pending validation.”

---

### 1:50 — Uncertainty / distribution

“This is the product idea: expected rainfall, predictive uncertainty, not a single fake point. In Real Data mode the probability engine is **not connected**, so we show pending — not a made-up sigma.”

---

### 2:05 — Thresholds

Point at Rain > 10 / 25 / 50 mm.  
“Those are the agricultural decision cuts. Probabilities stay pending until the distributional model is validated.”

---

### 2:20 — Advisory + Demo toggle

Switch to **Demo scenario**. Read the orange banner aloud:

> DEMONSTRATION SCENARIO — NOT A LIVE FORECAST

Walk Irrigation → Spraying → Sowing → Fertiliser → Harvest → Heavy rain.  
“The rule engine is built. It will not issue an operational recommendation until a validated forecast exists.”

---

### 2:35 — Data & Methodology

Open the nav item.  
ECMWF IFS 0.25°, semantics PASS; NWDP gauges; ETOPO 2022; IMD 0.25° historical field is **interpolated, not Panchayat truth**.  
Scientific status: information-value **FAIL** (`R_oos` −2.94%). Distributional pathway **promising / under validation** (+0.278 nats, R² 0.0225).

---

### 2:50 — Research roadmap

Architecture page: deployed pipeline vs dashed **RESEARCH ROADMAP — NOT YET DEPLOYED** (higher-res NWP → gate → GAT → MDN).

---

### 3:00 — Close

“Rather than fabricate precision we cannot validate, our system makes uncertainty explicit and builds the Panchayat forecasting layer on verified forecast information.”

Stop talking. Leave the demo banner visible.

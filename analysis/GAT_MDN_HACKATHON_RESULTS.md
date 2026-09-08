# GAT + MDN on verified ECMWF JJAS 2025 — held-out results

**Run:** `run_gat_mdn_verified.py` · **Ablations:** `run_gat_mdn_ablations.py` · **Machine-readable:** [GAT_MDN_HACKATHON_RESULTS.json](GAT_MDN_HACKATHON_RESULTS.json)

Every number below is held out. No model was scored on data it was fitted on, no random row split was used anywhere, and the test fold was scored once per configuration.

## 1. Data

- **89,177 station-days**, 737 real Karnataka gauges, 121 days, JJAS 2025
- Graph: 29,256 edges from geography and terrain only — never from rainfall correlation
- Forecast: ECMWF IFS 0.25° lead-1, semantics verified from GRIB metadata

Dataset SHA-256 (immutable, read-only):

- `data/sih26074/ecmwf/jjas2025_cum_lead1.npz` — `9f3d6e6f1c9e29415f9691910340c730…`
- `data/sih26074/gfs/jjas2025_cum.npz` — `8c81530cd108147425b5a07ea8e2c30f…`
- `data/ksndmc/ksndmc_daily_jjas.npz` — `6cba983354e4a8a81faac66b76f0507d…`

### Leakage controls actually enforced

| Control | Status |
|---|---|
| Station / Panchayat / block / district ID as feature | **none** |
| Raw latitude / longitude as node feature | **none** (identity memorisation) |
| `monsoon_sum_JJAS_mm` (post-season quantity) | **banned, asserted at load** |
| Normalisation statistics | training fold only |
| Held-out stations in the training graph | **edges deleted** |
| Random row split | **never used** |
| Feature audit | PASS |

Features — state: `P, spatial_sd, crossmodel, tendency` · node: `elev_mean, elev_relief, slope_mag`

## 2. Point performance

### temporal (1 fold(s))

| Model | MAE | RMSE | Bias | Corr | R² |
|---|---|---|---|---|---|
| A0 · ECMWF coarse forecast | 7.516 | 14.318 | -0.095 | 0.593 | 0.349 |
| A1 · Gaussian, σ = f(P) | 7.516 | 14.318 | -0.095 | 0.593 | 0.349 |
| A2 · Gaussian, constant σ | 7.516 | 14.318 | -0.095 | 0.593 | 0.349 |
| A3 · Ridge residual | 8.688 | 14.476 | -0.791 | 0.590 | 0.335 |
| A4 · Difference-Aware GAT (point) | 6.473 | 14.205 | 2.732 | 0.620 | 0.360 |
| A5 · GAT + MDN | 7.659 | 13.933 | -1.003 | 0.623 | 0.384 |

### spatial_block (8 fold(s))

| Model | MAE | RMSE | Bias | Corr | R² |
|---|---|---|---|---|---|
| A0 · ECMWF coarse forecast | 8.078 | 16.457 | 0.896 | 0.492 | 0.185 |
| A1 · Gaussian, σ = f(P) | 8.078 | 16.457 | 0.896 | 0.492 | 0.185 |
| A2 · Gaussian, constant σ | 8.078 | 16.457 | 0.896 | 0.492 | 0.185 |
| A3 · Ridge residual | 8.454 | 15.938 | 0.461 | 0.496 | 0.173 |
| A4 · Difference-Aware GAT (point) | 7.508 | 17.626 | 4.968 | 0.464 | 0.150 |
| A5 · GAT + MDN | 7.891 | 16.017 | 0.637 | 0.498 | 0.208 |

### leave_cell_out (5 fold(s))

| Model | MAE | RMSE | Bias | Corr | R² |
|---|---|---|---|---|---|
| A0 · ECMWF coarse forecast | 8.045 | 16.396 | 0.868 | 0.647 | 0.409 |
| A1 · Gaussian, σ = f(P) | 8.045 | 16.396 | 0.868 | 0.647 | 0.409 |
| A2 · Gaussian, constant σ | 8.045 | 16.396 | 0.868 | 0.647 | 0.409 |
| A3 · Ridge residual | 8.399 | 15.727 | 0.099 | 0.676 | 0.454 |
| A4 · Difference-Aware GAT (point) | 7.214 | 16.514 | 2.727 | 0.662 | 0.402 |
| A5 · GAT + MDN | 7.853 | 15.643 | -0.323 | 0.684 | 0.462 |

### spatiotemporal (8 fold(s))

| Model | MAE | RMSE | Bias | Corr | R² |
|---|---|---|---|---|---|
| A0 · ECMWF coarse forecast | 7.534 | 14.359 | -0.068 | 0.507 | 0.230 |
| A1 · Gaussian, σ = f(P) | 7.534 | 14.359 | -0.068 | 0.507 | 0.230 |
| A2 · Gaussian, constant σ | 7.534 | 14.359 | -0.068 | 0.507 | 0.230 |
| A3 · Ridge residual | 8.595 | 14.539 | -0.410 | 0.479 | 0.164 |
| A4 · Difference-Aware GAT (point) | 7.874 | 17.005 | 3.072 | 0.343 | 0.002 |
| A5 · GAT + MDN | 7.686 | 14.335 | -0.645 | 0.496 | 0.222 |

## 3. Distributional performance

### temporal

| Model | NLL | CRPS | 50% cov | 80% cov | 90% cov | 90% width | Sharpness | PIT KS | Mass < 0 |
|---|---|---|---|---|---|---|---|---|---|
| A2 · constant σ | **4.1312** | 7.1352 | 0.8309 | 0.9381 | 0.9599 | 60.10 | 18.27 | 0.2564 | 0.3545 |
| A1 · σ = f(P) | **3.6969** | 5.8295 | 0.8626 | 0.9413 | 0.9577 | 44.97 | 13.67 | 0.2490 | 0.3331 |
| A5 · GAT + MDN | **2.8478** | 5.0918 | 0.5063 | 0.8466 | 0.9260 | 34.72 | 7.45 | 0.0384 | 0.2917 |

### spatial_block

| Model | NLL | CRPS | 50% cov | 80% cov | 90% cov | 90% width | Sharpness | PIT KS | Mass < 0 |
|---|---|---|---|---|---|---|---|---|---|
| A2 · constant σ | **4.2965** | 7.5451 | 0.7910 | 0.9052 | 0.9323 | 53.27 | 16.19 | 0.2606 | 0.3430 |
| A1 · σ = f(P) | **3.7142** | 6.1943 | 0.8207 | 0.9266 | 0.9465 | 41.67 | 12.67 | 0.2750 | 0.3267 |
| A5 · GAT + MDN | **2.6861** | 5.5619 | 0.4066 | 0.7856 | 0.9024 | 32.52 | 6.20 | 0.1736 | 0.2442 |

### leave_cell_out

| Model | NLL | CRPS | 50% cov | 80% cov | 90% cov | 90% width | Sharpness | PIT KS | Mass < 0 |
|---|---|---|---|---|---|---|---|---|---|
| A2 · constant σ | **4.2203** | 7.4794 | 0.7972 | 0.9106 | 0.9376 | 53.86 | 16.37 | 0.2400 | 0.3464 |
| A1 · σ = f(P) | **3.7078** | 6.1789 | 0.8238 | 0.9288 | 0.9480 | 42.37 | 12.88 | 0.2375 | 0.3287 |
| A5 · GAT + MDN | **2.6030** | 5.3581 | 0.4490 | 0.8172 | 0.9145 | 34.09 | 6.60 | 0.0899 | 0.2539 |

### spatiotemporal

| Model | NLL | CRPS | 50% cov | 80% cov | 90% cov | 90% width | Sharpness | PIT KS | Mass < 0 |
|---|---|---|---|---|---|---|---|---|---|
| A2 · constant σ | **4.1640** | 7.1416 | 0.8227 | 0.9333 | 0.9553 | 58.93 | 17.91 | 0.2653 | 0.3502 |
| A1 · σ = f(P) | **3.6962** | 5.8266 | 0.8569 | 0.9395 | 0.9563 | 44.07 | 13.40 | 0.2661 | 0.3305 |
| A5 · GAT + MDN | **2.8281** | 5.1847 | 0.4666 | 0.8315 | 0.9254 | 34.23 | 6.76 | 0.0681 | 0.2817 |

## 4. Threshold reliability — temporal holdout

| Threshold | Observed freq | A1 predicted | A1 Brier | A5 predicted | A5 Brier |
|---|---|---|---|---|---|
| P(R > 10 mm) | 0.2128 | 0.3149 | 0.14391 | 0.2700 | 0.13071 |
| P(R > 25 mm) | 0.0944 | 0.1293 | 0.06924 | 0.1137 | 0.06327 |
| P(R > 50 mm) | 0.0358 | 0.0377 | 0.02772 | 0.0421 | 0.02687 |

Observed zero-rainfall fraction in the test half: **0.5027**

## 5. PIT histograms — temporal holdout

Ten equal probability bins; a perfectly calibrated forecast is flat at 4,496 per bin.

| Model | PIT histogram | KS |
|---|---|---|
| σ = f(P) | `[0, 75, 5827, 14625, 12916, 3386, 2272, 1731, 1488, 2637]` | 0.2490 |
| GAT + MDN | `[3098, 5830, 6052, 4652, 4243, 4112, 4402, 4797, 3972, 3799]` | 0.0384 |

## 6. Reference error decomposition, test half

- Total MSE **204.993**  ·  within-cell **71.462**  ·  cell-mean **133.531** mm²

## 6b. R_oos — the pre-registered information-value gate

Definition unchanged from `analysis/DECISION_CRITERION_PREREGISTERED.md` (git `eaed791`).
The coarse forecast is constant inside a cell, so a downscaler helps only if its own
within-cell deviation `p = pred - mean_cellday(pred)` tracks the true `w = y - ybar`:

```
R_oos = [ mean(w^2) - mean((w - p)^2) ] / MSE_total      gate: >= 10%
```

| Quantity | Value |
|---|---|
| Held-out station-days (Aug–Sep 2025) | 44,957 |
| MSE_total | 204.993 mm² |
| Within-cell MSE before correction | 71.462 mm² |
| Within-cell MSE after correction | 70.184 mm² |
| Within-cell MSE removed | 1.278 mm² |
| **R_oos** | **+0.624%** |
| Gate (≥ 10%) | **FAIL** |
| corr(model within-cell, true within-cell) | 0.161 |
| SD of the model's within-cell correction | 2.130 mm |

**For context — and this is the one genuinely new point-prediction result:**

| Method | R_oos |
|---|---|
| GFS 0.25° + static per-location correction | −2.25% |
| ECMWF 0.25° + static per-location correction | −2.94% |
| **ECMWF 0.25° + Difference-Aware GAT + MDN** | **+0.624%** |

This is the **first positive R_oos in the project**. The GAT does extract a small amount
of real within-cell signal that static per-location corrections could not — those were
negative, i.e. actively harmful. The correlation of 0.161 between the model's within-cell
correction and the true one is weak but the right sign.

It is nonetheless **about sixteen times below the pre-registered 10% gate**, and the gate
is not moved to accommodate it. The correct statement is: *the graph model turns a harmful
correction into a very slightly helpful one, and that is still nowhere near enough to
claim Panchayat-level point-forecast skill.*

## 7. Ablations

See [GAT_MDN_ABLATIONS.md](GAT_MDN_ABLATIONS.md).

- Total NLL gain A1 → A5: **0.9216** nats
- Attributable to mixture SHAPE alone: **1.0874** nats
- Attributable to extra INFORMATION: **-0.1658** nats


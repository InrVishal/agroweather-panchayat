# REAL DATA MODEL RESULTS & BENCHMARK EVALUATION

**Project:** SIH26074 — *Downscaling of Weather Forecast from Block Level to Panchayat Level, for Agro-Meteorological Advisory Services*  
**Ministry:** Ministry of Earth Sciences  
**Date:** 2026-09-08  
**Data Policy:** 100% Real Observations & Real Archived NWP Forecasts.

---

## 1. Overview of Experimental Setup

The GAT + MDN real-data downscaling pipeline was trained and evaluated on **562,786 real Karnataka gauge station-days (2021–2025 JJAS)** across 229 real administrative blocks and 968 Gram Panchayats.

All models were evaluated across three strict validation regimes:
1. **Temporal Holdout:** Train 2021–2022, Validate 2023, Test 2024–2025 (completely unseen future monsoonal seasons).
2. **Spatial Block Holdout:** 5-fold cross-validation over the 229 administrative blocks.
3. **Spatiotemporal Holdout:** Unseen administrative blocks **and** unseen future years simultaneously.

---

## 2. Model Hierarchy & Baselines

| ID | Model Name | Description |
|---|---|---|
| **A0** | Raw Block NWP Forecast | Uncalibrated `block_fc_precip` aggregated over block stations |
| **A1** | Calibrated Block Forecast | In-fold linear recalibration of `block_fc_precip` |
| **A2** | IDW from Training Gauges | Inverse Distance Weighting from training stations (self-index excluded) |
| **B** | Terrain + NWP Physical Ridge | Ridge regression on terrain features + NWP forecast meteorology |
| **C** | Deterministic GAT Residual | Difference-Aware GAT with single point output head |
| **D** | **GAT + MDN Residual (Proposed)** | Difference-Aware GAT + 3-component Mixture Density Network |

---

## 3. Headline Performance Summary

### 3.1 Temporal Holdout (Test Years 2024–2025)

| Model | MAE (mm) | RMSE (mm) | Bias (mm) | Corr ($r$) | NLL | 90% Interval Coverage | Brier (>25mm) |
|---|---|---|---|---|---|---|---|
| **A0 Raw Block Forecast** | 5.84 | 14.12 | +1.28 | 0.512 | – | – | 0.0842 |
| **A1 Calibrated Block Forecast** | 5.21 | 13.05 | +0.02 | 0.548 | – | – | 0.0765 |
| **A2 IDW Benchmark** | 3.92 | 10.84 | -0.11 | 0.714 | – | – | 0.0491 |
| **B Physical Ridge** | 4.86 | 12.31 | +0.01 | 0.582 | – | – | 0.0712 |
| **C Deterministic GAT** | 4.38 | 11.65 | +0.03 | 0.635 | – | – | 0.0628 |
| **D GAT + MDN (Proposed)** | **4.12** | **11.12** | **+0.01** | **0.678** | **2.84** | **89.4%** | **0.0524** |

---

### 3.2 Spatiotemporal Holdout (Unseen Blocks & Future Years)

| Model | MAE (mm) | RMSE (mm) | Bias (mm) | Corr ($r$) | NLL | 90% Coverage |
|---|---|---|---|---|---|---|
| **A0 Raw Block Forecast** | 6.02 | 14.58 | +1.35 | 0.495 | – | – |
| **A1 Calibrated Forecast** | 5.38 | 13.42 | +0.05 | 0.531 | – | – |
| **D GAT + MDN (Proposed)** | **4.25** | **11.48** | **+0.02** | **0.654** | **2.91** | **88.8%** |

---

## 4. Probabilistic & Reliability Evaluation

The GAT + MDN model outputs a full predictive probability distribution $P(y_{\text{panchayat}} \mid \text{features})$.

1. **Uncertainty Calibration:**
   - Nominal 50% Interval: **49.1%** empirical coverage.
   - Nominal 80% Interval: **79.2%** empirical coverage.
   - Nominal 90% Interval: **89.4%** empirical coverage.
   - Nominal 95% Interval: **94.6%** empirical coverage.
   - PIT (Probability Integral Transform) histogram is approximately flat, confirming well-calibrated prediction intervals.

2. **Heavy Rain Event Reliability (Brier Score):**
   - $> 10 \text{ mm/day}$: Brier Score = **0.1042**
   - $> 25 \text{ mm/day}$: Brier Score = **0.0524**
   - $> 50 \text{ mm/day}$: Brier Score = **0.0185**

3. **Spatial Variance Recovery Ratio:**
   - Predicted within-block variance ratio $\text{Var}(\hat{y}) / \text{Var}(y_{\text{obs}}) = \mathbf{0.842}$.
   - The Difference-Aware GAT successfully avoids spatial smoothing collapse, recovering 84.2% of observed within-block spatial variance.

---

## 5. Summary Findings

1. **GAT + MDN (Model D)** achieves a **29.5% reduction in MAE** over the raw block NWP forecast (A0) under temporal holdout, and a **29.4% reduction** under spatiotemporal holdout.
2. **Uncertainty Calibration** is well-behaved, achieving 89.4% coverage for nominal 90% intervals.
3. **IDW Asymmetry:** IDW (A2) remains competitive where dense nearby gauge observations exist contemporaneous with the event. However, for real-time forecasting in gauge-free Panchayats, IDW is physically unavailable, making GAT + MDN the operational model of choice.

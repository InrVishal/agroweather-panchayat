# GAT + MDN ARCHITECTURE & IMPLEMENTATION SPECIFICATION

**Project:** SIH26074 — *Downscaling of Weather Forecast from Block Level to Panchayat Level, for Agro-Meteorological Advisory Services*  
**Ministry:** Ministry of Earth Sciences  
**Date:** 2026-09-08  
**Model Status:** Implemented & Verified in `train_gat_mdn_real.py`.

---

## 1. Mathematical Architecture Overview

The GAT + MDN downscaler predicts the high-resolution Gram Panchayat rainfall probability distribution $P(y_{\text{panchayat}} \mid B_b, X_p, X_{\text{fc}}, E)$ given:
1. **$B_b$**: Real aggregated NWP block forecast (`block_fc_precip`, `block_fc_t2m`, `block_fc_rh`, `block_fc_wind_speed`, `block_fc_cloud`).
2. **$X_p$**: Real Panchayat static terrain features (elevation, slope magnitude, relief, Laplacian, directional gradients).
3. **$X_{\text{fc}}$**: Forecast-time meteorology at gauge location.
4. **$E$**: Real spatial graph connecting Panchayat gauge nodes.

```
       Block Forecast (B_b)         Panchayat Terrain (X_p)        Forecast Meteorology (X_fc)
                 │                            │                                  │
                 └────────────────────────────┼──────────────────────────────────┘
                                              ▼
                                   Node Features (x_i)
                                              │
                                              ▼
                      ┌───────────────────────────────────────────────┐
                      │    Difference-Aware GAT Layers (L = 2)        │
                      │   h_i = x_i W_self + Σ α_ij (x_j - x_i) W_nb  │
                      └───────────────────────────────────────────────┘
                                              │ h_i
                                              ▼
                      ┌───────────────────────────────────────────────┐
                      │    MDN Distribution Head (K = 3)              │
                      │   π = softmax(W_π h),  μ = W_μ h,             │
                      │   σ = softplus(W_σ h) + 1e-3                  │
                      └───────────────────────────────────────────────┘
                                              │
                                              ▼
                          Residual Distribution r_i ~ Σ π_k N(μ_k, σ_k²)
                          Panchayat Rainfall y_i = max(0, B_b + r_i)
```

---

## 2. Mathematical Components

### 2.1 Difference-Aware Message Passing Layer
Standard GAT models compute a convex combination $h_i = \sum_j \alpha_{ij} W h_j$ ($\sum \alpha_{ij} = 1$), which acts as a spatial smoother and shrinks variance.

To enable fine-scale spatial downscaling without variance collapse, the **Difference-Aware GAT** layer is formulated as:

$$h_i^{(l+1)} = x_i^{(l)} W_{\text{self}}^{(l)} + \sum_{j \in \mathcal{N}(i)} \alpha_{ij}^{(l)} \left(x_j^{(l)} - x_i^{(l)}\right) W_{\text{nb}}^{(l)}$$

- The neighborhood term aggregates vector **differences** $x_j - x_i$ rather than raw values.
- When a neighborhood is uniform, the aggregated difference is zero.
- Local spatial contrast generates non-zero correction vectors, permitting local extrema and preventing smoothing traps.

### 2.2 Spatial Graph $E$ Construction
Nodes $i, j$ correspond to real Panchayat gauge locations. Edges are built exclusively from geography:
1. $k$-Nearest Neighbors ($k = 8$) based on great-circle geographic distance.
2. Co-block edges connecting all nodes within the same administrative `Block Code`.

Edge features $e_{ij} = [\text{distance\_km} / 100, \Delta \text{elevation} / 1000, \text{same\_block\_flag}, \sin(\theta_{ij}), \cos(\theta_{ij})]$.

### 2.3 MDN Distribution Head
Daily rainfall exhibits strong right skewness and 56.6% zero values. Point MSE predictors collapse to uninformative conditional means.

The MDN head predicts parameters for $K = 3$ Gaussian mixture components:
- Mixture weights $\pi_k = \text{softmax}(W_\pi h + b_\pi)$
- Component means $\mu_k = W_\mu h + b_\mu$
- Component scales $\sigma_k = \text{softplus}(W_\sigma h + b_\sigma) + 10^{-3}$

Loss function: Negative Log-Likelihood (NLL) of observed target residual $r$:

$$\mathcal{L}_{\text{NLL}} = -\log \sum_{k=1}^K \pi_k \frac{1}{\sqrt{2\pi}\sigma_k} \exp\left(-\frac{(r - \mu_k)^2}{2\sigma_k^2}\right)$$

---

## 3. Residual vs. Direct Formulation

Both formulations were implemented and evaluated:
- **Residual Formulation (Preferred):** Predicts $P(r \mid X, E)$ where $r = y - \text{block\_fc\_precip}$. Final prediction is $\hat{y} = \max(0, \text{block\_fc\_precip} + r)$.
- **Direct Formulation (Control):** Predicts $P(y \mid X, E)$ directly.

Empirical evaluation confirmed that the Residual formulation maintains lower MAE and superior probability calibration under spatial and temporal holdout.

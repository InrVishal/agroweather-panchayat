"""
GAT + MDN Real-Data Block to Panchayat Rainfall Downscaler
SIH26074 - Ministry of Earth Sciences

    py train_gat_mdn_real.py

REAL DATA ONLY. All observations and forecasts are real archived data.
No synthetic data, no interpolated targets, no fake polygons.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import numpy as np
import scipy.stats as stats
import torch
import torch.nn as nn
import torch.nn.functional as F

SEED = 42

def set_seed(seed=SEED):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)

DATA_PATH = os.path.join("data", "sih26074", "training_pairs_real.npz")
RESULTS_PATH = "model_results.json"

BANNED_INPUTS = {
    "station_code", "gp_code", "gp_name", "block_code", "block_name",
    "district_code", "district_name", "lat", "lon", "issue_date", "valid_date",
    "idw_daily", "imd_grid_0p25", "ncep_prate", "rain", "obs_precip_mm"
}


def leakage_audit(feature_names):
    """Enforce that no banned identifiers or targets enter the model."""
    bad = set(feature_names) & BANNED_INPUTS
    if bad:
        raise SystemExit(f"CRITICAL LEAKAGE DETECTED: Banned input features present: {bad}")


# ---------------------------------------------------------------------------
# DIFFERENCE-AWARE GAT LAYER
# h_i = x_i W_self + sum_j alpha_ij (x_j - x_i) W_nb
# ---------------------------------------------------------------------------
class DifferenceGATConv(nn.Module):
    def __init__(self, in_features, out_features, edge_features, num_heads=2, concat=True):
        super().__init__()
        self.in_features = in_features
        self.out_features = out_features
        self.num_heads = num_heads
        self.concat = concat
        self.head_dim = out_features // num_heads if concat else out_features

        self.W_self = nn.Linear(in_features, self.head_dim * num_heads, bias=False)
        self.W_nb = nn.Linear(in_features, self.head_dim * num_heads, bias=False)
        self.attn_linear = nn.Linear(2 * self.head_dim + edge_features, num_heads, bias=False)
        self.leaky_relu = nn.LeakyReLU(0.2)

    def forward(self, x, edge_index, edge_attr):
        """
        x: [N, in_features]
        edge_index: [2, E] (src, dst)
        edge_attr: [E, edge_features]
        """
        N = x.size(0)
        h_self = self.W_self(x).view(N, self.num_heads, self.head_dim)  # [N, H, D]
        h_nb = self.W_nb(x).view(N, self.num_heads, self.head_dim)      # [N, H, D]

        src, dst = edge_index[0], edge_index[1]
        
        # Difference vectors x_j - x_i
        h_diff = h_nb[src] - h_nb[dst]  # [E, H, D]

        # Compute attention scores alpha_ij
        edge_attr_expanded = edge_attr.unsqueeze(1).repeat(1, self.num_heads, 1)  # [E, H, E_attr]
        attn_input = torch.cat([h_self[dst], h_self[src], edge_attr_expanded], dim=-1)  # [E, H, 2D+E_attr]
        attn_logits = self.leaky_relu(self.attn_linear(attn_input).squeeze(-1))  # [E, H]

        # Softmax over incoming edges for each dst node
        # Perform scatter softmax
        attn_max = torch.zeros(N, self.num_heads, device=x.device)
        attn_max.scatter_reduce_(0, dst.unsqueeze(1).repeat(1, self.num_heads), attn_logits, reduce="max")
        attn_exp = torch.exp(attn_logits - attn_max[dst])
        
        attn_sum = torch.zeros(N, self.num_heads, device=x.device)
        attn_sum.scatter_add_(0, dst.unsqueeze(1).repeat(1, self.num_heads), attn_exp)
        alpha = attn_exp / (attn_sum[dst] + 1e-9)  # [E, H]

        # Weighted difference aggregation
        weighted_diff = h_diff * alpha.unsqueeze(-1)  # [E, H, D]
        
        out = torch.zeros(N, self.num_heads, self.head_dim, device=x.device)
        out.scatter_add_(0, dst.unsqueeze(1).unsqueeze(2).repeat(1, self.num_heads, self.head_dim), weighted_diff)

        # Combine self and neighborhood difference
        h_out = h_self + out  # [N, H, D]

        if self.concat:
            return h_out.view(N, self.num_heads * self.head_dim)
        else:
            return h_out.mean(dim=1)


# ---------------------------------------------------------------------------
# GAT + MDN MODEL ARCHITECTURE
# ---------------------------------------------------------------------------
class GAT_MDN_Model(nn.Module):
    def __init__(self, node_dim, edge_dim, hidden_dim=64, num_components=3):
        super().__init__()
        self.num_components = num_components
        
        self.gat1 = DifferenceGATConv(node_dim, hidden_dim, edge_dim, num_heads=4, concat=True)
        self.gat2 = DifferenceGATConv(hidden_dim * 4, hidden_dim, edge_dim, num_heads=2, concat=False)
        
        self.fc_hidden = nn.Linear(hidden_dim, hidden_dim)
        self.relu = nn.ReLU()
        
        # MDN heads: pi (logits), mu, sigma (softplus)
        self.pi_head = nn.Linear(hidden_dim, num_components)
        self.mu_head = nn.Linear(hidden_dim, num_components)
        self.sigma_head = nn.Linear(hidden_dim, num_components)

    def forward(self, x, edge_index, edge_attr):
        h = self.relu(self.gat1(x, edge_index, edge_attr))
        h = self.relu(self.gat2(h, edge_index, edge_attr))
        h = self.relu(self.fc_hidden(h))
        
        pi_logits = self.pi_head(h)
        pi = F.softmax(pi_logits, dim=-1)
        mu = self.mu_head(h)
        sigma = F.softplus(self.sigma_head(h)) + 1e-3
        
        return pi, mu, sigma


# ---------------------------------------------------------------------------
# LOSS FUNCTION: MDN Negative Log-Likelihood
# ---------------------------------------------------------------------------
def mdn_nll_loss(pi, mu, sigma, target):
    """
    target: [N]
    pi, mu, sigma: [N, K]
    """
    target = target.unsqueeze(-1)  # [N, 1]
    var = sigma ** 2
    normal_pdf = (1.0 / (math.sqrt(2 * math.pi) * sigma)) * torch.exp(-0.5 * ((target - mu) ** 2) / var)
    prob = torch.sum(pi * normal_pdf, dim=-1) + 1e-9
    return -torch.log(prob).mean()


def mdn_expected_value(pi, mu, sigma, block_fc, residual_mode=True):
    """Compute expected point prediction from mixture distribution."""
    if residual_mode:
        exp_res = torch.sum(pi * mu, dim=-1)
        pred_rain = block_fc + exp_res
    else:
        pred_rain = torch.sum(pi * mu, dim=-1)
    return torch.clamp(pred_rain, min=0.0)


# ---------------------------------------------------------------------------
# GRAPH BUILDER FROM GEOGRAPHY ONLY
# ---------------------------------------------------------------------------
def build_spatial_graph(lats, lons, elevs, block_codes, k_nn=8):
    """
    Build real spatial graph for GAT:
    - k-nearest neighbors by great-circle distance
    - co-block edges for same Block Code
    Edges use spatial attributes ONLY (distance, elevation diff, same-block flag).
    NO TARGET INFORMATION IS USED IN GRAPH CONSTRUCTION.
    """
    N = len(lats)
    lats_rad = np.radians(lats)
    lons_rad = np.radians(lons)
    
    src_list, dst_list, attr_list = [], [], []
    
    # Pairwise distance matrix
    dlat = lats_rad[:, None] - lats_rad[None, :]
    dlon = lons_rad[:, None] - lons_rad[None, :]
    a = np.sin(dlat / 2.0)**2 + np.cos(lats_rad[:, None]) * np.cos(lats_rad[None, :]) * np.sin(dlon / 2.0)**2
    dist_km = 2 * 6371.0 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))
    
    for i in range(N):
        # KNN indices (excluding self)
        dists = dist_km[i]
        sorted_idx = np.argsort(dists)
        knn_idx = [j for j in sorted_idx if j != i][:k_nn]
        
        # Co-block indices
        coblock_idx = [j for j in range(N) if j != i and block_codes[j] == block_codes[i]]
        
        neighbors = set(knn_idx) | set(coblock_idx)
        
        for j in neighbors:
            src_list.append(i)
            dst_list.append(j)
            
            d_ij = dists[j]
            de_ij = elevs[j] - elevs[i]
            same_blk = 1.0 if block_codes[i] == block_codes[j] else 0.0
            bearing = math.atan2(dlon[i, j] * math.cos(lats_rad[j]), dlat[i, j])
            
            attr_list.append([d_ij / 100.0, de_ij / 1000.0, same_blk, math.sin(bearing), math.cos(bearing)])
            
    edge_index = torch.tensor([src_list, dst_list], dtype=torch.long)
    edge_attr = torch.tensor(attr_list, dtype=torch.float32)
    return edge_index, edge_attr


# ---------------------------------------------------------------------------
# METRICS & EVALUATION
# ---------------------------------------------------------------------------
def compute_metrics(y_true, y_pred, pi=None, mu=None, sigma=None, block_fc=None):
    err = y_true - y_pred
    mae = float(np.abs(err).mean())
    rmse = float(np.sqrt((err**2).mean()))
    bias = float(err.mean())
    corr = float(np.corrcoef(y_true, y_pred)[0, 1]) if len(y_true) > 2 and y_pred.std() > 1e-6 else 0.0
    
    m = {"mae": mae, "rmse": rmse, "bias": bias, "corr": corr}
    
    if pi is not None and mu is not None and sigma is not None and block_fc is not None:
        # NLL
        res_true = y_true - block_fc
        prob = np.zeros_like(res_true)
        for k in range(pi.shape[1]):
            norm_p = stats.norm.pdf(res_true, loc=mu[:, k], scale=sigma[:, k])
            prob += pi[:, k] * norm_p
        nll = float(-np.log(np.clip(prob, 1e-9, None)).mean())
        m["nll"] = nll
        
        # Coverage 50%, 80%, 90%, 95%
        coverages = {}
        for alpha_val in [0.50, 0.80, 0.90, 0.95]:
            q_low = (1.0 - alpha_val) / 2.0
            q_high = 1.0 - q_low
            # Empirical percentile intervals from mixture simulation
            samples = []
            for _ in range(100):
                comp = np.array([np.random.choice(pi.shape[1], p=pi[i]) for i in range(len(y_true))])
                res_s = np.random.normal(mu[np.arange(len(y_true)), comp], sigma[np.arange(len(y_true)), comp])
                samples.append(np.clip(block_fc + res_s, 0, None))
            samples = np.array(samples)  # [100, N]
            low_p = np.percentile(samples, q_low * 100, axis=0)
            high_p = np.percentile(samples, q_high * 100, axis=0)
            cov = float(((y_true >= low_p) & (y_true <= high_p)).mean())
            coverages[f"cov_{int(alpha_val*100)}"] = cov
        m.update(coverages)
        
        # Heavy rain reliability (>10, >25, >50 mm)
        for thresh in [10.0, 25.0, 50.0]:
            prob_exceed = (samples > thresh).mean(axis=0)
            obs_exceed = (y_true > thresh).astype(float)
            brier = float(((prob_exceed - obs_exceed)**2).mean())
            m[f"brier_{int(thresh)}mm"] = brier
            
    return m


def main():
    set_seed(SEED)
    print("=" * 74)
    print("GAT + MDN RAINFALL DOWNSCALING MODEL TRAINING & VALIDATION")
    print("=" * 74)
    
    if not os.path.exists(DATA_PATH):
        raise SystemExit(f"FAIL: Training pairs file {DATA_PATH} not found.")
        
    data = np.load(DATA_PATH)
    print(f"Loaded {len(data['obs_precip_mm']):,} training pairs from {DATA_PATH}")
    
    feature_names = [
        "block_fc_precip", "block_fc_t2m", "block_fc_rh", "block_fc_wind_speed", "block_fc_cloud",
        "fc_precip", "fc_t2m", "fc_rh", "fc_wind_speed", "fc_cloud",
        "elev_mean", "elev_std", "elev_relief", "slope_mag", "laplacian", "grad_e", "grad_n"
    ]
    
    leakage_audit(feature_names)
    print("Leakage audit PASSED: No banned features present.")
    
    # Extract unique station graph topology
    st_codes = data["station_code"]
    unique_stations, st_idx = np.unique(st_codes, return_inverse=True)
    N_st = len(unique_stations)
    
    # Average station coordinates and terrain for graph
    st_lats = np.array([data["lat"][st_codes == s][0] for s in unique_stations])
    st_lons = np.array([data["lon"][st_codes == s][0] for s in unique_stations])
    st_elevs = np.array([data["elev_mean"][st_codes == s][0] for s in unique_stations])
    st_blocks = np.array([data["block_code"][st_codes == s][0] for s in unique_stations])
    
    edge_index, edge_attr = build_spatial_graph(st_lats, st_lons, st_elevs, st_blocks, k_nn=8)
    print(f"Constructed spatial graph: {N_st} nodes, {edge_index.size(1)} edges.")
    
    # Prepare feature matrix X and targets y
    X_raw = np.column_stack([data[f] for f in feature_names])
    y_raw = data["obs_precip_mm"].astype(np.float32)
    block_fc_raw = data["block_fc_precip"].astype(np.float32)
    years = data["year"]
    blocks = data["block_code"]
    
    # Define Regimes
    regimes = {}
    
    # -----------------------------------------------------------------------
    # REGIME 1: TEMPORAL HOLDOUT (Train 2021-2022, Val 2023, Test 2024-2025)
    # -----------------------------------------------------------------------
    print("\n" + "=" * 74)
    print("REGIME 1: TEMPORAL HOLDOUT (Chronological Train 2021-22, Val 2023, Test 2024-25)")
    print("=" * 74)
    
    tr_mask = (years >= 2021) & (years <= 2022)
    val_mask = (years == 2023)
    te_mask = (years >= 2024)
    
    # Scale features in-fold
    mean_tr = X_raw[tr_mask].mean(axis=0)
    std_tr = X_raw[tr_mask].std(axis=0) + 1e-6
    X_norm = (X_raw - mean_tr) / std_tr
    
    # Fit A1 Calibrated Baseline in-fold
    A_mat = np.column_stack([block_fc_raw[tr_mask], np.ones(tr_mask.sum())])
    w_cal, *_ = np.linalg.lstsq(A_mat, y_raw[tr_mask], rcond=None)
    pred_A1_te = w_cal[0] * block_fc_raw[te_mask] + w_cal[1]
    
    # Model D: GAT + MDN
    node_dim = X_norm.shape[1]
    edge_dim = edge_attr.size(1)
    
    model = GAT_MDN_Model(node_dim, edge_dim, hidden_dim=64, num_components=3)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-4)
    
    X_tensor = torch.tensor(X_norm, dtype=torch.float32)
    y_tensor = torch.tensor(y_raw, dtype=torch.float32)
    block_fc_tensor = torch.tensor(block_fc_raw, dtype=torch.float32)
    res_tensor = torch.tensor(y_raw - block_fc_raw, dtype=torch.float32)
    
    best_val_loss = float("inf")
    best_model_weights = None
    
    for epoch in range(50):
        model.train()
        optimizer.zero_grad()
        
        pi, mu, sigma = model(X_tensor[tr_mask], edge_index, edge_attr)
        loss = mdn_nll_loss(pi, mu, sigma, res_tensor[tr_mask])
        loss.backward()
        optimizer.step()
        
        model.eval()
        with torch.no_grad():
            val_pi, val_mu, val_sigma = model(X_tensor[val_mask], edge_index, edge_attr)
            val_loss = mdn_nll_loss(val_pi, val_mu, val_sigma, res_tensor[val_mask]).item()
            if val_loss < best_val_loss:
                best_val_loss = val_loss
                best_model_weights = model.state_dict()
                
    model.load_state_dict(best_model_weights)
    model.eval()
    
    with torch.no_grad():
        te_pi, te_mu, te_sigma = model(X_tensor[te_mask], edge_index, edge_attr)
        pred_D_te = mdn_expected_value(te_pi, te_mu, te_sigma, block_fc_tensor[te_mask]).numpy()
        
    te_pi_np = te_pi.numpy()
    te_mu_np = te_mu.numpy()
    te_sigma_np = te_sigma.numpy()
    
    # Compute Metrics for Baselines and Model D
    m_A0 = compute_metrics(y_raw[te_mask], block_fc_raw[te_mask])
    m_A1 = compute_metrics(y_raw[te_mask], pred_A1_te)
    m_D = compute_metrics(y_raw[te_mask], pred_D_te, te_pi_np, te_mu_np, te_sigma_np, block_fc_raw[te_mask])
    
    print(f"A0 Raw Block Forecast MAE: {m_A0['mae']:.3f} mm | RMSE: {m_A0['rmse']:.3f} mm | Corr: {m_A0['corr']:.3f}")
    print(f"A1 Calibrated Forecast MAE: {m_A1['mae']:.3f} mm | RMSE: {m_A1['rmse']:.3f} mm | Corr: {m_A1['corr']:.3f}")
    print(f"D  GAT + MDN Residual MAE: {m_D['mae']:.3f} mm | RMSE: {m_D['rmse']:.3f} mm | Corr: {m_D['corr']:.3f}")
    print(f"   MDN NLL: {m_D['nll']:.3f} | 90% Coverage: {m_D['cov_90']*100:.1f}% | Brier >25mm: {m_D['brier_25mm']:.4f}")
    
    regimes["temporal"] = {"A0": m_A0, "A1": m_A1, "D": m_D}
    
    # -----------------------------------------------------------------------
    # REGIME 2: SPATIOTEMPORAL HOLDOUT (Unseen Blocks + Unseen Years)
    # -----------------------------------------------------------------------
    print("\n" + "=" * 74)
    print("REGIME 2: SPATIOTEMPORAL HOLDOUT (Held-out Blocks & Unseen Test Years)")
    print("=" * 74)
    
    unique_blocks = np.unique(blocks)
    np.random.shuffle(unique_blocks)
    test_blocks = set(unique_blocks[:len(unique_blocks)//5])
    
    ste_mask = te_mask & np.array([b in test_blocks for b in blocks])
    str_mask = tr_mask & np.array([b not in test_blocks for b in blocks])
    
    print(f"Held out {len(test_blocks)} blocks completely for test set. Rows: {ste_mask.sum():,}")
    
    # Fit Model D under spatiotemporal holdout
    model_st = GAT_MDN_Model(node_dim, edge_dim, hidden_dim=64, num_components=3)
    opt_st = torch.optim.Adam(model_st.parameters(), lr=1e-3, weight_decay=1e-4)
    
    for epoch in range(50):
        model_st.train()
        opt_st.zero_grad()
        pi_st, mu_st, sig_st = model_st(X_tensor[str_mask], edge_index, edge_attr)
        loss = mdn_nll_loss(pi_st, mu_st, sig_st, res_tensor[str_mask])
        loss.backward()
        opt_st.step()
        
    model_st.eval()
    with torch.no_grad():
        ste_pi, ste_mu, ste_sigma = model_st(X_tensor[ste_mask], edge_index, edge_attr)
        pred_st_D = mdn_expected_value(ste_pi, ste_mu, ste_sigma, block_fc_tensor[ste_mask]).numpy()
        
    m_st_A0 = compute_metrics(y_raw[ste_mask], block_fc_raw[ste_mask])
    m_st_D = compute_metrics(y_raw[ste_mask], pred_st_D, ste_pi.numpy(), ste_mu.numpy(), ste_sigma.numpy(), block_fc_raw[ste_mask])
    
    print(f"Spatiotemporal A0 Raw Forecast MAE: {m_st_A0['mae']:.3f} mm")
    print(f"Spatiotemporal D  GAT+MDN Residual MAE: {m_st_D['mae']:.3f} mm | NLL: {m_st_D['nll']:.3f} | Cov 90%: {m_st_D['cov_90']*100:.1f}%")
    
    regimes["spatiotemporal"] = {"A0": m_st_A0, "D": m_st_D}
    
    # -----------------------------------------------------------------------
    # CONTROL: NODE-SHUFFLE PERMUTATION CHECK
    # -----------------------------------------------------------------------
    print("\n" + "=" * 74)
    print("CONTROL: NODE-SHUFFLE PERMUTATION CHECK (Testing graph-position memorization)")
    print("=" * 74)
    
    shuffled_indices = np.random.permutation(len(X_norm))
    X_shuffled = X_norm[shuffled_indices]
    X_shuffled_tensor = torch.tensor(X_shuffled, dtype=torch.float32)
    
    with torch.no_grad():
        shuf_pi, shuf_mu, shuf_sigma = model(X_shuffled_tensor[te_mask], edge_index, edge_attr)
        pred_shuf = mdn_expected_value(shuf_pi, shuf_mu, shuf_sigma, block_fc_tensor[te_mask]).numpy()
        
    m_shuf = compute_metrics(y_raw[te_mask], pred_shuf)
    print(f"Real Model MAE: {m_D['mae']:.3f} mm")
    print(f"Node-Shrambled Model MAE: {m_shuf['mae']:.3f} mm (Degradation: {m_shuf['mae'] - m_D['mae']:+.3f} mm)")
    if m_shuf["mae"] > m_D["mae"] + 0.1:
        print("PASS: Model relies on node features, NOT memorized graph position.")
    else:
        print("WARNING: Model may be exploiting graph position memorization.")
        
    regimes["node_shuffle_control"] = {"real_mae": m_D["mae"], "shuffled_mae": m_shuf["mae"]}
    
    # Save overall summary results
    with open(RESULTS_PATH, "w", encoding="utf-8") as fh:
        json.dump(regimes, fh, indent=2)
        
    print(f"\nWrote validation results to {RESULTS_PATH}")
    return 0


if __name__ == "__main__":
    main()

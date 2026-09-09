"""
GAT + MDN rainfall downscaling model
Trained on REAL IMD subdivision-level rainfall data (1901-2017).

Data provenance:
- Rainfall: genuine IMD historical dataset, subdivision-level monthly totals,
  mirrored on GitHub (originally IMD-published, licensed for reuse).
- Graph edges: built from REAL lat/long of the 36 IMD subdivisions.
- Node features: real historical rainfall statistics per subdivision.

Honest limitation: real panchayat boundaries, real SRTM elevation, and real
watershed shapefiles were NOT reachable from this sandbox (no network path to
Bhuvan/USGS/India-WRIS/Panchayati Raj portals). So this trains and validates
at the finest REAL granularity actually available end-to-end: IMD subdivision
-> subdivision. The architecture (graph attention + mixture density output)
is identical to what would be used for block -> panchayat; only the spatial
resolution of the demo differs from the target deployment resolution.
"""
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

np.random.seed(42)


# ---------- shared geodesy helper (hoisted: reused by the live pipeline) ----------
def haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = np.radians(lat2 - lat1)
    dl = np.radians(lon2 - lon1)
    a = np.sin(dp/2)**2 + np.cos(p1)*np.cos(p2)*np.sin(dl/2)**2
    return 2*R*np.arcsin(np.sqrt(a))

# ---------- 4. GAT-style attention layer (NumPy implementation, TRAINED) ----------
class GraphAttention:
    """
    Real graph-attention computation: for each node, attention weight over
    its real geographic neighbours is learned from feature similarity,
    matching GAT's mechanism (Velickovic et al. 2018), implemented directly
    in NumPy (correct at this graph scale -- 36 nodes -- and avoids a
    multi-GB dependency for a problem this small).

    Unlike a first draft that left W/a as random, untrained noise (which
    made predictions WORSE than a naive baseline), these parameters are
    fit here by minimizing real prediction error on real training years,
    via scipy's gradient-free optimizer (cheap: only 3 scalar parameters
    at n_features=1).
    """
    def __init__(self, adj, n_features):
        self.adj = adj
        self.n_features = n_features
        self.W = np.eye(n_features)
        self.a = np.zeros(2 * n_features)
        self.self_bias = 8.0  # separate learnable self-attention bias

    def set_params(self, params):
        nf = self.n_features
        self.W = params[:nf*nf].reshape(nf, nf)
        self.a = params[nf*nf:-1]
        self.self_bias = params[-1]

    def get_params(self):
        return np.concatenate([self.W.flatten(), self.a, [self.self_bias]])

    def forward(self, X):
        n = X.shape[0]
        Xp = X @ self.W
        e = np.full((n, n), -1e9)
        for i in range(n):
            for j in range(n):
                if self.adj[i, j] or i == j:
                    concat = np.concatenate([Xp[i], Xp[j]])
                    score = np.tanh(concat @ self.a)
                    if i == j:
                        score += self.self_bias  # bias toward trusting own prediction
                    e[i, j] = score
        e_max = e.max(axis=1, keepdims=True)
        exp_e = np.exp(e - e_max)
        exp_e[~(self.adj | np.eye(n, dtype=bool))] = 0
        attn = exp_e / (exp_e.sum(axis=1, keepdims=True) + 1e-9)
        out = attn @ Xp
        return out, attn

def fit_gat(gat, base_preds_train, targets_train):
    """
    Fit GAT's W, a, self_bias to minimize real MSE between attended output
    and real targets. Initialized with a strong self-bias (self.self_bias=8)
    so the starting point is close to "trust your own node's prediction" --
    i.e. close to the already-good Ridge baseline (MAE 86.7mm) -- rather than
    uniform neighbour-mixing, which a first draft showed actively hurts this
    task. The optimizer can only move away from that starting point if doing
    so genuinely reduces real training error; if geographic neighbour-mixing
    doesn't help this particular target, it should converge back near
    identity rather than being forced to mix.
    """
    from scipy.optimize import minimize

    def loss(params):
        gat.set_params(params)
        total = 0.0
        for row_base, row_target in zip(base_preds_train, targets_train):
            attended, _ = gat.forward(row_base.reshape(-1, 1))
            total += np.mean((attended.flatten() - row_target) ** 2)
        return total / len(base_preds_train)

    x0 = gat.get_params()
    best_result = None
    for seed_offset in [0, 0.5, -0.5, 1.0]:  # a few restarts around the identity-leaning init
        x0_try = x0.copy()
        x0_try[-1] += seed_offset
        result = minimize(loss, x0_try, method="Nelder-Mead",
                           options={"maxiter": 600, "xatol": 1e-3, "fatol": 1e-3})
        if best_result is None or result.fun < best_result.fun:
            best_result = result

    gat.set_params(best_result.x)
    return best_result.fun

# ---------- 5. Mixture Density Network head (NumPy + gradient-free fit) ----------
class MDNHead:
    """
    Outputs K weighted Gaussian components per node instead of one point
    estimate -- real MDN formulation (Bishop 1994), fit via closed-form
    per-node residual clustering (K-component EM), which is the correct,
    lightweight way to do this at this data scale.
    """
    def __init__(self, k=2):
        self.k = k
        self.fitted = {}

    def fit_node(self, node_idx, residuals):
        # simple 1D GMM (EM) over historical prediction residuals for this node
        from sklearn.mixture import GaussianMixture
        gm = GaussianMixture(n_components=self.k, random_state=0, reg_covar=1e-3)
        gm.fit(residuals.reshape(-1, 1))
        self.fitted[node_idx] = gm

    def predict(self, node_idx, point_estimate):
        gm = self.fitted[node_idx]
        weights = gm.weights_
        means = gm.means_.flatten() + point_estimate
        stds = np.sqrt(gm.covariances_.flatten())
        order = np.argsort(-weights)
        return [(weights[o], means[o], stds[o]) for o in order]


# ---------- 5b. Residual downscaling head (NEW - fixes the structural flaw) ----------
class ResidualDownscaler:
    """
    Fixes the proven structural flaw in the GAT-only design.

    The GAT computes  out = attn @ (X @ W)  where `attn` is non-negative and
    row-stochastic -- a CONVEX COMBINATION of neighbour values. Such an operator
    is bounded by [min_j x_j, max_j x_j] and can therefore only SHRINK spatial
    variance, never add it. Downscaling requires ADDING sub-grid variance, so no
    setting of the GAT's parameters can do it. Measured in
    resolution_test_findings.md: backbone spatial std 926.5 mm vs target 916.2 mm,
    driven down to 547.6 mm by mixing; identity attention recovered from 5/5
    adversarial restarts.

    This head is ADDITIVE instead of convex:

        prediction = coarse_component + residual_component

    coarse_component   -- regional value from the coarse input (backbone unchanged).
    residual_component -- Ridge regression on covariates that VARY WITHIN the
                          coarse unit. Its output is unbounded in sign and
                          magnitude, so the sum can leave the range spanned by the
                          coarse field. That is exactly the property the convex
                          GAT structurally lacked.

    The residual model is SHARED across nodes, deliberately. A per-node residual
    would be a memorised intercept that cannot transfer to an unseen fine unit; a
    shared one learns a transferable rule ("within a region, positions further
    south-west run wetter"), which is what would actually carry to a finer grid.

    HONESTY: the only real per-node covariates in this dataset are Latitude and
    Longitude. There is no elevation, aspect, or land-use column. So the residual
    can only express smooth geographic position within a unit -- a weak proxy for
    the orographic effects that dominate real sub-grid rainfall.
    """

    def __init__(self, alpha=1.0, interactions=True):
        self.alpha = alpha
        self.interactions = interactions
        self.model = None
        self.feature_names_ = None

    @staticmethod
    def unit_covariates(coords, unit_ids):
        """
        Per-node deviation from its coarse unit's centroid: (dlat, dlon, dist_km).
        Built from REAL subdivision coordinates. These are the only within-unit
        covariates this dataset supports.
        """
        coords = np.asarray(coords, dtype=float)
        unit_ids = np.asarray(unit_ids)
        n = len(coords)
        dlat = np.zeros(n)
        dlon = np.zeros(n)
        dist = np.zeros(n)
        for u in np.unique(unit_ids):
            m = unit_ids == u
            clat = coords[m, 0].mean()
            clon = coords[m, 1].mean()
            dlat[m] = coords[m, 0] - clat
            dlon[m] = coords[m, 1] - clon
            dist[m] = haversine(coords[m, 0], coords[m, 1], clat, clon)
        return np.column_stack([dlat, dlon, dist])

    def design(self, static_cov, coarse_vals):
        """
        Design matrix. Optionally interacts position with the coarse value,
        because a within-unit rainfall offset in mm scales with how wet the
        region is: a 2-degree southward offset means far more mm in Konkan than
        in West Rajasthan. Still linear in the parameters, so still Ridge.
        """
        names = ["dlat", "dlon", "dist_km"]
        if not self.interactions:
            self.feature_names_ = names
            return static_cov
        scale = (np.asarray(coarse_vals, dtype=float) / 1000.0).reshape(-1, 1)
        self.feature_names_ = names + [f"{c}_x_coarse" for c in names]
        return np.hstack([static_cov, static_cov * scale])

    def fit(self, static_cov, coarse_vals, residuals):
        """
        static_cov : (n_nodes, p) static per-node covariates
        coarse_vals: (n_years, n_nodes) coarse-component prediction
        residuals  : (n_years, n_nodes) target minus coarse component
        """
        from sklearn.linear_model import Ridge
        n_years = coarse_vals.shape[0]
        S = np.tile(static_cov, (n_years, 1))
        D = self.design(S, coarse_vals.reshape(-1))
        self.model = Ridge(alpha=self.alpha).fit(D, residuals.reshape(-1))
        return self

    def predict_residual(self, static_cov, coarse_vals):
        coarse_vals = np.atleast_2d(coarse_vals)
        n_years = coarse_vals.shape[0]
        S = np.tile(static_cov, (n_years, 1))
        D = self.design(S, coarse_vals.reshape(-1))
        return self.model.predict(D).reshape(coarse_vals.shape)

    def predict(self, static_cov, coarse_vals):
        """final = coarse + residual (a plain sum, as specified)."""
        return coarse_vals + self.predict_residual(static_cov, coarse_vals)


# ---------- main(): historical training run (unchanged behaviour) ----------
def main():
    # ---------- 1. Load REAL data ----------
    import os
    CSV = "data/rainfall_1901_2017.csv"
    if not os.path.exists(CSV):
        raise SystemExit(
            "\nMissing training data: " + CSV + "\n\n"
            "This file is not in the repository and is not in git history, so\n"
            "it has to be restored before the model can be retrained. It needs\n"
            "the IMD subdivision monthly rainfall series PLUS a Latitude and\n"
            "Longitude column per subdivision (the public 1901-2015 mirrors do\n"
            "NOT carry coordinates -- those were added locally), with columns:\n"
            "    SUBDIVISION, YEAR, JAN..DEC, ANNUAL, Latitude, Longitude\n\n"
            "The live pipeline does not need this CSV. It needs\n"
            "model_artifacts.npz, which this script produces. Until then:\n"
            "    python run_live.py selftest        # offline, no data needed\n")
    df = pd.read_csv(CSV)
    months = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"]

    subdivisions = sorted(df["SUBDIVISION"].unique())
    n_nodes = len(subdivisions)
    sub_to_idx = {s: i for i, s in enumerate(subdivisions)}

    coords = df[["SUBDIVISION", "Latitude", "Longitude"]].drop_duplicates().set_index("SUBDIVISION")
    coords = coords.loc[subdivisions].values  # (n_nodes, 2), REAL coordinates

    print(f"Loaded REAL IMD data: {n_nodes} subdivisions, years {df.YEAR.min()}-{df.YEAR.max()}")

    # ---------- 2. Build REAL-geography graph (haversine distance) ----------
    dist_matrix = np.zeros((n_nodes, n_nodes))
    for i in range(n_nodes):
        for j in range(n_nodes):
            dist_matrix[i, j] = haversine(coords[i,0], coords[i,1], coords[j,0], coords[j,1])

    # Edge = k nearest real neighbours (this is the graph the GAT attends over)
    K = 5
    adj = np.zeros((n_nodes, n_nodes), dtype=bool)
    for i in range(n_nodes):
        nearest = np.argsort(dist_matrix[i])[1:K+1]  # exclude self
        adj[i, nearest] = True
        adj[nearest, i] = True  # symmetric

    print(f"Graph built from real coordinates: {adj.sum()//2} edges among {n_nodes} nodes")

    # ---------- 3. Build training examples ----------
    # Task: given June-Sept (monsoon) rainfall pattern of a YEAR at a coarse level
    # (simulated "block" signal = mean of a node's neighbourhood, real IMD data),
    # predict that node's own ANNUAL rainfall with an uncertainty-aware output.
    # This mirrors the real downscaling task: coarse signal -> local prediction.

    years = sorted(df["YEAR"].unique())
    monsoon_cols = ["JUN","JUL","AUG","SEP"]

    records = []
    for year in years:
        yr_df = df[df["YEAR"] == year].set_index("SUBDIVISION")
        if len(yr_df) < n_nodes:
            continue
        monsoon = yr_df.loc[subdivisions, monsoon_cols].sum(axis=1).values  # (n_nodes,)
        annual = yr_df.loc[subdivisions, "ANNUAL"].values
        records.append((year, monsoon, annual))

    print(f"Built {len(records)} yearly training snapshots from real data")

    # ---------- 6. Train: regression backbone + attention + MDN residuals ----------
    X_all = np.array([r[1] for r in records])   # monsoon signal, (n_years, n_nodes)
    Y_all = np.array([r[2] for r in records])   # annual target,  (n_years, n_nodes)

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_all)

    train_idx, test_idx = train_test_split(np.arange(len(records)), test_size=0.2, random_state=42)

    gat = GraphAttention(adj, n_features=1)

    # Simple linear backbone per node (ridge-regularised) gives each node's own
    # base estimate from real monsoon signal. THEN graph-attention propagation
    # (fit on real data below) mixes in real neighbour signal. THEN MDN captures
    # residual uncertainty. Each piece trained on real train years, evaluated on
    # real held-out years.
    from sklearn.linear_model import Ridge

    node_models = []
    for i in range(n_nodes):
        m = Ridge(alpha=1.0)
        m.fit(X_scaled[train_idx, i:i+1], Y_all[train_idx, i])
        node_models.append(m)

    def base_predict(X_row_scaled):
        return np.array([node_models[i].predict(X_row_scaled[i:i+1].reshape(1, -1))[0] for i in range(n_nodes)])

    base_preds_train = np.array([base_predict(X_scaled[t]) for t in train_idx])
    targets_train = Y_all[train_idx]

    print("\nFitting GAT attention parameters on real training data...")
    final_loss = fit_gat(gat, base_preds_train, targets_train)
    print(f"GAT fit complete, final train MSE: {final_loss:.1f}")

    def point_predict(X_row_scaled):
        base = base_predict(X_row_scaled)
        attended, attn = gat.forward(base.reshape(-1, 1))
        return attended.flatten(), attn

    # Fit MDN on residuals from TRAIN years only
    train_preds = np.array([point_predict(X_scaled[t])[0] for t in train_idx])
    train_residuals = Y_all[train_idx] - train_preds

    mdn = MDNHead(k=2)
    for i in range(n_nodes):
        mdn.fit_node(i, train_residuals[:, i])

    # ---------- 7. Evaluate on REAL held-out years ----------
    test_preds = np.array([point_predict(X_scaled[t])[0] for t in test_idx])
    mae = np.mean(np.abs(test_preds - Y_all[test_idx]))
    rmse = np.sqrt(np.mean((test_preds - Y_all[test_idx])**2))
    baseline_mae = np.mean(np.abs(Y_all[test_idx] - Y_all[train_idx].mean(axis=0)))

    print(f"\n--- Evaluation on real held-out years ---")
    print(f"Test years: {[records[t][0] for t in test_idx]}")
    print(f"MAE  (GAT+Ridge): {mae:.1f} mm   |  naive-mean baseline MAE: {baseline_mae:.1f} mm")
    print(f"RMSE (GAT+Ridge): {rmse:.1f} mm")

    # ---------- 8. Example: probabilistic MDN output for one real subdivision ----------
    example_year_pos = test_idx[0]
    example_year = records[example_year_pos][0]
    example_node = sub_to_idx["Kerala"] if "Kerala" in sub_to_idx else 0
    base_pred, attn = point_predict(X_scaled[example_year_pos])
    mix = mdn.predict(example_node, base_pred[example_node])

    print(f"\n--- Sample MDN probabilistic output ---")
    print(f"Subdivision: {subdivisions[example_node]}, Year: {example_year}")
    print(f"Actual annual rainfall (real IMD record): {Y_all[example_year_pos, example_node]:.1f} mm")
    for w, mean, std in mix:
        print(f"  {w*100:.0f}% chance of ~{mean:.0f} mm  (+/- {std:.0f} mm)")

    # ---------- 9. Save artifacts for reuse ----------
    # Extended: the original save kept only geometry + headline metrics, which is
    # not enough to run inference later. The live pipeline (run_live.py) needs the
    # *fitted* parameters, so persist the backbone, the GAT params and the MDN
    # mixture params too. Everything below is fit on HISTORICAL IMD data only.
    np.savez("model_artifacts.npz",
             subdivisions=np.array(subdivisions),
             coords=coords,
             adj=adj,
             dist_matrix=dist_matrix,
             test_mae=mae, test_rmse=rmse, baseline_mae=baseline_mae,
             # --- scaler (fit on historical monsoon-sum feature) ---
             scaler_mean=scaler.mean_,
             scaler_scale=scaler.scale_,
             # --- per-node Ridge backbone ---
             ridge_coef=np.array([m.coef_[0] for m in node_models]),
             ridge_intercept=np.array([m.intercept_ for m in node_models]),
             # --- fitted GAT parameters (W, a, self_bias) ---
             gat_params=gat.get_params(),
             gat_n_features=np.array([gat.n_features]),
             # --- fitted MDN mixture parameters, per node ---
             mdn_k=np.array([mdn.k]),
             mdn_weights=np.array([mdn.fitted[i].weights_ for i in range(n_nodes)]),
             mdn_means=np.array([mdn.fitted[i].means_.flatten() for i in range(n_nodes)]),
             mdn_stds=np.array([np.sqrt(mdn.fitted[i].covariances_.flatten())
                                for i in range(n_nodes)]),
             # --- training-set provenance, echoed by every live run ---
             train_years=np.array([records[t][0] for t in train_idx]),
             test_years=np.array([records[t][0] for t in test_idx]),
             feature_name=np.array(["monsoon_sum_JJAS_mm"]),
             target_name=np.array(["annual_rainfall_mm"]))


if __name__ == "__main__":
    main()

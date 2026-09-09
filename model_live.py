"""
Live-inference extensions of the trained GAT + MDN model.

Both classes SUBCLASS the originals in train_model.py -- the attention
mechanism and the Gaussian-mixture formulation are inherited unchanged; this
module only adds what live operation needs:

  GeoGraphAttention(GraphAttention)
      - build_from_coords(): the same k-NN haversine graph construction the
        training script used, but over an arbitrary node set (districts or
        stations) instead of the 36 subdivisions
      - forward_fast(): vectorised, numerically identical to the inherited
        forward() (asserted in self_check()); the inherited O(n^2) Python loop
        is fine for 36 nodes but not for ~700 districts
      - load_trained(): restore W / a / self_bias fitted on historical data

  StationMDNHead(MDNHead)
      - inherits fit_node()/predict() (the 1-D GMM over residuals)
      - adds exceedance probabilities P(rain > threshold), quantiles, and a
        transfer mode that rescales historical residual spread onto a
        forecast of different magnitude

  ---------------------------------------------------------------------------
  SCALE-MISMATCH NOTICE -- read before quoting any live number
  ---------------------------------------------------------------------------
  The model in train_model.py was fit to map
        JJAS monsoon-sum (mm, subdivision)  ->  ANNUAL rainfall (mm, subdivision).
  The live endpoint supplies
        5-day forecast rainfall (mm, district).
  Those are different quantities on different spatial supports. Feeding live
  5-day millimetres into the historical ridge backbone and reading the output
  as millimetres would be meaningless.

  So the live path uses the trained pieces only where they transfer honestly:
    * the GAT attention parameters are dimensionless (W is 1x1, `a` is a
      2-vector, self_bias is a scalar) and act on a standardised feature, so
      they transfer to a new graph -- this is the spatial-smoothing operator.
    * the ridge backbone and the MDN residual spread are in ANNUAL-mm units
      and do NOT transfer. They are used only in `--target annual` mode.
  For `--target forecast5d` (the default live mode) the output stays in
  5-day-forecast millimetres, and the uncertainty must be calibrated against
  AWS/ARG station observations (validate_stations.py). Until that calibration
  has been run, uncertainty is reported as TRANSFERRED (historical relative
  spread) and is labelled as such in every output.
"""
from __future__ import annotations

import numpy as np

from train_model import GraphAttention, MDNHead, haversine


# ---------------------------------------------------------------------------
class GeoGraphAttention(GraphAttention):
    """GraphAttention over an arbitrary real-geography node set."""

    def __init__(self, adj, n_features=1, coords=None, node_names=None):
        super().__init__(adj, n_features)
        self.coords = coords
        self.node_names = node_names

    # -- construction -------------------------------------------------------
    @classmethod
    def build_from_coords(cls, coords, k=5, n_features=1, node_names=None):
        """
        Same k-nearest-neighbour haversine graph the training script builds for
        the 36 subdivisions, generalised to n nodes.
        """
        coords = np.asarray(coords, dtype=float)
        n = len(coords)
        if n < 2:
            raise ValueError("need at least 2 nodes to build a graph")
        lat = coords[:, 0][:, None]
        lon = coords[:, 1][:, None]
        dist = haversine(lat, lon, lat.T, lon.T)   # vectorised, same formula
        np.fill_diagonal(dist, np.inf)

        kk = min(k, n - 1)
        adj = np.zeros((n, n), dtype=bool)
        for i in range(n):
            nearest = np.argsort(dist[i])[:kk]
            adj[i, nearest] = True
            adj[nearest, i] = True
        obj = cls(adj, n_features=n_features, coords=coords, node_names=node_names)
        obj.dist_matrix = np.where(np.isinf(dist), 0.0, dist)
        return obj

    def load_trained(self, params) -> "GeoGraphAttention":
        """Restore W / a / self_bias fitted on historical data by fit_gat()."""
        self.set_params(np.asarray(params, dtype=float))
        return self

    # -- vectorised forward -------------------------------------------------
    def forward_fast(self, X):
        """
        Vectorised equivalent of the inherited forward(). Same masking, same
        softmax-with-max-subtraction, same self_bias handling.
        """
        X = np.asarray(X, dtype=float)
        n = X.shape[0]
        Xp = X @ self.W
        nf = self.n_features
        a_src, a_dst = self.a[:nf], self.a[nf:]

        # concat([Xp[i], Xp[j]]) @ a  ==  Xp[i]@a_src + Xp[j]@a_dst
        scores = (Xp @ a_src)[:, None] + (Xp @ a_dst)[None, :]
        e = np.tanh(scores)
        e = e + np.eye(n) * self.self_bias

        mask = self.adj | np.eye(n, dtype=bool)
        e = np.where(mask, e, -1e9)

        e_max = e.max(axis=1, keepdims=True)
        exp_e = np.exp(e - e_max)
        exp_e = np.where(mask, exp_e, 0.0)
        attn = exp_e / (exp_e.sum(axis=1, keepdims=True) + 1e-9)
        return attn @ Xp, attn

    def self_check(self, tol=1e-9) -> bool:
        """Assert forward_fast() reproduces the inherited forward() exactly."""
        rng = np.random.default_rng(0)
        X = rng.normal(size=(self.adj.shape[0], self.n_features))
        slow_out, slow_attn = super().forward(X)
        fast_out, fast_attn = self.forward_fast(X)
        ok = (np.allclose(slow_out, fast_out, atol=tol)
              and np.allclose(slow_attn, fast_attn, atol=tol))
        if not ok:
            raise AssertionError(
                "forward_fast() diverged from inherited forward(); "
                f"max diff {np.abs(slow_out - fast_out).max():.3e}")
        return True

    def forward(self, X):
        """Use the fast path for big graphs, the inherited one for small."""
        if X.shape[0] > 60:
            return self.forward_fast(X)
        return super().forward(X)

    # -- interpretability ---------------------------------------------------
    def top_influences(self, attn, node_idx, top=3):
        """Which real neighbours the attention actually leaned on."""
        row = attn[node_idx]
        order = np.argsort(-row)[:top]
        names = self.node_names if self.node_names is not None else range(len(row))
        return [(names[j], float(row[j])) for j in order if row[j] > 1e-6]


# ---------------------------------------------------------------------------
class StationMDNHead(MDNHead):
    """
    MDNHead extended for point-level probabilistic output.

    Inherits fit_node() (sklearn GaussianMixture over residuals) and predict()
    (weighted (w, mean, std) components) unchanged.
    """

    def __init__(self, k=2):
        super().__init__(k)
        self.calibrated_on = None   # "station-observations" | "transferred" | None
        self.relative_spread = {}   # node -> sigma / |signal|, for transfer mode

    # -- fitting ------------------------------------------------------------
    def fit_station_residuals(self, station_idx, residuals) -> bool:
        """
        Fit the mixture on REAL station-level residuals (prediction minus AWS/ARG
        observation). This is the only statistically honest source of
        station-level uncertainty. Needs enough points for a k-component GMM.
        """
        residuals = np.asarray(residuals, dtype=float)
        residuals = residuals[np.isfinite(residuals)]
        if len(residuals) < max(4, 2 * self.k):
            return False
        self.fit_node(station_idx, residuals)      # inherited
        self.calibrated_on = "station-observations"
        return True

    def set_transferred_spread(self, station_idx, sigma_mm, weights=None,
                               offsets=None):
        """
        Fallback when no station observations are available yet: express
        uncertainty as an explicit Gaussian mixture with the given spread,
        carried over from historical residual structure. Marked TRANSFERRED so
        no one mistakes it for calibrated station uncertainty.
        """
        k = self.k
        w = np.asarray(weights if weights is not None else np.full(k, 1.0 / k),
                       dtype=float)
        w = w / w.sum()
        off = np.asarray(offsets if offsets is not None else np.zeros(k), dtype=float)
        self.relative_spread[station_idx] = {
            "weights": w,
            "offsets": off,
            "stds": np.full(k, float(sigma_mm)) if np.isscalar(sigma_mm)
                    else np.asarray(sigma_mm, dtype=float),
        }
        if self.calibrated_on is None:
            self.calibrated_on = "transferred"

    # -- prediction ---------------------------------------------------------
    def mixture(self, node_idx, point_estimate):
        """Unified accessor: fitted GMM if present, else transferred spread."""
        if node_idx in self.fitted:
            return self.predict(node_idx, point_estimate)     # inherited
        if node_idx in self.relative_spread:
            s = self.relative_spread[node_idx]
            comps = [(float(w), float(point_estimate + o), float(sd))
                     for w, o, sd in zip(s["weights"], s["offsets"], s["stds"])]
            return sorted(comps, key=lambda c: -c[0])
        raise KeyError(f"no uncertainty model for node {node_idx}")

    @staticmethod
    def _mix_cdf(mix, x):
        from math import erf, sqrt
        return sum(w * 0.5 * (1.0 + erf((x - m) / (sd * sqrt(2.0) + 1e-12)))
                   for w, m, sd in mix)

    def exceedance(self, node_idx, point_estimate, threshold_mm):
        """P(rainfall > threshold) under the mixture -- what an advisory needs."""
        mix = self.mixture(node_idx, point_estimate)
        return float(min(1.0, max(0.0, 1.0 - self._mix_cdf(mix, threshold_mm))))

    def quantile(self, node_idx, point_estimate, q):
        """Numeric inverse-CDF of the mixture (bisection; monotone, so safe)."""
        mix = self.mixture(node_idx, point_estimate)
        lo = min(m - 6 * sd for _, m, sd in mix)
        hi = max(m + 6 * sd for _, m, sd in mix)
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if self._mix_cdf(mix, mid) < q:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    def summary(self, node_idx, point_estimate, thresholds=(0.1, 10.0, 35.0, 64.5)):
        """
        Probabilistic summary at IMD's own rainfall-category cut points:
          0.1  mm  -> any rain at all
          10   mm  -> light/moderate boundary
          35.5 mm  -> heavy-rain boundary (rounded to 35 here)
          64.5 mm  -> IMD 'heavy rainfall' warning threshold
        """
        mix = self.mixture(node_idx, point_estimate)
        return {
            "components": mix,
            "p50": self.quantile(node_idx, point_estimate, 0.50),
            "p10": self.quantile(node_idx, point_estimate, 0.10),
            "p90": self.quantile(node_idx, point_estimate, 0.90),
            "exceedance": {t: self.exceedance(node_idx, point_estimate, t)
                           for t in thresholds},
            "calibration": self.calibrated_on or "uncalibrated",
        }


# ---------------------------------------------------------------------------
def load_artifacts(path="model_artifacts.npz", allow_untrained=False,
                   assumed_spread=0.35):
    """
    Load what train_model.py saved.

    The ORIGINAL save format stored only geometry (subdivisions, coords, adj,
    dist_matrix) plus headline metrics -- no fitted parameters -- so live
    inference from it is impossible. The updated train_model.py also persists
    the scaler, the per-node Ridge backbone, the GAT parameters and the MDN
    mixtures.

    If you are holding an old-format file and cannot retrain (e.g. the training
    CSV is missing), `allow_untrained=True` builds a BRIDGE: it keeps the real
    subdivision geography from your file and supplies the GAT parameters that
    train_model.py's GraphAttention.__init__ starts from (W = I, a = 0,
    self_bias = 8.0). Those are the documented INITIALISATION values, not
    fitted ones, and everything downstream is tagged ASSUMED-PLACEHOLDER.

    The bridge is defensible for a demo for one specific reason: on this task
    fit_gat() moves self_bias UP, not down (a real run converged to 37.3), and
    both 8.0 and 37.3 saturate the softmax into a near-identity operator. So
    the bridge behaves very much like the fitted model. It is still not the
    fitted model, and the output says so on every line.
    """
    import os
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"{path} not found. Run `python train_model.py` first "
            f"(it needs data/rainfall_1901_2017.csv).")
    z = np.load(path, allow_pickle=True)
    required = ("gat_params", "ridge_coef", "scaler_mean", "mdn_weights")
    missing = [k for k in required if k not in z.files]
    if not missing:
        return z

    if not allow_untrained:
        raise ValueError(
            f"{path} is from the OLD save format (missing {missing}). It has "
            f"only geometry and metrics, not fitted weights, so live inference "
            f"is impossible.")

    # ---- build the bridge ------------------------------------------------
    n = len(z["subdivisions"])
    d = {k: z[k] for k in z.files}
    d["gat_params"] = np.array([1.0, 0.0, 0.0, 8.0])   # W=I, a=0, self_bias=8
    d["gat_n_features"] = np.array([1])
    d["mdn_k"] = np.array([2])
    d["scaler_mean"] = np.zeros(n)
    d["scaler_scale"] = np.ones(n)
    d["ridge_coef"] = np.zeros(n)
    d["ridge_intercept"] = np.zeros(n)
    d["mdn_weights"] = np.tile([0.7, 0.3], (n, 1))
    d["mdn_means"] = np.zeros((n, 2))
    d["mdn_stds"] = np.zeros((n, 2))
    d["feature_name"] = np.array(["<untrained bridge>"])
    d["target_name"] = np.array(["<untrained bridge>"])
    d["train_years"] = np.array([0])
    d["test_years"] = np.array([0])
    d["_untrained"] = np.array([True])
    d["_assumed_spread"] = np.array([float(assumed_spread)])
    d["_missing_keys"] = np.array(missing)
    return d

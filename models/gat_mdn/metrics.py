"""
Point and distributional scoring for the GAT+MDN JJAS-2025 experiment.

SIH26074 hackathon research prototype.

Point metrics (all models): MAE, RMSE, bias, correlation, R^2.
Distributional metrics: NLL, CRPS (Gaussian-mixture closed form), 50/80/90% interval
coverage and widths, PIT histogram + KS, sharpness, and threshold reliability
P(R > 10/25/50 mm) scored against observed frequency with a Brier score.

EVERYTHING HERE IS EXACT AND VECTORISED.  An earlier version drew 2,000 Monte Carlo
samples per row inside a Python loop, which is both slow and noisy.  Every quantity below
now comes from the mixture CDF in closed form:

    F(y)  = sum_k pi_k Phi((y - mu_k)/sigma_k)

  * PIT        = F(y)                                        -- exact
  * coverage   = mean( a/2 <= PIT <= 1 - a/2 )               -- exact, because y lies in
                 the central (1-a) interval EXACTLY when its PIT does.  No quantile
                 needed, so no root finding enters the coverage number.
  * width      = q(1-a/2) - q(a/2), by vectorised bisection on F (used for width ONLY)
  * P(R > t)   = 1 - F(t)                                    -- exact

A NOTE ON NON-NEGATIVITY, STATED RATHER THAN HIDDEN.  Rainfall is non-negative and has a
point mass at zero, but a Gaussian mixture is continuous and unbounded below.  Two
consequences are reported rather than clipped away:
  * `mass_below_zero` -- the probability the fitted mixture places on R < 0.  This is a
    real misspecification and is reported for every distributional model.
  * PIT cannot be uniform for ANY continuous predictive distribution when a finite
    fraction of observations are exactly 0.  `zero_fraction` is reported alongside the PIT
    diagnostics so the histogram is read with that in mind.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.special import logsumexp
from scipy.stats import norm as _norm

__all__ = ["point_metrics", "crps_gmm", "crps_gaussian", "mixture_cdf",
           "distribution_metrics", "distribution_metrics_gaussian"]


# ------------------------------------------------------------------ point metrics
def point_metrics(y, p):
    e = y - p
    ss = ((y - y.mean()) ** 2).sum()
    return dict(n=int(len(y)),
                mae=float(np.abs(e).mean()),
                rmse=float(np.sqrt((e ** 2).mean())),
                bias=float(e.mean()),
                corr=float(np.corrcoef(y, p)[0, 1])
                if len(y) > 2 and p.std() > 1e-9 else float("nan"),
                r2=float(1 - (e ** 2).sum() / ss) if ss > 0 else float("nan"))


# ----------------------------------------------------------- Gaussian-mixture CRPS
def crps_gmm(y, pi, mu, sigma):
    """Exact closed-form CRPS for a Gaussian mixture (Grimit et al. 2006).

    CRPS = sum_k pi_k A(y - mu_k, sigma_k^2)
           - 0.5 sum_k sum_l pi_k pi_l A(mu_k - mu_l, sigma_k^2 + sigma_l^2)
    with A(m, s^2) = m (2 Phi(m/s) - 1) + 2 s phi(m/s).

    Vectorised over N; the only loops are over the K components (K = 2, 3 or 5).
    """
    def A(m, s):
        z = m / s
        return m * (2 * _norm.cdf(z) - 1) + 2 * s * _norm.pdf(z)

    K = pi.shape[1]
    t1 = np.zeros(len(y))
    for k in range(K):
        t1 += pi[:, k] * A(y - mu[:, k], sigma[:, k])
    t2 = np.zeros(len(y))
    for k in range(K):
        for m_ in range(K):
            s2 = np.sqrt(sigma[:, k] ** 2 + sigma[:, m_] ** 2)
            t2 += pi[:, k] * pi[:, m_] * A(mu[:, k] - mu[:, m_], s2)
    return float(np.mean(t1 - 0.5 * t2))


def crps_gaussian(w, s):
    """CRPS of N(0, s^2) against scalar w. Closed form."""
    z = w / s
    return float(np.mean(s * (z * (2 * _norm.cdf(z) - 1) + 2 * _norm.pdf(z)
                              - 1.0 / np.sqrt(np.pi))))


# --------------------------------------------------------------------- mixture CDF
def mixture_cdf(x, pi, mu, sigma):
    """F(x) for a Gaussian mixture, evaluated row-wise. x: [N] or scalar."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 0:
        x = np.full(len(pi), float(x))
    return (pi * _norm.cdf((x[:, None] - mu) / sigma)).sum(-1)


def _mixture_quantile(q, pi, mu, sigma, iters=60):
    """Vectorised bisection for the q-quantile of each row's mixture. Width only."""
    lo = (mu - 8 * sigma).min(-1)
    hi = (mu + 8 * sigma).max(-1)
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        go_up = mixture_cdf(mid, pi, mu, sigma) < q
        lo = np.where(go_up, mid, lo)
        hi = np.where(go_up, hi, mid)
    return 0.5 * (lo + hi)


def _pit_block(y, pit, out, zero_fraction):
    hist, _ = np.histogram(pit, bins=10, range=(0, 1))
    out["pit_hist_10"] = [int(v) for v in hist]
    out["pit_mean"] = float(pit.mean())
    n = len(pit)
    out["pit_ks"] = float(np.max(np.abs(np.sort(pit) - (np.arange(n) + 0.5) / n)))
    out["zero_fraction_observed"] = float(zero_fraction)
    out["pit_note"] = ("PIT cannot be uniform for any continuous predictive distribution "
                       "when a finite fraction of observations are exactly zero; read the "
                       "histogram against zero_fraction_observed.")
    for lvl in (0.50, 0.80, 0.90):
        a = 1 - lvl
        out[f"cov_{int(lvl*100)}"] = float(((pit >= a / 2) & (pit <= 1 - a / 2)).mean())
    return out


# ------------------------------------------------------------ distributional metrics
def distribution_metrics(y, pi, mu, sigma, widths=True):
    """Score a Gaussian-mixture predictive distribution against observations y.

    y: [N] the modelled quantity (rainfall itself, not a residual). pi, mu, sigma: [N, k].
    """
    pi = pi / pi.sum(-1, keepdims=True)
    logpi = np.log(np.clip(pi, 1e-300, None))
    z = (y[:, None] - mu) / sigma
    logp = -0.5 * z ** 2 - np.log(sigma) - 0.5 * math.log(2 * math.pi)
    out = dict(nll=float(-logsumexp(logpi + logp, axis=-1).mean()),
               crps=crps_gmm(y, pi, mu, sigma))

    pit = np.clip(mixture_cdf(y, pi, mu, sigma), 0.0, 1.0)
    _pit_block(y, pit, out, float((y <= 0).mean()))

    if widths:
        for lvl in (0.50, 0.80, 0.90):
            a = 1 - lvl
            lo = _mixture_quantile(a / 2, pi, mu, sigma)
            hi = _mixture_quantile(1 - a / 2, pi, mu, sigma)
            out[f"width_{int(lvl*100)}_mm"] = float(np.mean(hi - lo))

    out["sharpness_mm"] = float(np.mean((pi * sigma).sum(-1)))
    out["mean_sigma_mm"] = out["sharpness_mm"]
    # honest misspecification diagnostic: probability mass below zero rainfall
    out["mass_below_zero"] = float(np.mean(mixture_cdf(np.zeros(len(y)), pi, mu, sigma)))

    for th in (10.0, 25.0, 50.0):
        p = 1.0 - mixture_cdf(np.full(len(y), th), pi, mu, sigma)
        obs = (y > th).astype(float)
        out[f"p_gt_{int(th)}mm"] = dict(
            predicted_mean=float(p.mean()),
            observed_freq=float(obs.mean()),
            brier=float(((p - obs) ** 2).mean()),
            reliability_bins=_reliability(p, obs))
    return out


def _reliability(p, obs, nbins=5):
    """Predicted-probability vs observed-frequency table. Real counts, no smoothing."""
    edges = np.linspace(0, 1, nbins + 1)
    b = np.clip(np.digitize(p, edges) - 1, 0, nbins - 1)
    rows = []
    for j in range(nbins):
        m = b == j
        if m.sum() == 0:
            continue
        rows.append(dict(bin=[round(float(edges[j]), 2), round(float(edges[j + 1]), 2)],
                         n=int(m.sum()),
                         predicted=round(float(p[m].mean()), 5),
                         observed=round(float(obs[m].mean()), 5)))
    return rows


def distribution_metrics_gaussian(y, fc, s):
    """Score a single-Gaussian predictive: mean = cell forecast fc, scale = s.

    Wrapped as a 1-component mixture so it is scored by EXACTLY the same code path as the
    MDN -- no separate formula that could quietly advantage either model.
    """
    pi = np.ones((len(y), 1))
    return distribution_metrics(y, pi, fc[:, None].astype(np.float64),
                                np.asarray(s, dtype=np.float64)[:, None])

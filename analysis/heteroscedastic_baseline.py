"""Does the forecast carry distributional information BEYOND rainfall intensity itself?

Run: py analysis/heteroscedastic_baseline.py

THE QUESTION
------------
The previous probe found within-cell spread rising 2.39 -> 21.64 mm across forecast
intensity bins, +0.278 nats/obs held out against a CONSTANT sigma.  That is a weak
baseline.  Rainfall is non-negative and right-skewed, so its variance rises with its mean
almost mechanically; a constant-sigma comparison gives that away for free.

So the real question, and the only one that justifies an MDN:

    does sigma = f(P, forecast state) beat sigma = f(P) on HELD-OUT data?

WHAT IS FITTED, AND WHY THAT IS NOT THE PROHIBITED MODEL CLASS
---------------------------------------------------------------
A log-linear heteroscedastic scale model, log sigma = X beta, with 2 to 6 parameters,
fitted by exact Newton iteration on the Gaussian negative log-likelihood.  This is the
baseline the brief asks for.  It is NOT a GAT, MDN, tree ensemble, CNN or transformer, and
there is no hyperparameter search: the link, the feature transform and the optimiser are
fixed in advance and every parameter is estimated inside the training fold.

The mean is not modelled at all, because it does not need to be: within any cell-day
sum(w) = 0 by construction, so E[w] = 0 exactly.  The entire question is about scale.

FEATURES — all derived from ALREADY-VERIFIED forecast data, nothing downloaded
------------------------------------------------------------------------------
The verified ECMWF slice holds tp only, and the NCEP file in this repository is REANALYSIS,
which project rules exclude as an operational forecast input.  So no extra atmospheric
variable is available or invented.  What IS available is genuine forecast STATE, computed
from the verified cubes themselves, and each one is strictly causal:

  P          forecast rainfall at the cell (the baseline predictor)
  spatial    SD of the forecast field over the 3x3 neighbourhood of the cell.  Says whether
             the cell sits on a sharp gradient (front, orographic edge) or in a uniform
             field.  Same run, same issue time.
  vintage    SD across the vintages of the SAME valid day that were already available at
             issue time: run R at lead 1, run R-1 at lead 2, ... run R-6 at lead 7.  Every
             one of those runs was issued at or before R, so this is causal.  It is a
             poor-man's ensemble spread, and ensemble spread is the classical predictor of
             forecast uncertainty.
  crossmodel |GFS - ECMWF| for the same cell and valid day, both 00 UTC runs of the same
             date.  Multi-model disagreement, also classical, also causal.
  tendency   |forecast(T+1) - forecast(T)| from the SAME run.  Says whether the system is
             changing fast.  Causal: it is that run's own later lead.

NO station, Panchayat, block or district identifier is used, and no terrain.
"""
import datetime as dt
import json
import os
import sys

import numpy as np
from scipy.stats import norm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from error_decomposition_2025 import load, join, SPLIT, group_mean   # noqa: E402

ECMWF = "data/sih26074/ecmwf/jjas2025_cum_lead{lead}.npz"
LEADS = [1, 2, 3, 4, 5, 6, 7]
SEED = 20260908


# ----------------------------------------------------------------- scale model
def fit_logsigma(X, w, iters=60, tol=1e-11):
    """MLE for log sigma = X beta under w ~ N(0, sigma^2), by exact Newton iteration.

    NLL (dropping constants) = sum_i [ x_i b  +  0.5 w_i^2 exp(-2 x_i b) ]
      gradient  = X' (1 - w^2 exp(-2Xb))
      Hessian   = X' diag(2 w^2 exp(-2Xb)) X          -- positive definite, so Newton is
                                                         globally well behaved here
    """
    b = np.zeros(X.shape[1])
    b[0] = np.log(max(np.sqrt((w ** 2).mean()), 1e-6))
    w2 = w ** 2
    for _ in range(iters):
        r = w2 * np.exp(-2 * (X @ b))
        g = X.T @ (1.0 - r)
        H = X.T @ (X * (2.0 * r)[:, None])
        step = np.linalg.solve(H + 1e-9 * np.eye(X.shape[1]), g)
        b -= step
        if np.max(np.abs(step)) < tol:
            break
    return b


def gaussian_nll(w, s):
    return float(np.mean(0.5 * np.log(2 * np.pi * s ** 2) + 0.5 * (w / s) ** 2))


def crps_gaussian(w, s):
    """CRPS of N(0, s^2) against observation w. Closed form."""
    z = w / s
    return float(np.mean(s * (z * (2 * norm.cdf(z) - 1) + 2 * norm.pdf(z)
                              - 1.0 / np.sqrt(np.pi))))


def evaluate(w, s, label):
    """Held-out scoring. Every quantity is computed on the test half only."""
    z = w / s
    out = dict(label=label, n=int(len(w)),
               nll=round(gaussian_nll(w, s), 6),
               crps=round(crps_gaussian(w, s), 6),
               mean_sigma_mm=round(float(s.mean()), 4),
               sigma_min_mm=round(float(s.min()), 4),
               sigma_max_mm=round(float(s.max()), 4))
    for lvl in (0.50, 0.80, 0.90):
        q = norm.ppf(0.5 + lvl / 2)
        out[f"coverage_{int(lvl*100)}"] = round(float((np.abs(z) <= q).mean()), 5)
        out[f"width_{int(lvl*100)}_mm"] = round(float((2 * q * s).mean()), 4)
    # PIT: should be Uniform(0,1) if the predictive distribution is right
    pit = norm.cdf(z)
    hist, _ = np.histogram(pit, bins=10, range=(0, 1))
    out["pit_hist_10"] = [int(x) for x in hist]
    out["pit_mean"] = round(float(pit.mean()), 5)
    out["pit_ks"] = round(float(np.max(np.abs(np.sort(pit)
                                              - (np.arange(len(pit)) + 0.5) / len(pit)))), 5)
    # variance recovery: regress w^2 on sigma^2; slope 1 = correctly scaled
    v = s ** 2
    A = np.column_stack([np.ones_like(v), v])
    coef, *_ = np.linalg.lstsq(A, w ** 2, rcond=None)
    ss = float(((w ** 2 - (w ** 2).mean()) ** 2).sum())
    out["variance_calibration_slope"] = round(float(coef[1]), 5)
    out["variance_calibration_intercept"] = round(float(coef[0]), 5)
    out["variance_recovery_r2"] = round(
        float(1 - ((w ** 2 - (A @ coef)) ** 2).sum() / ss), 6)
    out["r2_sigma2_vs_w2_direct"] = round(
        float(1 - ((w ** 2 - v) ** 2).sum() / ss), 6)
    return out


# ------------------------------------------------------------------- features
def build_features():
    """Assemble the join and every causal forecast-state predictor. Read-only."""
    daily_g, runs, lat, lon, o, s_i, s_date, s_rain, gi, gj = load()

    cum = {L: np.load(ECMWF.format(lead=L), allow_pickle=False)["cum_precip_mm"]
           .astype(np.float64) for L in LEADS}
    z1 = np.load(ECMWF.format(lead=1), allow_pickle=False)
    assert np.array_equal(z1["lat"], lat) and np.array_equal(z1["lon"], lon), \
        "ECMWF and GFS cubes are not on the same axes"
    assert [dt.date.fromisoformat(str(s)) for s in z1["run_date"]] == runs, \
        "ECMWF and GFS run dates differ"

    # daily[L] = cum[L] - cum[L-1]  (per run)
    e_daily = {1: cum[1]}
    for L in LEADS[1:]:
        e_daily[L] = cum[L] - cum[L - 1]

    J = join(daily_g, runs, 1, 1, s_i, s_date, s_rain, gi, gj)
    k, ci, cj = J["k"], J["ci"], J["cj"]

    P = e_daily[1][k, ci, cj]                                   # ECMWF lead-1 rainfall
    gfs = daily_g[k, 0, ci, cj]                                 # GFS lead-1, same day

    # --- spatial: SD of the forecast field over the 3x3 neighbourhood ----------
    F = e_daily[1]
    pad = np.pad(F, ((0, 0), (1, 1), (1, 1)), mode="edge")
    stack = np.stack([pad[:, a:a + F.shape[1], b:b + F.shape[2]]
                      for a in range(3) for b in range(3)], axis=0)
    spatial_sd = stack.std(axis=0)[k, ci, cj]

    # --- vintage: SD across vintages of the SAME valid day already issued ------
    # run R at lead 1, run R-1 at lead 2, ... run R-6 at lead 7 all target the same day,
    # and every one of those runs was issued at or before R.  Strictly causal.
    vint = np.full((len(k), len(LEADS)), np.nan)
    for idx, L in enumerate(LEADS):
        kk = k - (L - 1)
        ok = kk >= 0
        vint[ok, idx] = e_daily[L][kk[ok], ci[ok], cj[ok]]
    n_vint = np.isfinite(vint).sum(1)
    vintage_sd = np.where(n_vint >= 2, np.nanstd(vint, axis=1), np.nan)

    # --- cross-model disagreement, both 00 UTC runs of the same date ----------
    crossmodel = np.abs(gfs - P)

    # --- tendency: |forecast(T+1) - forecast(T)| from the SAME run ------------
    tendency = np.abs(e_daily[2][k, ci, cj] - P)

    cellday = np.array([f"{a}_{b}|{d}" for a, b, d in zip(ci, cj, J["date"])])
    ybar, _, _ = group_mean(J["obs"], cellday)
    w = J["obs"] - ybar

    keep = np.isfinite(vintage_sd)
    d = dict(w=w[keep], P=P[keep], spatial=spatial_sd[keep],
             vintage=vintage_sd[keep], crossmodel=crossmodel[keep],
             tendency=tendency[keep], n_vintages=n_vint[keep],
             date=J["date"][keep], ci=ci[keep], cj=cj[keep],
             cellday=cellday[keep])
    d["train"] = np.array([x < SPLIT for x in d["date"]])
    return d, int((~keep).sum())


def design(d, cols, idx):
    """log1p transform keeps every predictor on a comparable, non-negative scale and stops
    a single extreme rainfall day dominating the fit. Intercept first."""
    X = [np.ones(int(idx.sum()))]
    for c in cols:
        X.append(np.log1p(np.maximum(d[c][idx], 0.0)))
    return np.column_stack(X)


def run_model(d, cols, label):
    tr, te = d["train"], ~d["train"]
    b = fit_logsigma(design(d, cols, tr), d["w"][tr])          # TRAIN FOLD ONLY
    s_te = np.exp(design(d, cols, te) @ b)
    r = evaluate(d["w"][te], s_te, label)
    r["features"] = list(cols)
    r["coefficients"] = {n: round(float(v), 6)
                         for n, v in zip(["intercept"] + list(cols), b)}
    return r, b, s_te


def main():
    rng = np.random.default_rng(SEED)
    d, dropped = build_features()
    tr, te = d["train"], ~d["train"]
    print(f"station-days {len(d['w'])}  (dropped {dropped} lacking >=2 causal vintages)")
    print(f"train {tr.sum()}  test {te.sum()}   split {SPLIT}")

    results = {}

    # ---- MODEL A: constant sigma, estimated on the training fold -------------
    s_const = np.sqrt((d["w"][tr] ** 2).mean())
    results["A_constant"] = evaluate(d["w"][te], np.full(int(te.sum()), s_const),
                                     "A: constant sigma")
    results["A_constant"]["features"] = []

    # ---- MODEL B: sigma = f(P) ----------------------------------------------
    results["B_intensity"], _, s_B = run_model(d, ["P"], "B: sigma = f(P), log-linear")

    # ---- MODEL B2: empirical binned sigma vs P, edges from the train fold ----
    edges = np.unique(np.quantile(d["P"][tr], np.linspace(0, 1, 11)))
    edges[0], edges[-1] = -np.inf, np.inf
    btr = np.clip(np.digitize(d["P"][tr], edges) - 1, 0, len(edges) - 2)
    bte = np.clip(np.digitize(d["P"][te], edges) - 1, 0, len(edges) - 2)
    sig_bin = np.array([np.sqrt((d["w"][tr][btr == j] ** 2).mean())
                        if (btr == j).sum() >= 30 else np.nan
                        for j in range(len(edges) - 1)])
    fill = np.isnan(sig_bin)
    sig_bin[fill] = s_const
    results["B2_binned"] = evaluate(d["w"][te], sig_bin[bte], "B2: binned sigma(P)")
    results["B2_binned"]["features"] = ["P (10 quantile bins)"]

    # ---- MODEL C: sigma = f(P, forecast state) ------------------------------
    DYN = ["spatial", "vintage", "crossmodel", "tendency"]
    results["C_dynamic"], _, s_C = run_model(d, ["P"] + DYN,
                                             "C: sigma = f(P, forecast state)")

    # each dynamic feature alone, on top of P
    for f in DYN:
        results[f"C_{f}_only"], _, _ = run_model(d, ["P", f], f"C: sigma = f(P, {f})")

    # ---- PERMUTATION CONTROL -------------------------------------------------
    # Shuffle the dynamic features ACROSS CELLS WITHIN THE SAME DAY, so the marginal
    # distribution, the day, P, the target and the split are all preserved and only the
    # spatial correspondence between feature and outcome is destroyed.
    print("\npermutation control (20 shuffles, within-day across cells)...")
    perm_nll, perm_crps = [], []
    day_key = np.array([x.toordinal() for x in d["date"]])
    for _ in range(20):
        dp = dict(d)
        for f in DYN:
            v = d[f].copy()
            for day in np.unique(day_key):
                m = day_key == day
                v[m] = rng.permutation(v[m])
            dp[f] = v
        r, _, _ = run_model(dp, ["P"] + DYN, "permuted")
        perm_nll.append(r["nll"])
        perm_crps.append(r["crps"])
    results["C_permuted"] = dict(
        label="C with dynamic features permuted across cells within each day",
        n_permutations=20,
        nll_mean=round(float(np.mean(perm_nll)), 6),
        nll_sd=round(float(np.std(perm_nll)), 6),
        nll_min=round(float(np.min(perm_nll)), 6),
        crps_mean=round(float(np.mean(perm_crps)), 6),
        note="if the real model's advantage over B is not clearly outside this spread, "
             "the dynamic features carry no genuine spatial information")

    # ---- report --------------------------------------------------------------
    A, B, B2, C = (results["A_constant"], results["B_intensity"],
                   results["B2_binned"], results["C_dynamic"])
    print(f"\n{'model':<34} {'NLL':>10} {'CRPS':>9} {'cov50':>7} {'cov80':>7} "
          f"{'cov90':>7} {'width90':>8}")
    for kk in ["A_constant", "B_intensity", "B2_binned", "C_dynamic"] + \
              [f"C_{f}_only" for f in DYN]:
        r = results[kk]
        print(f"{r['label']:<34} {r['nll']:10.6f} {r['crps']:9.5f} "
              f"{r['coverage_50']:7.4f} {r['coverage_80']:7.4f} "
              f"{r['coverage_90']:7.4f} {r['width_90_mm']:8.3f}")
    p = results["C_permuted"]
    print(f"{'C permuted (mean of 20)':<34} {p['nll_mean']:10.6f} {p['crps_mean']:9.5f}")

    print(f"\nheld-out NLL gains (positive = better):")
    print(f"  B  over A   {A['nll'] - B['nll']:+.6f} nats/obs   <- the easy win")
    print(f"  C  over B   {B['nll'] - C['nll']:+.6f} nats/obs   <- THE DECISIVE NUMBER")
    print(f"  B2 over B   {B['nll'] - B2['nll']:+.6f} nats/obs   (does the parametric "
          f"form lose anything?)")
    print(f"  C  over permuted C   {p['nll_mean'] - C['nll']:+.6f} nats/obs")

    out = dict(
        generated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        script="analysis/heteroscedastic_baseline.py",
        question="Does the forecast carry transferable distributional information beyond "
                 "the forecast rainfall amount itself?",
        models_prohibited_and_not_used=["GAT", "MDN", "Ridge", "XGBoost", "Random Forest",
                                        "CNN", "Transformer"],
        hyperparameter_search=False,
        model_fitted="log-linear heteroscedastic scale model, 2-6 parameters, exact "
                     "Newton MLE, all parameters estimated inside the training fold",
        target="w = y_i - ybar_(cell,day); E[w] = 0 exactly by construction, so only the "
               "scale is modelled",
        forecast_source="ECMWF IFS 0.25 deg lead 1, JJAS 2025 (verified, read-only)",
        features_documented={
            "P": "ECMWF lead-1 forecast rainfall at the cell",
            "spatial": "SD of the forecast field over the 3x3 neighbourhood, same run",
            "vintage": "SD across vintages of the same valid day already issued at run "
                       "time (run R lead 1 ... run R-6 lead 7) — causal ensemble proxy",
            "crossmodel": "|GFS - ECMWF| for the same cell and valid day, both 00 UTC",
            "tendency": "|forecast(T+1) - forecast(T)| from the same run"},
        identifiers_used_as_features=[],
        terrain_used=False,
        reanalysis_used=False,
        data_downloaded_this_task=False,
        split=dict(split_date=SPLIT.isoformat(), train="Jun-Jul 2025",
                   test="Aug-Sep 2025", n_train=int(tr.sum()), n_test=int(te.sum()),
                   dropped_for_insufficient_causal_vintages=dropped),
        constant_sigma_train_mm=round(float(s_const), 4),
        results=results,
        gains=dict(
            B_over_A_nll=round(A["nll"] - B["nll"], 6),
            C_over_B_nll=round(B["nll"] - C["nll"], 6),
            B2_over_B_nll=round(B["nll"] - B2["nll"], 6),
            C_over_permutedC_nll=round(p["nll_mean"] - C["nll"], 6),
            B_over_A_crps=round(A["crps"] - B["crps"], 6),
            C_over_B_crps=round(B["crps"] - C["crps"], 6)),
    )
    with open("analysis/heteroscedastic_baseline.json", "w") as fh:
        json.dump(out, fh, indent=1)
    print("\nwrote analysis/heteroscedastic_baseline.json")


if __name__ == "__main__":
    main()

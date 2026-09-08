"""Is the WITHIN-CELL SPREAD forecast-state dependent?  (Hypothesis B, cheapest decisive test)

Run: py analysis/dynamic_predictor_probe.py

NO MODEL IS TRAINED.  No GAT, no MDN, no Ridge, no tree, no network, no hyperparameter
search.  What is computed is a binned conditional moment, evaluated out of sample -- the
same class of diagnostic as the pre-registered R_oos, and used the same way: to BOUND how
much information exists, never to predict rainfall.

WHY THIS QUESTION AND NOT ANOTHER ATMOSPHERIC FEATURE SEARCH
------------------------------------------------------------
The GFS and ECMWF decompositions both showed that the within-cell deviation

    w = y_i - ybar_(c,t)

has mean zero within every cell-day by construction, and that its persistent per-station
part does not transfer across the season (interleaved correlation 0.897, but seasonal
correlation 0.641 with the offset amplitude collapsing 4.503 -> 2.467 mm/day).  Searching
for yet more static predictors of the SIGN of w repeats an experiment that has already
failed twice.

But a distribution has more than a mean.  A 3-component MDN predicts a full predictive
density; its sigma head does not need to know WHERE inside a cell the rain fell in order to
be useful -- it needs to know HOW MUCH the rain varies inside that cell today.  Those are
different questions, and only the second is tested here:

    Q: does E[w^2 | forecast state] vary materially with the forecast, and does that
       relationship TRANSFER out of sample?

A "yes" would mean the planned architecture has a legitimate job (sharper, better
calibrated uncertainty at Panchayat scale) even though point-value downscaling failed.
A "no" would mean the within-cell branch carries no usable information of any kind.

Scoring is by Gaussian negative log-likelihood against a constant-sigma baseline, because
that is the quantity an MDN actually optimises.  Bins are formed on the TRAINING half only
and applied unchanged to the held-out half.
"""
import datetime as dt
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from error_decomposition_2025 import load, join, SPLIT, group_mean   # noqa: E402

ECMWF_CUBE = "data/sih26074/ecmwf/jjas2025_cum_lead{lead}.npz"
N_BINS = 10


def ecmwf_lead1_daily():
    """ECMWF lead-1 daily rainfall on the shared IMD axes.  Read-only; nothing is modified."""
    z1 = np.load(ECMWF_CUBE.format(lead=1), allow_pickle=False)
    # lead 1 cumulative 0->24 h IS the first day's rainfall; no differencing needed.
    return z1["cum_precip_mm"].astype(np.float64), z1["lat"], z1["lon"], \
        [dt.date.fromisoformat(str(s)) for s in z1["run_date"]]


def nll(w, sigma):
    """Gaussian negative log-likelihood of w under N(0, sigma^2), per observation."""
    return float(np.mean(0.5 * np.log(2 * np.pi * sigma ** 2) + 0.5 * (w / sigma) ** 2))


def main():
    daily, runs, lat, lon, o, s_i, s_date, s_rain, gi, gj = load()

    ecum, elat, elon, eruns = ecmwf_lead1_daily()
    assert np.array_equal(elat, lat) and np.array_equal(elon, lon), \
        "ECMWF and GFS cubes are not on the same axes"
    assert eruns == runs, "ECMWF and GFS run dates differ"

    J = join(daily, runs, 1, 1, s_i, s_date, s_rain, gi, gj)
    # replace the GFS forecast with the ECMWF one for the SAME station-days
    fc = ecum[J["k"], J["ci"], J["cj"]]

    cellday = np.array([f"{a}_{b}|{d}" for a, b, d in zip(J["ci"], J["cj"], J["date"])])
    ybar, _, _ = group_mean(J["obs"], cellday)
    w = J["obs"] - ybar

    tr = np.array([d < SPLIT for d in J["date"]])
    te = ~tr

    # ---- bin edges from the TRAINING half only --------------------------------
    edges = np.unique(np.quantile(fc[tr], np.linspace(0, 1, N_BINS + 1)))
    edges[0], edges[-1] = -np.inf, np.inf
    b_tr = np.clip(np.digitize(fc[tr], edges) - 1, 0, len(edges) - 2)
    b_te = np.clip(np.digitize(fc[te], edges) - 1, 0, len(edges) - 2)

    nb = len(edges) - 1
    sig = np.full(nb, np.nan)
    rows = []
    for k in range(nb):
        m = b_tr == k
        if m.sum() < 30:
            continue
        sig[k] = np.sqrt((w[tr][m] ** 2).mean())
        mte = b_te == k
        rows.append(dict(
            bin=k,
            forecast_lo_mm=None if k == 0 else round(float(edges[k]), 3),
            forecast_hi_mm=None if k == nb - 1 else round(float(edges[k + 1]), 3),
            n_train=int(m.sum()), n_test=int(mte.sum()),
            mean_forecast_train_mm=round(float(fc[tr][m].mean()), 3),
            within_sd_train_mm=round(float(sig[k]), 3),
            within_sd_test_mm=(round(float(np.sqrt((w[te][mte] ** 2).mean())), 3)
                               if mte.sum() >= 30 else None),
            mean_abs_w_train_mm=round(float(np.abs(w[tr][m]).mean()), 3)))

    # ---- out-of-sample scoring -------------------------------------------------
    ok = np.isfinite(sig[b_te])
    w_te = w[te][ok]
    s_state = sig[b_te][ok]
    s_const = np.sqrt((w[tr] ** 2).mean())          # constant sigma, training half only

    nll_const = nll(w_te, np.full_like(w_te, s_const))
    nll_state = nll(w_te, s_state)

    # a spread ratio is only meaningful if the bins actually differ
    sd_lo = float(np.nanmin(sig)), float(np.nanmax(sig))

    out = dict(
        generated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        script="analysis/dynamic_predictor_probe.py",
        model_trained=False,
        question="Does the within-cell SPREAD depend on the forecast state, out of sample?",
        forecast_source="ECMWF IFS 0.25 deg, lead 1, JJAS 2025 (read-only)",
        split=dict(train="Jun-Jul 2025", test="Aug-Sep 2025",
                   split_date=SPLIT.isoformat(),
                   n_train=int(tr.sum()), n_test=int(te.sum()),
                   n_test_scored=int(ok.sum())),
        n_bins=N_BINS,
        bins=rows,
        constant_sigma_mm=round(float(s_const), 4),
        state_sigma_range_mm=[round(sd_lo[0], 4), round(sd_lo[1], 4)],
        state_sigma_ratio_max_over_min=round(sd_lo[1] / sd_lo[0], 4),
        nll_constant_sigma=round(nll_const, 6),
        nll_state_dependent_sigma=round(nll_state, 6),
        nll_improvement=round(nll_const - nll_state, 6),
        nll_improvement_note="positive means the forecast-conditioned spread is genuinely "
                             "better calibrated on held-out data; this is a spread result "
                             "only and says nothing about predicting the sign of w",
        variance_explained_in_w_squared=None,
    )

    # How much of the within-cell MSE does a state-dependent spread ACCOUNT for?
    # (not remove -- a spread model cannot reduce squared error of a zero-mean quantity)
    ss_tot = float(((w_te ** 2 - (w_te ** 2).mean()) ** 2).mean())
    ss_res = float(((w_te ** 2 - s_state ** 2) ** 2).mean())
    out["variance_explained_in_w_squared"] = round(1 - ss_res / ss_tot, 6)

    print(f"scored {ok.sum()} held-out station-days")
    print(f"{'bin':>4} {'meanfc':>8} {'sd_train':>9} {'sd_test':>9} {'n_test':>7}")
    for r in rows:
        st = r["within_sd_test_mm"]
        print(f"{r['bin']:4d} {r['mean_forecast_train_mm']:8.2f} "
              f"{r['within_sd_train_mm']:9.3f} "
              f"{(st if st is not None else float('nan')):9.3f} {r['n_test']:7d}")
    print(f"\nconstant sigma            {s_const:.4f} mm")
    print(f"state-dependent sigma     {sd_lo[0]:.4f} .. {sd_lo[1]:.4f} mm  "
          f"(ratio {sd_lo[1]/sd_lo[0]:.2f}x)")
    print(f"NLL constant  {nll_const:.6f}")
    print(f"NLL state     {nll_state:.6f}")
    print(f"NLL improvement (positive = better)  {nll_const - nll_state:+.6f} nats/obs")
    print(f"R^2 of state sigma^2 against w^2     {out['variance_explained_in_w_squared']:+.6f}")

    with open("analysis/dynamic_predictor_probe.json", "w") as fh:
        json.dump(out, fh, indent=1)
    print("\nwrote analysis/dynamic_predictor_probe.json")


if __name__ == "__main__":
    main()

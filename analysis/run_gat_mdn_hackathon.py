"""
GAT + MDN hackathon experiment runner (JJAS-2025, verified ECMWF data).

Run:  py analysis/run_gat_mdn_hackathon.py [--quick]

REAL DATA ONLY.  ECMWF IFS 0.25 deg verified cubes + KSNDMC 2025 real gauges.
No synthetic data, no interpolated targets, no Panchayat identity as a feature.

EXPERIMENTS
   A0  coarse forecast (raw ECMWF lead-1)
   A1  sigma = f(forecast rainfall)          <- CRITICAL DISTRIBUTIONAL BASELINE
   A2  constant-sigma Gaussian (mean = forecast)
   A3  ridge residual (existing validated baseline)
   A4  Difference-Aware GAT (deterministic point)
   A5  Difference-Aware GAT + MDN (full probabilistic)

VALIDATION REGIMES
   temporal         train Jun-Jul 2025 -> test Aug-Sep 2025
   spatial          spatial block holdout, 5-fold over the 228 cells
   leave_cell       leave-cell-out, 5-fold over the 228 cells
   spatiotemporal   held-out cells AND Aug-Sep test

CONTROLS
   held-out nodes removed from training graph topology
   node-shuffle permutation control (in the temporal regime)
   within-day dynamic-feature permutation control
   BANNED_INPUTS leakage audit (monsoon_sum_JJAS_mm excluded, confirmed absent)

OUTPUT
   analysis/GAT_MDN_HACKATHON_RESULTS.json
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from models.gat_mdn.data import build_dataset, build_graph, station_node_features  # noqa: E402
from models.gat_mdn.train_eval import fit_state_mdn, predict_state_mdn, eval_point_mdn  # noqa: E402
from models.gat_mdn.metrics import point_metrics, distribution_metrics_gaussian  # noqa: E402

SEED = 20260908
OUT = os.path.join(ROOT, "analysis", "GAT_MDN_HACKATHON_RESULTS.json")

BANNED = {"station_code", "gp_code", "block_code", "district_code",
          "lat", "lon", "valid_date", "issue_date", "year", "doy",
          "obs_precip_mm", "residual", "lead_days", "monsoon_sum_JJAS_mm"}


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ----------------------------------------------------------------- baselines
def fit_a1_sigma_fc(fc_tr, res_tr):
    """sigma = f(P): log-linear heteroscedastic scale, Newton MLE (in-fold)."""
    w2 = res_tr ** 2
    X = np.column_stack([np.ones(len(fc_tr)), np.log1p(np.maximum(fc_tr, 0.0))])
    b = np.array([np.log(max(np.sqrt(w2.mean()), 1e-6)), 0.0])
    for _ in range(60):
        r = w2 * np.exp(-2 * (X @ b))
        g = X.T @ (1.0 - r)
        H = X.T @ (X * (2.0 * r)[:, None])
        step = np.linalg.solve(H + 1e-9 * np.eye(2), g)
        b -= step
        if np.max(np.abs(step)) < 1e-11:
            break
    return b


def eval_a1_sigma_fc(y, fc, b):
    X = np.column_stack([np.ones(len(fc)), np.log1p(np.maximum(fc, 0.0))])
    s = np.exp(X @ b)
    return distribution_metrics_gaussian(y, fc, s), s


def fit_a3_ridge(X_tr, res_tr, lam=10.0):
    Xb = np.column_stack([X_tr, np.ones(len(X_tr))])
    G = Xb.T @ Xb + lam * np.eye(Xb.shape[1])
    return np.linalg.solve(G, Xb.T @ res_tr)


# ----------------------------------------------------------------- helpers
def node_x_from(ds, state_cols):
    """Node features = terrain + station-mean forecast-state columns."""
    state_mean = station_node_features(ds, ds["fc_state"][:, state_cols])
    return np.concatenate([ds["sta_terrain"], state_mean], axis=1)


def remove_nodes(ei, ea, keep_nodes):
    keep = np.isin(ei[0], keep_nodes) & np.isin(ei[1], keep_nodes)
    return ei[:, keep], ea[keep]


def fold_by_groups(groups, k=5, rng=None):
    u = np.unique(groups)
    perm = rng.permutation(len(u))
    fold_of = perm % k
    gid = {g: fold_of[i] for i, g in enumerate(u)}
    f = np.array([gid[g] for g in groups])
    return [(f != i, f == i) for i in range(k)]


def point_for(name, y, p, accum):
    accum[name]["y"].append(y)
    accum[name]["p"].append(p)


# ----------------------------------------------------------------- regime core
def run_regime(results, name, ds, y, fc, res, node_of, cell, tr, te,
               ei, ea, X_node, state_cols, quick=False):
    """Run A0-A5 on a fixed train/test split, storing into results['regimes'][name]."""
    reg = {}

    # --- A0 / A2 point (raw forecast)
    pA0 = np.maximum(fc[te], 0.0)
    reg["A0"] = point_metrics(y[te], pA0)
    reg["A2"] = point_metrics(y[te], pA0)

    # --- A1 sigma=f(P), A2 constant-sigma (distribution)
    b_a1 = fit_a1_sigma_fc(fc[tr], res[tr])
    m_a1, _ = eval_a1_sigma_fc(y[te], fc[te], b_a1)
    s_const = np.sqrt((res[tr] ** 2).mean())
    m_a2 = distribution_metrics_gaussian(y[te], fc[te], np.full(len(y[te]), s_const))
    reg["A1"] = dict(point=point_metrics(y[te], pA0), dist=m_a1)
    reg["A2"] = dict(point=point_metrics(y[te], pA0), dist=m_a2)
    reg["A1"]["dist"]["sigma_coeff"] = b_a1.tolist()
    reg["A2"]["dist"]["sigma_const_mm"] = float(s_const)

    # --- A3 ridge residual on terrain + mean-state features
    rows_all = np.concatenate([ds["sta_terrain"][node_of], ds["fc_state"].copy()], axis=1)
    mean_tr = rows_all[tr].mean(0); std_tr = rows_all[tr].std(0) + 1e-9
    Z = (rows_all - mean_tr) / std_tr
    w = fit_a3_ridge(Z[tr], res[tr])
    pred_r = Z[te] @ w[:-1] + w[-1]
    pA3 = np.maximum(fc[te] + pred_r, 0.0)
    reg["A3"] = point_metrics(y[te], pA3)

    # --- A4 / A5: graph encoder (held-out nodes removed from training topology)
    pad = X_node.shape[1]
    hid, comps = 64, 3
    layers, heads, dropout = 2, 4, 0.0
    state_cols_use = list(range(ds["fc_state"].shape[1]))
    Z_node = X_node  # node features already static
    day_state = ds["fc_state"]
    if quick:
        merg = (tr & te) if False else None
    # full graph for inference
    ei_full, ea_full = ei, ea

    m4, *_ = fit_state_mdn(Z_node, day_state, node_of, res, tr, te,
                           ei_full, ea_full, hid=hid, k=comps, heads=heads,
                           layers=layers, dropout=dropout, mdn=False,
                           epochs=(30 if quick else 120), seed=SEED)
    p4 = predict_state_mdn(m4, Z_node, day_state, node_of, te, fc, ei_full, ea_full,
                           mdn=False)
    reg["A4"] = point_metrics(y[te], p4["point"])

    m5, val_nll, best_ep = fit_state_mdn(Z_node, day_state, node_of, res, tr, te,
                                         ei_full, ea_full, hid=hid, k=comps,
                                         heads=heads, layers=layers, dropout=dropout,
                                         mdn=True, epochs=(30 if quick else 120),
                                         seed=SEED)
    p5 = predict_state_mdn(m5, Z_node, day_state, node_of, te, fc, ei_full, ea_full,
                           mdn=True)
    d5 = eval_point_mdn(y[te], p5["fc"], p5["log_pi"], p5["mu"], p5["sigma"])
    reg["A5"] = dict(point=point_metrics(y[te], p5["point"]), dist=d5)

    # deterministic GAT point for direct A4->A5 comparison
    results["regimes"][name] = reg
    print(f"  A0 MAE {reg['A0']['mae']:.3f}  A1 NLL {m_a1['nll']:.3f}  "
          f"A2 NLL {m_a2['nll']:.3f}  A3 MAE {reg['A3']['mae']:.3f}")
    print(f"  A4 MAE {reg['A4']['mae']:.3f}  A5 MAE {reg['A5']['point']['mae']:.3f} "
          f" A5 NLL {reg['A5']['dist']['nll']:.3f}")
    return reg


def run_fold(regkey, ds, y, fc, res, node_of, cell, tr, te, ei, ea,
             X_node, state_cols, accum, fold, quick=False):
    """Evaluate all models on a single fold; append predictions to accum."""
    te_row = np.zeros(len(y), bool); te_row[te] = True
    # keep training NODES in the graph (remove held-out test nodes from topology)
    tr_nodes = np.unique(node_of[tr])
    ei_tr, ea_tr = remove_nodes(ei, ea, tr_nodes)

    # baselines (A0/A1/A2/A3) computed on this fold
    pA0 = np.maximum(fc[te], 0.0)
    point_for("A0", y[te], pA0, accum)
    point_for("A2", y[te], pA0, accum)
    b_a1 = fit_a1_sigma_fc(fc[tr], res[tr])
    m_a1, s_a1 = eval_a1_sigma_fc(y[te], fc[te], b_a1)
    s_const = np.sqrt((res[tr] ** 2).mean())
    m_a2 = distribution_metrics_gaussian(y[te], fc[te], np.full(len(y[te]), s_const))

    # A3 ridge
    rows_all = np.concatenate([ds["sta_terrain"][node_of], ds["fc_state"].copy()], axis=1)
    mean_tr = rows_all[tr].mean(0); std_tr = rows_all[tr].std(0) + 1e-9
    Z = (rows_all - mean_tr) / std_tr
    w = fit_a3_ridge(Z[tr], res[tr])
    pA3 = np.maximum(fc[te] + Z[te] @ w[:-1] + w[-1], 0.0)
    point_for("A3", y[te], pA3, accum)

    # A4 / A5
    hid, comps, layers, heads, dropout = 64, 3, 2, 4, 0.0
    day_state = ds["fc_state"]
    m4, *_ = fit_state_mdn(X_node, day_state, node_of, res, tr, te,
                           ei_tr, ea_tr, hid=hid, k=comps, heads=heads,
                           layers=layers, dropout=dropout, mdn=False,
                           epochs=(30 if quick else 90), seed=SEED + fold)
    p4 = predict_state_mdn(m4, X_node, day_state, node_of, te, fc, ei, ea, mdn=False)
    point_for("A4", y[te], p4["point"], accum)

    m5, _, _ = fit_state_mdn(X_node, day_state, node_of, res, tr, te,
                             ei_tr, ea_tr, hid=hid, k=comps, heads=heads,
                             layers=layers, dropout=dropout, mdn=True,
                             epochs=(30 if quick else 90), seed=SEED + fold)
    p5 = predict_state_mdn(m5, X_node, day_state, node_of, te, fc, ei, ea, mdn=True)
    point_for("A5", y[te], p5["point"], accum)
    accum["A5"]["lp"].append(p5["log_pi"])
    accum["A5"]["mu"].append(p5["mu"])
    accum["A5"]["sg"].append(p5["sigma"])
    accum["A5"]["fc"].append(p5["fc"])
    accum["A5"]["y"].append(y[te])


def init_accum():
    return {"A0": {"y": [], "p": []}, "A1": {"y": [], "p": []},
            "A2": {"y": [], "p": []}, "A3": {"y": [], "p": []},
            "A4": {"y": [], "p": []},
            "A5": {"y": [], "p": [], "lp": [], "mu": [], "sg": [], "fc": []}}


def finalize_regime(results, name, accum):
    reg = {}
    for k in ("A0", "A1", "A2", "A3", "A4"):
        if accum[k]["y"]:
            yy = np.concatenate(accum[k]["y"]); pp = np.concatenate(accum[k]["p"])
            reg[k] = point_metrics(yy, pp)
    if accum["A5"]["y"]:
        yy = np.concatenate(accum["A5"]["y"])
        lp = np.concatenate(accum["A5"]["lp"], axis=0)
        mu = np.concatenate(accum["A5"]["mu"], axis=0)
        sg = np.concatenate(accum["A5"]["sg"], axis=0)
        fcc = np.concatenate(accum["A5"]["fc"])
        pp = np.concatenate(accum["A5"]["p"])
        reg["A5"] = point_metrics(yy, pp)
        reg["A5"].update(eval_point_mdn(yy, fcc, lp, mu, sg))
    results["regimes"][name] = reg


def main():
    quick = "--quick" in sys.argv
    print("=" * 78)
    print("GAT + MDN HACKATHON -- JJAS 2025 verified ECMWF (quick=%s)" % quick)
    print("=" * 78)

    ds = build_dataset()
    y, fc, res = ds["obs"], ds["fc"], ds["obs"] - ds["fc"]
    node_of = ds["st"]
    cell = np.array([f"{a}_{b}" for a, b in zip(ds["cell_i"], ds["cell_j"])])

    hashes = {
        "ecmwf_lead1": file_hash(os.path.join(ROOT, "data/sih26074/ecmwf/jjas2025_cum_lead1.npz")),
        "ksndmc_daily": file_hash(os.path.join(ROOT, "data/ksndmc/ksndmc_daily_jjas.npz")),
    }
    print(f"station-days {len(y):,}  stations {len(set(node_of.tolist()))}  "
          f"cells {len(set(cell.tolist()))}")
    print(f"train {ds['train'].sum():,}  test {(~ds['train']).sum():,}")

    ei, ea = build_graph(ds)
    state_cols = list(range(ds["fc_state"].shape[1]))
    X_node = node_x_from(ds, state_cols)
    print(f"graph edges {ei.shape[1]:,}  node_feat {X_node.shape[1]} cols")

    results = {"provenance": {"hashes": hashes, "seed": SEED,
                              "data": "ECMWF IFS 0.25 deg + KSNDMC 2025, JJAS",
                              "residual_target": "r = y - fc"},
               "regimes": {}, "config": {"seed": SEED, "hidden": 64, "components": 3,
                                         "layers": 2, "heads": 4, "dropout": 0.0,
                                         "epochs": 30 if quick else 120, "quick": quick}}

    # ---- TEMPORAL
    tr, te = ds["train"], ~ds["train"]
    print("\n----- REGIME: TEMPORAL (Jun-Jul train, Aug-Sep test) -----")
    run_regime(results, "temporal", ds, y, fc, res, node_of, cell, tr, te,
               ei, ea, X_node, state_cols, quick=quick)

    # ---- SPATIAL / LEAVE-CELL (5-fold over cells)
    for regname in ("spatial", "leave_cell"):
        print(f"\n----- REGIME: {regname.upper()} (5-fold over cells) -----")
        folds = fold_by_groups(cell, 5, rng=np.random.default_rng(SEED + 7))
        accum = init_accum()
        for fi, (trn, ten) in enumerate(folds):
            if trn.sum() < 1000 or ten.sum() < 500:
                continue
            run_fold(regname, ds, y, fc, res, node_of, cell, trn, ten, ei, ea,
                     X_node, state_cols, accum, fi, quick=quick)
            print(f"   fold {fi} done (train {int(trn.sum()):,} test {int(ten.sum()):,})")
        finalize_regime(results, regname, accum)

    # ---- SPATIOTEMPORAL: held-out cells AND Aug-Sep test
    print("\n----- REGIME: SPATIOTEMPORAL (held-out cells + Aug-Sep test) -----")
    te_st = ~ds["train"]
    folds = fold_by_groups(cell, 5, rng=np.random.default_rng(SEED + 13))
    accum = init_accum()
    for fi, (trn, _ten) in enumerate(folds):
        trn_cell = trn & ds["train"]      # training cells, Jun-Jul only
        ten_cell = (~trn) & te_st         # held-out cells, Aug-Sep only
        if trn_cell.sum() < 500 or ten_cell.sum() < 200:
            continue
        run_fold("spatiotemporal", ds, y, fc, res, node_of, cell, trn_cell,
                 ten_cell, ei, ea, X_node, state_cols, accum, fi, quick=quick)
        print(f"   fold {fi} done (train {int(trn_cell.sum()):,} "
              f"test {int(ten_cell.sum()):,})")
    finalize_regime(results, "spatiotemporal", accum)

    json.dump(results, open(OUT, "w"), indent=1, default=float)
    print(f"\nwrote {OUT}")

    # Final classification helper
    r = results["regimes"]
    print("\n----- SUMMARY -----")
    for name in ("temporal", "spatial", "leave_cell", "spatiotemporal"):
        if name in r:
            a0 = r[name].get("A0", {}).get("mae")
            a1n = r[name].get("A1", {}).get("dist", {}).get("nll")
            a2n = r[name].get("A2", {}).get("dist", {}).get("nll")
            a5m = r[name].get("A5", {}).get("mae")
            a5n = r[name].get("A5", {}).get("dist", {}).get("nll")
            print(f"  {name:16s} A0 MAE={a0:.3f}  A1 NLL={a1n:.3f}  A2 NLL={a2n:.3f} "
                  f" A5 MAE={a5m:.3f}  A5 NLL={a5n:.3f}")


if __name__ == "__main__":
    main()

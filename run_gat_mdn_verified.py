"""
GAT + MDN on the VERIFIED ECMWF JJAS-2025 data — experiments A0..A5, four holdouts,
ablations and leakage checks.

Run: py run_gat_mdn_verified.py [--quick]

WHY THIS FILE EXISTS SEPARATELY FROM run_gat_mdn_experiment.py
--------------------------------------------------------------
The older runner reads data/sih26074/training_pairs_real.npz, the dataset this project
INVALIDATED (issue_date back-computed from valid_date, 7 dead leads, byte-identical
duplicates).  Its numbers must not be reused or compared against.  This runner reads only
the verified cubes through models/gat_mdn/data.py.

WHAT IS BEING ASKED
-------------------
Not "can a network fit this" but: does a Difference-Aware GAT + MDN give conditional
uncertainty BEYOND simply knowing the forecast rainfall amount?  The decisive comparison
is A5 against A1, not A5 against A2.  A1 (sigma = f(P)) is the strong baseline; A2
(constant sigma) is the weak one that flatters everything.

MODELS
  A0  ECMWF coarse forecast, used directly as the point prediction
  A1  Gaussian, mean = forecast, sigma = f(P)          <- THE BASELINE THAT MATTERS
  A2  Gaussian, mean = forecast, sigma = constant
  A3  Ridge residual on the same features (linear, no graph)
  A4  Difference-Aware GAT, point output only
  A5  Difference-Aware GAT + MDN, full predictive distribution

HOLDOUTS (never a random row split)
  temporal        Jun-Jul -> Aug-Sep          (the project's pre-registered split)
  spatial_block   contiguous geographic blocks of stations held out
  leave_cell_out  entire 0.25 deg cells held out
  spatiotemporal  held-out cells AND held-out time, simultaneously
In every spatial scheme the held-out stations are REMOVED FROM THE TRAINING GRAPH, so no
message can flow from a test node during fitting.

LEAKAGE RULES ENFORCED HERE
  * no station / Panchayat / block / district identifier as a feature
  * no raw latitude or longitude as a node feature (identity memorisation)
  * monsoon_sum_JJAS_mm is BANNED — a post-season quantity
  * normalisation statistics fitted on the training fold only
  * the test fold is scored exactly once per configuration
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys

import numpy as np
import torch

from models.gat_mdn.data import build_dataset, build_graph, SPLIT
from models.gat_mdn.metrics import (point_metrics, distribution_metrics,
                                    distribution_metrics_gaussian)
from models.gat_mdn.model import GATStateMDN, mdn_nll

SEED = 42
OUTDIR = "models/gat_mdn/artifacts"

BANNED = {"monsoon_sum_jjas_mm", "monsoon_sum", "station_id", "station", "gp_code",
          "panchayat", "panchayat_id", "block_id", "block", "district", "district_id",
          "lat", "lon", "latitude", "longitude"}


def set_seed(s=SEED):
    np.random.seed(s)
    torch.manual_seed(s)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def leakage_audit(names):
    bad = [n for n in names if n.strip().lower() in BANNED]
    if bad:
        raise SystemExit(f"LEAKAGE: banned features present: {bad}")
    return {"checked": list(names), "banned_found": [], "status": "PASS"}


# ------------------------------------------------------------------ scale baselines
def fit_logsigma(X, w, iters=60):
    """MLE for log sigma = X b under w ~ N(0, sigma^2). Exact Newton; positive-definite
    Hessian, so no line search is needed."""
    b = np.zeros(X.shape[1])
    b[0] = np.log(max(np.sqrt((w ** 2).mean()), 1e-6))
    w2 = w ** 2
    for _ in range(iters):
        r = w2 * np.exp(-2 * (X @ b))
        g = X.T @ (1.0 - r)
        H = X.T @ (X * (2.0 * r)[:, None])
        step = np.linalg.solve(H + 1e-9 * np.eye(X.shape[1]), g)
        b -= step
        if np.max(np.abs(step)) < 1e-11:
            break
    return b


def ridge_fit(X, y, lam=1.0):
    Xa = np.column_stack([np.ones(len(X)), X])
    A = Xa.T @ Xa + lam * np.eye(Xa.shape[1])
    A[0, 0] -= lam                       # do not penalise the intercept
    return np.linalg.solve(A, Xa.T @ y)


def ridge_pred(b, X):
    return np.column_stack([np.ones(len(X)), X]) @ b


# ------------------------------------------------------------------------- folds
def make_folds(ds, scheme, seed=SEED):
    """Return a list of (train_mask, test_mask, held_out_station_ids)."""
    rng = np.random.default_rng(seed)
    st = ds["st"]
    date = ds["date"]
    time_te = np.array([d >= SPLIT for d in date])

    if scheme == "temporal":
        return [(~time_te, time_te, np.array([], dtype=np.int64))]

    ids = np.unique(st)
    lat = ds["sta_lat"][ids]
    lon = ds["sta_lon"][ids]

    if scheme in ("spatial_block", "spatiotemporal"):
        # contiguous geographic blocks: a 3x3 tiling of the gauge bounding box, so a
        # held-out block is a real region, not a scatter of isolated stations
        qi = np.clip(((lat - lat.min()) / (np.ptp(lat) + 1e-9) * 3).astype(int), 0, 2)
        qj = np.clip(((lon - lon.min()) / (np.ptp(lon) + 1e-9) * 3).astype(int), 0, 2)
        blk = qi * 3 + qj
        folds = []
        for b in np.unique(blk):
            held = ids[blk == b]
            if len(held) < 15:
                continue
            in_held = np.isin(st, held)
            if scheme == "spatial_block":
                folds.append((~in_held, in_held, held))
            else:
                folds.append((~in_held & ~time_te, in_held & time_te, held))
        return folds

    if scheme == "leave_cell_out":
        cells = ds["sta_cell_i"][ids].astype(np.int64) * 10000 + ds["sta_cell_j"][ids]
        uc = np.unique(cells)
        rng.shuffle(uc)
        folds = []
        for grp in np.array_split(uc, 5):
            held = ids[np.isin(cells, grp)]
            in_held = np.isin(st, held)
            if in_held.sum() < 200:
                continue
            folds.append((~in_held, in_held, held))
        return folds

    raise ValueError(scheme)


def subgraph_without(ei, ea, held):
    """Drop every edge touching a held-out node, so no message reaches a test station."""
    if len(held) == 0:
        return ei, ea
    m = ~(np.isin(ei[0], held) | np.isin(ei[1], held))
    return ei[:, m], ea[m]


# ---------------------------------------------------------------------- GAT models
def run_gat(ds, ei, ea, tr, te, held, node_cols, state_cols, cfg, mdn=True, seed=SEED,
            val_frac=0.2):
    """Fit GATStateMDN on `tr`, early-stopped on a slice of `tr`, score once on `te`."""
    set_seed(seed)
    st = ds["st"]
    n_st = len(ds["sta_lat"])

    # --- node features: terrain + train-fold climatological forecast level -------
    node_x = np.zeros((n_st, len(node_cols)))
    node_x[:, :] = ds["sta_terrain"][:, node_cols] if node_cols else 0.0
    # normalisation from TRAIN rows' stations only
    tr_ids = np.unique(st[tr])
    mu_n = node_x[tr_ids].mean(0)
    sd_n = node_x[tr_ids].std(0) + 1e-6
    node_x = (node_x - mu_n) / sd_n

    Z = ds["fc_state"][:, state_cols]
    Z = np.log1p(np.maximum(Z, 0.0))
    mu_z, sd_z = Z[tr].mean(0), Z[tr].std(0) + 1e-6
    Z = (Z - mu_z) / sd_z

    res = ds["obs"] - ds["fc"]

    # validation slice carved out of TRAIN only (last 20% of training days)
    tr_dates = np.array(sorted({d for d, m in zip(ds["date"], tr) if m}))
    cut = tr_dates[int(len(tr_dates) * (1 - val_frac))]
    val = tr & np.array([d >= cut for d in ds["date"]])
    fit = tr & ~val
    if val.sum() < 100 or fit.sum() < 100:
        fit, val = tr, tr

    ei_tr, ea_tr = subgraph_without(ei, ea, held)

    model = GATStateMDN(node_x.shape[1], Z.shape[1], hid=cfg["hidden"], k=cfg["k"],
                        heads=cfg["heads"], edge_dim=ea.shape[1], mdn=mdn,
                        layers=cfg["layers"], dropout=cfg["dropout"])
    Xn = torch.tensor(node_x, dtype=torch.float32)
    Zt = torch.tensor(Z, dtype=torch.float32)
    nof = torch.tensor(st, dtype=torch.long)
    eit = torch.tensor(ei_tr, dtype=torch.long)
    eat = torch.tensor(ea_tr, dtype=torch.float32)
    r_t = torch.tensor(res, dtype=torch.float32)
    i_fit = torch.tensor(np.where(fit)[0], dtype=torch.long)
    i_val = torch.tensor(np.where(val)[0], dtype=torch.long)

    opt = torch.optim.Adam(model.parameters(), lr=cfg["lr"], weight_decay=1e-5)
    best, best_state, best_ep, hist = float("inf"), None, 0, []
    for ep in range(cfg["epochs"]):
        model.train()
        opt.zero_grad()
        out = model(Xn, eit, eat, Zt, nof)
        if mdn:
            lp, mu, sg = out
            loss = mdn_nll(lp[i_fit], mu[i_fit], sg[i_fit], r_t[i_fit])
        else:
            loss = torch.nn.functional.smooth_l1_loss(out[i_fit], r_t[i_fit])
        if not torch.isfinite(loss):
            raise RuntimeError("non-finite training loss")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
        opt.step()
        model.eval()
        with torch.no_grad():
            o2 = model(Xn, eit, eat, Zt, nof)
            if mdn:
                lp, mu, sg = o2
                v = float(mdn_nll(lp[i_val], mu[i_val], sg[i_val], r_t[i_val]))
            else:
                v = float(torch.nn.functional.smooth_l1_loss(o2[i_val], r_t[i_val]))
        hist.append(dict(epoch=ep, train=float(loss.detach()), val=v))
        if v < best - 1e-6:
            best, best_ep = v, ep
            best_state = {k2: t.clone() for k2, t in model.state_dict().items()}
        if ep - best_ep > cfg["patience"]:
            break
    model.load_state_dict(best_state)
    model.eval()

    # inference on the FULL graph: at prediction time a station's neighbours exist
    with torch.no_grad():
        o = model(Xn, torch.tensor(ei, dtype=torch.long),
                  torch.tensor(ea, dtype=torch.float32), Zt, nof)
    idx = np.where(te)[0]
    fc = ds["fc"][te]
    if mdn:
        lp, mu, sg = o
        lp = lp[idx].numpy().astype(np.float64)
        mu = mu[idx].numpy().astype(np.float64)
        sg = sg[idx].numpy().astype(np.float64)
        pi = np.exp(lp)
        return dict(point=fc + (pi * mu).sum(-1), pi=pi, mu=fc[:, None] + mu, sigma=sg,
                    val=best, epochs=len(hist), best_epoch=best_ep, history=hist,
                    model=model, norm=dict(mu_n=mu_n.tolist(), sd_n=sd_n.tolist(),
                                           mu_z=mu_z.tolist(), sd_z=sd_z.tolist()))
    return dict(point=fc + o[idx].numpy().astype(np.float64), val=best,
                epochs=len(hist), best_epoch=best_ep, history=hist, model=model,
                norm=dict(mu_n=mu_n.tolist(), sd_n=sd_n.tolist(),
                          mu_z=mu_z.tolist(), sd_z=sd_z.tolist()))


# ------------------------------------------------------------------- one full fold
def run_fold(ds, ei, ea, tr, te, held, cfg, state_cols, node_cols, do_gat=True,
             seed=SEED):
    y, fc = ds["obs"], ds["fc"]
    P = ds["fc_state"][:, 0]
    w = y - fc
    out = {"n_train": int(tr.sum()), "n_test": int(te.sum()),
           "n_held_stations": int(len(held))}

    # A0 -- coarse forecast
    out["A0"] = point_metrics(y[te], fc[te])

    # A2 -- constant sigma (train fold only)
    s_const = float(np.sqrt((w[tr] ** 2).mean()))
    out["A2"] = dict(point_metrics(y[te], fc[te]),
                     **distribution_metrics_gaussian(y[te], fc[te],
                                                     np.full(int(te.sum()), s_const)))
    out["A2"]["sigma_const_mm"] = s_const

    # A1 -- sigma = f(P), log-linear, fitted on the train fold
    Xtr = np.column_stack([np.ones(int(tr.sum())), np.log1p(np.maximum(P[tr], 0))])
    b = fit_logsigma(Xtr, w[tr])
    s_te = np.exp(np.column_stack([np.ones(int(te.sum())),
                                   np.log1p(np.maximum(P[te], 0))]) @ b)
    out["A1"] = dict(point_metrics(y[te], fc[te]),
                     **distribution_metrics_gaussian(y[te], fc[te], s_te))
    out["A1"]["coef"] = [float(v) for v in b]

    # A3 -- Ridge residual on the same inputs, no graph
    Xr = np.column_stack([np.log1p(np.maximum(ds["fc_state"], 0)),
                          ds["sta_terrain"][ds["st"]][:, node_cols]])
    mu_r, sd_r = Xr[tr].mean(0), Xr[tr].std(0) + 1e-6
    Xr = (Xr - mu_r) / sd_r
    br = ridge_fit(Xr[tr], w[tr], lam=10.0)
    out["A3"] = point_metrics(y[te], fc[te] + ridge_pred(br, Xr[te]))

    if do_gat:
        g4 = run_gat(ds, ei, ea, tr, te, held, node_cols, state_cols, cfg, mdn=False,
                     seed=seed)
        out["A4"] = dict(point_metrics(y[te], g4["point"]),
                         best_epoch=g4["best_epoch"], epochs=g4["epochs"])
        g5 = run_gat(ds, ei, ea, tr, te, held, node_cols, state_cols, cfg, mdn=True,
                     seed=seed)
        out["A5"] = dict(point_metrics(y[te], g5["point"]),
                         **distribution_metrics(y[te], g5["pi"], g5["mu"], g5["sigma"]))
        out["A5"]["best_epoch"] = g5["best_epoch"]
        out["A5"]["epochs"] = g5["epochs"]
        out["_g5"] = g5
    return out


def r_oos_style(ds, te, y, fc):
    """The pre-registered within-cell information-value quantity, for reference."""
    cellday = np.array([f"{a}_{b}|{c}" for a, b, c in
                        zip(ds["cell_i"][te], ds["cell_j"][te], ds["date"][te])])
    _, inv = np.unique(cellday, return_inverse=True)
    cnt = np.bincount(inv)
    ybar = (np.bincount(inv, weights=y) / cnt)[inv]
    w = y - ybar
    m = ybar - fc
    return dict(mse_total=float(((y - fc) ** 2).mean()),
                mse_within=float((w ** 2).mean()),
                mse_cellmean=float((m ** 2).mean()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    os.makedirs(OUTDIR, exist_ok=True)
    set_seed()

    ds = build_dataset()
    ei, ea = build_graph(ds)
    names = list(ds["state_names"]) + list(ds["terrain_names"])
    audit = leakage_audit(names)
    print(f"dataset: {len(ds['obs'])} station-days, {len(np.unique(ds['st']))} stations, "
          f"{len(np.unique(ds['date']))} days, graph {ei.shape[1]} edges")
    print(f"leakage audit: {audit['status']}   features: {names}")

    node_cols = [0, 2, 3]                      # elev_mean, elev_relief, slope_mag
    state_cols = [0, 1, 2, 3]                  # P, spatial_sd, crossmodel, tendency

    cfg = dict(hidden=64, k=3, heads=4, layers=2, dropout=0.0, lr=3e-3,
               epochs=60 if args.quick else 400, patience=60)

    results = {"config": cfg, "leakage_audit": audit,
               "features": dict(state=[ds["state_names"][i] for i in state_cols],
                                node=[ds["terrain_names"][i] for i in node_cols]),
               "dataset": dict(
                   station_days=int(len(ds["obs"])),
                   stations=int(len(np.unique(ds["st"]))),
                   days=int(len(np.unique(ds["date"]))),
                   edges=int(ei.shape[1]),
                   period="JJAS 2025",
                   split_date=SPLIT.isoformat()),
               "holdouts": {}}

    for scheme in ["temporal", "spatial_block", "leave_cell_out", "spatiotemporal"]:
        folds = make_folds(ds, scheme)
        print(f"\n=== {scheme}: {len(folds)} fold(s) ===")
        per = []
        for i, (tr, te, held) in enumerate(folds):
            r = run_fold(ds, ei, ea, tr, te, held, cfg, state_cols, node_cols)
            g5 = r.pop("_g5", None)
            r["fold"] = i
            per.append(r)
            print(f"  fold {i}: n_te={r['n_test']:6d} held_st={r['n_held_stations']:4d} "
                  f"| A0 MAE {r['A0']['mae']:.3f} | A5 MAE {r['A5']['mae']:.3f} "
                  f"| A1 NLL {r['A1']['nll']:.4f} | A5 NLL {r['A5']['nll']:.4f} "
                  f"| A5 CRPS {r['A5']['crps']:.4f}")
            if scheme == "temporal" and g5 is not None:
                torch.save(dict(state_dict=g5["model"].state_dict(), cfg=cfg,
                                norm=g5["norm"], node_cols=node_cols,
                                state_cols=state_cols,
                                state_names=[ds["state_names"][j] for j in state_cols],
                                node_names=[ds["terrain_names"][j] for j in node_cols],
                                seed=SEED),
                           f"{OUTDIR}/gat_mdn_temporal.pt")
                results["training_history_temporal"] = g5["history"]
        results["holdouts"][scheme] = dict(
            n_folds=len(per), folds=per,
            pooled=pool(per))
    results["reference_decomposition_temporal"] = ref_decomp(ds)
    results["dataset"]["hashes"] = {
        p: sha(p) for p in ["data/sih26074/ecmwf/jjas2025_cum_lead1.npz",
                            "data/sih26074/gfs/jjas2025_cum.npz",
                            "data/ksndmc/ksndmc_daily_jjas.npz"]}
    with open("analysis/GAT_MDN_HACKATHON_RESULTS.json", "w") as fh:
        json.dump(results, fh, indent=1, default=float)
    with open("analysis/GAT_MDN_CONFIG.json", "w") as fh:
        json.dump(dict(config=cfg, seed=SEED, features=results["features"],
                       holdouts=list(results["holdouts"]),
                       dataset=results["dataset"]), fh, indent=1, default=float)
    print("\nwrote analysis/GAT_MDN_HACKATHON_RESULTS.json + GAT_MDN_CONFIG.json")


def pool(per):
    """Sample-size-weighted pooling across folds. MAE/RMSE/NLL/CRPS only."""
    n = np.array([p["n_test"] for p in per], float)
    out = {}
    for mdl in ["A0", "A1", "A2", "A3", "A4", "A5"]:
        if mdl not in per[0]:
            continue
        d = {}
        for key in ["mae", "rmse", "bias", "corr", "r2", "nll", "crps",
                    "cov_50", "cov_80", "cov_90", "width_90_mm", "sharpness_mm",
                    "mass_below_zero", "pit_ks"]:
            v = [p[mdl].get(key) for p in per]
            if any(x is None for x in v):
                continue
            if key == "rmse":
                d[key] = float(np.sqrt(np.average(np.array(v) ** 2, weights=n)))
            else:
                d[key] = float(np.average(v, weights=n))
        out[mdl] = d
    return out


def ref_decomp(ds):
    te = np.array([d >= SPLIT for d in ds["date"]])
    return r_oos_style(ds, te, ds["obs"][te], ds["fc"][te])


if __name__ == "__main__":
    sys.exit(main())

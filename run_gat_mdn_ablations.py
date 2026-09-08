"""
Ablations for the GAT+MDN verified experiment — WHAT actually contributes?

Run: py run_gat_mdn_ablations.py

All ablations use the pre-registered TEMPORAL split (Jun-Jul -> Aug-Sep), one scoring pass
each, the same seed and the same config as the main run.

THE DECISIVE ABLATION IS `state_P_only`.
----------------------------------------
A 3-component mixture can represent rainfall's spike-at-zero-plus-heavy-tail shape, which a
single Gaussian cannot, no matter what it conditions on.  So if A5 beats A1 that could be
either
    (i)  the mixture SHAPE, available with no extra information at all, or
    (ii) genuine extra INFORMATION from the graph and the forecast-state features.
Running the same MDN with P as its only state input separates the two: whatever
`state_P_only` achieves is (i), and only the remainder is (ii).

Also run:
  no_terrain        terrain removed from the node features
  no_graph          every edge deleted (the GAT can then only see its own node)
  perm_dynamic      spatial_sd / crossmodel / tendency permuted across stations within a
                    day, preserving marginals, P, target and split
  perm_terrain      terrain permuted across stations
  k=1 vs k=3 vs k=5 mixture components (k=1 IS a conditional Gaussian, so the k=1 -> k=3
                    difference is the pure value of the mixture)
"""
from __future__ import annotations

import json

import numpy as np
import torch

from models.gat_mdn.data import build_dataset, build_graph, SPLIT
from models.gat_mdn.metrics import point_metrics, distribution_metrics
from run_gat_mdn_verified import (SEED, set_seed, run_gat, fit_logsigma,
                                  leakage_audit)
from models.gat_mdn.metrics import distribution_metrics_gaussian

NODE_COLS = [0, 2, 3]
STATE_COLS = [0, 1, 2, 3]
CFG = dict(hidden=64, k=3, heads=4, layers=2, dropout=0.0, lr=3e-3,
           epochs=400, patience=60)


def score(ds, g5, te):
    y = ds["obs"][te]
    return dict(point_metrics(y, g5["point"]),
                **distribution_metrics(y, g5["pi"], g5["mu"], g5["sigma"]))


def main():
    set_seed()
    ds = build_dataset()
    ei, ea = build_graph(ds)
    leakage_audit(list(ds["state_names"]) + list(ds["terrain_names"]))
    te = np.array([d >= SPLIT for d in ds["date"]])
    tr = ~te
    held = np.array([], dtype=np.int64)
    y = ds["obs"][te]
    P = ds["fc_state"][:, 0]
    w = ds["obs"] - ds["fc"]

    out = {"split": "temporal Jun-Jul -> Aug-Sep", "seed": SEED, "config": CFG,
           "n_test": int(te.sum()), "runs": {}}

    # reference baselines, recomputed here so the file stands alone
    Xtr = np.column_stack([np.ones(int(tr.sum())), np.log1p(np.maximum(P[tr], 0))])
    b = fit_logsigma(Xtr, w[tr])
    s_te = np.exp(np.column_stack([np.ones(int(te.sum())),
                                   np.log1p(np.maximum(P[te], 0))]) @ b)
    out["runs"]["A1_sigma_f_P"] = dict(
        point_metrics(y, ds["fc"][te]),
        **distribution_metrics_gaussian(y, ds["fc"][te], s_te))
    s_c = float(np.sqrt((w[tr] ** 2).mean()))
    out["runs"]["A2_constant_sigma"] = dict(
        point_metrics(y, ds["fc"][te]),
        **distribution_metrics_gaussian(y, ds["fc"][te],
                                        np.full(int(te.sum()), s_c)))

    variants = [
        ("A5_full", dict(node=NODE_COLS, state=STATE_COLS, cfg=CFG, graph=True,
                         perm=None)),
        ("state_P_only", dict(node=NODE_COLS, state=[0], cfg=CFG, graph=True,
                              perm=None)),
        ("no_terrain", dict(node=[], state=STATE_COLS, cfg=CFG, graph=True, perm=None)),
        ("no_graph", dict(node=NODE_COLS, state=STATE_COLS, cfg=CFG, graph=False,
                          perm=None)),
        ("perm_dynamic", dict(node=NODE_COLS, state=STATE_COLS, cfg=CFG, graph=True,
                              perm="dynamic")),
        ("perm_terrain", dict(node=NODE_COLS, state=STATE_COLS, cfg=CFG, graph=True,
                              perm="terrain")),
        ("k1_gaussian", dict(node=NODE_COLS, state=STATE_COLS,
                             cfg=dict(CFG, k=1), graph=True, perm=None)),
        ("k5", dict(node=NODE_COLS, state=STATE_COLS, cfg=dict(CFG, k=5), graph=True,
                    perm=None)),
    ]

    rng = np.random.default_rng(SEED)
    day = np.array([d.toordinal() for d in ds["date"]])

    for name, v in variants:
        d2 = dict(ds)
        if v["perm"] == "dynamic":
            S = ds["fc_state"].copy()
            for c in (1, 2, 3):                       # spatial_sd, crossmodel, tendency
                col = S[:, c].copy()
                for dd in np.unique(day):
                    m = day == dd
                    col[m] = rng.permutation(col[m])
                S[:, c] = col
            d2["fc_state"] = S
        if v["perm"] == "terrain":
            T = ds["sta_terrain"].copy()
            idx = rng.permutation(len(T))
            d2["sta_terrain"] = T[idx]
        e_i, e_a = (ei, ea) if v["graph"] else (
            np.zeros((2, 0), dtype=np.int64), np.zeros((0, ea.shape[1]), np.float32))
        # a graph with no edges still needs a valid edge_dim; keep the same width
        node_cols = v["node"] if v["node"] else [0]   # keep one column, zeroed below
        d3 = dict(d2)
        if not v["node"]:
            d3["sta_terrain"] = np.zeros_like(d2["sta_terrain"])
        try:
            g5 = run_gat(d3, e_i, e_a, tr, te, held, node_cols, v["state"], v["cfg"],
                         mdn=True, seed=SEED)
            r = score(d3, g5, te)
            r["best_epoch"] = g5["best_epoch"]
            r["epochs"] = g5["epochs"]
        except Exception as exc:                      # reported, never silently skipped
            r = {"error": f"{type(exc).__name__}: {exc}"}
        out["runs"][name] = r
        nll = r.get("nll")
        print(f"{name:<18} NLL {nll if nll is None else round(nll, 4)}  "
              f"CRPS {None if 'crps' not in r else round(r['crps'], 4)}  "
              f"MAE {None if 'mae' not in r else round(r['mae'], 3)}")

    a1 = out["runs"]["A1_sigma_f_P"]["nll"]
    full = out["runs"]["A5_full"].get("nll")
    ponly = out["runs"]["state_P_only"].get("nll")
    if full is not None and ponly is not None:
        out["decomposition_of_the_gain"] = dict(
            A1_nll=a1, A5_nll=full, mdn_P_only_nll=ponly,
            total_gain_A1_minus_A5=round(a1 - full, 6),
            shape_only_gain_A1_minus_Ponly=round(a1 - ponly, 6),
            information_gain_Ponly_minus_A5=round(ponly - full, 6),
            note="shape_only is what a mixture buys with NO extra inputs beyond P; "
                 "information_gain is the remainder attributable to the graph, terrain "
                 "and forecast-state features")
        print(f"\ntotal gain A1->A5            {a1 - full:+.4f} nats")
        print(f"  of which mixture SHAPE     {a1 - ponly:+.4f} nats")
        print(f"  of which extra INFORMATION {ponly - full:+.4f} nats")

    with open("analysis/GAT_MDN_ABLATIONS.json", "w") as fh:
        json.dump(out, fh, indent=1, default=float)
    print("\nwrote analysis/GAT_MDN_ABLATIONS.json")


if __name__ == "__main__":
    main()

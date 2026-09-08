"""
R_oos for the trained GAT+MDN, using the project's PRE-REGISTERED information-value
definition — not a new metric invented to flatter the model.

Run: py compute_r_oos_model.py

DEFINITION (unchanged from analysis/DECISION_CRITERION_PREREGISTERED.md, git eaed791)
------------------------------------------------------------------------------------
The coarse forecast is constant inside a 0.25 deg cell, so the part of the error a
downscaler must explain is the within-cell deviation

    w_i = y_i - ybar_(c,t)

A downscaler helps only if its own WITHIN-CELL deviation

    p_i = pred_i - mean_(c,t)(pred)

actually tracks w_i.  R_oos is the share of TOTAL MSE removed by that correction:

    R_oos = [ mean(w^2) - mean((w - p)^2) ] / MSE_total

and the pre-registered gate is R_oos >= 10%.  A negative value means the correction makes
things worse.  This is exactly the quantity that returned -2.25% for GFS and -2.94% for
ECMWF; the model is now scored on the same scale, on the held-out half only.

The checkpoint scored here is the one saved by the temporal fold of run_gat_mdn_verified.py,
so the training data ended before the evaluation period began.
"""
from __future__ import annotations

import json

import numpy as np
import torch

from models.gat_mdn.data import build_dataset, build_graph, SPLIT
from models.gat_mdn.model import GATStateMDN

CKPT = "models/gat_mdn/artifacts/gat_mdn_temporal.pt"


def group_mean(v, keys):
    uk, inv = np.unique(keys, return_inverse=True)
    return (np.bincount(inv, weights=v) / np.bincount(inv))[inv]


def main():
    ck = torch.load(CKPT, weights_only=False)
    ds = build_dataset()
    ei, ea = build_graph(ds)
    te = np.array([d >= SPLIT for d in ds["date"]])

    node_cols, state_cols = ck["node_cols"], ck["state_cols"]
    nrm = ck["norm"]
    node_x = (ds["sta_terrain"][:, node_cols] - np.array(nrm["mu_n"])) / np.array(nrm["sd_n"])
    Z = np.log1p(np.maximum(ds["fc_state"][:, state_cols], 0.0))
    Z = (Z - np.array(nrm["mu_z"])) / np.array(nrm["sd_z"])

    model = GATStateMDN(node_x.shape[1], Z.shape[1], hid=ck["cfg"]["hidden"],
                        k=ck["cfg"]["k"], heads=ck["cfg"]["heads"],
                        edge_dim=ea.shape[1], mdn=True, layers=ck["cfg"]["layers"],
                        dropout=ck["cfg"]["dropout"])
    model.load_state_dict(ck["state_dict"])
    model.eval()
    with torch.no_grad():
        lp, mu, sg = model(torch.tensor(node_x, dtype=torch.float32),
                           torch.tensor(ei, dtype=torch.long),
                           torch.tensor(ea, dtype=torch.float32),
                           torch.tensor(Z, dtype=torch.float32),
                           torch.tensor(ds["st"], dtype=torch.long))
    pi = torch.exp(lp).numpy().astype(np.float64)
    r_mean = (pi * mu.numpy().astype(np.float64)).sum(-1)
    pred = ds["fc"] + r_mean                      # NOT clipped: clipping would bias R_oos

    y, fc = ds["obs"][te], ds["fc"][te]
    pr = pred[te]
    cellday = np.array([f"{a}_{b}|{c}" for a, b, c in
                        zip(ds["cell_i"][te], ds["cell_j"][te], ds["date"][te])])
    ybar = group_mean(y, cellday)
    w = y - ybar
    p = pr - group_mean(pr, cellday)              # the model's within-cell deviation

    mse_total = float(((y - fc) ** 2).mean())
    before = float((w ** 2).mean())
    after = float(((w - p) ** 2).mean())
    r_oos = (before - after) / mse_total

    out = dict(
        definition="R_oos = [mean(w^2) - mean((w-p)^2)] / MSE_total, w = y - ybar_cellday, "
                   "p = pred - mean_cellday(pred); pre-registered, unchanged",
        threshold_pct=10.0,
        n_test=int(te.sum()),
        period="Aug-Sep 2025 (held out; training ended 2025-07-31)",
        mse_total=mse_total,
        mse_within_before=before,
        mse_within_after=after,
        mse_within_removed=before - after,
        r_oos_pct=100.0 * r_oos,
        passes_gate=bool(100.0 * r_oos >= 10.0),
        reference_gfs_r_oos_pct=-2.25,
        reference_ecmwf_r_oos_pct=-2.94,
        within_cell_sd_of_model_correction_mm=float(p.std()),
        corr_model_within_vs_true_within=float(np.corrcoef(w, p)[0, 1]),
    )
    print(json.dumps(out, indent=1))
    json.dump(out, open("analysis/GAT_MDN_R_OOS.json", "w"), indent=1)
    print("\nwrote analysis/GAT_MDN_R_OOS.json")


if __name__ == "__main__":
    main()

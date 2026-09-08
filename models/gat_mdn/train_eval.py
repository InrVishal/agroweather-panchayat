"""
Training + evaluation core for the GAT+MDN JJAS-2025 experiment.

SIH26074 hackathon research prototype.

Model: GATStateMDN -- a Difference-Aware GAT encoder over the geography/terrain graph
(producing per-station embeddings) feeding a per-station-day head that conditions the MDN
on concat(node_embedding, day_forecast_state).  The MDN models the RESIDUAL r = y - fc;
final rain = clamp(fc + E[r], 0).  The predictive distribution of R = fc + r is a shifted
Gaussian mixture.

A graph encoder can be shared across folds via node-feature caching; held-out nodes are
removed from the training graph topology upstream.
"""
from __future__ import annotations

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from models.gat_mdn.model import GATStateMDN, mdn_nll
from models.gat_mdn.metrics import point_metrics, distribution_metrics


def fit_state_mdn(node_x, day_state, node_of, res, tr, val,
                  ei_tr, ea_tr, hid=64, k=3, heads=4, layers=2, dropout=0.0,
                  mdn=True, epochs=120, lr=3e-3, clip=5.0, seed=0,
                  patience=40):
    """Fit a GATStateMDN on training rows (tr), validate on val, return best model.

    node_x : [n_st, node_dim] (full set correctly sized to node id space)
    day_state : [N, state_dim]
    node_of : [N] station (node) id per row
    res : [N] residual y - fc
    ei_tr, ea_tr : training-graph topology (held-out nodes already removed)
    """
    node_dim = node_x.shape[1]
    state_dim = day_state.shape[1]
    model = GATStateMDN(node_dim, state_dim, hid=hid, k=k, heads=heads,
                        edge_dim=ea_tr.shape[1], mdn=mdn, layers=layers,
                        dropout=dropout)
    torch.manual_seed(seed)
    Xn = torch.tensor(node_x, dtype=torch.float32)
    Z = torch.tensor(day_state, dtype=torch.float32)
    ei = torch.tensor(ei_tr, dtype=torch.long)
    ea = torch.tensor(ea_tr, dtype=torch.float32)
    nof = torch.tensor(node_of, dtype=torch.long)
    idx_tr = nof[tr]
    idx_val = nof[val]
    r_tr = torch.tensor(res[tr], dtype=torch.float32)
    r_val = torch.tensor(res[val], dtype=torch.float32)

    opt = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-5)
    best_val = float("inf")
    best_state = None
    best_ep = 0
    for ep in range(epochs):
        model.train()
        opt.zero_grad()
        out = model(Xn, ei, ea, Z, nof)                # [N_row, ...]
        if mdn:
            lp, mu, sg = out
            loss = mdn_nll(lp[idx_tr], mu[idx_tr], sg[idx_tr], r_tr)
        else:
            loss = F.smooth_l1_loss(out[idx_tr], r_tr)
        if not torch.isfinite(loss):
            raise RuntimeError("non-finite loss during training")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), clip)
        opt.step()
        model.eval()
        with torch.no_grad():
            outv = model(Xn, ei, ea, Z, nof)
            if mdn:
                lp, mu, sg = outv
                vloss = float(mdn_nll(lp[idx_val], mu[idx_val], sg[idx_val], r_val))
            else:
                vloss = float(F.smooth_l1_loss(outv[idx_val], r_val))
        if vloss < best_val:
            best_val = vloss
            best_state = {k2: v2.clone() for k2, v2 in model.state_dict().items()}
            best_ep = ep
        if ep - best_ep > patience:
            break
    model.load_state_dict(best_state)
    model.eval()
    return model, best_val, best_ep


@torch.no_grad()
def predict_state_mdn(model, node_x, day_state, node_of, mask, fc, ei, ea, mdn=True):
    """Return per-station-day predictions on rows `mask`.

    Evaluated on the FULL graph (ei, ea) so held-out nodes participate at inference.
    """
    Xn = torch.tensor(node_x, dtype=torch.float32)
    Z = torch.tensor(day_state, dtype=torch.float32)
    nof = torch.tensor(node_of, dtype=torch.long)
    ei_t = torch.tensor(ei, dtype=torch.long)
    ea_t = torch.tensor(ea, dtype=torch.float32)
    idx = nof[mask]
    out = model(Xn, ei_t, ea_t, Z, nof)
    fc_m = fc[mask].astype(np.float64)
    if mdn:
        lp, mu, sg = out
        lp_m = lp[idx].numpy().astype(np.float64)
        mu_m = mu[idx].numpy().astype(np.float64)
        sg_m = sg[idx].numpy().astype(np.float64)
        pi = np.exp(lp_m)
        r_mean = (pi * mu_m).sum(-1)
        p_rain = np.maximum(fc_m + r_mean, 0.0)
        return dict(point=p_rain, log_pi=lp_m, mu=mu_m, sigma=sg_m, fc=fc_m)
    else:
        r = out[idx].numpy().astype(np.float64)
        return dict(point=np.maximum(fc_m + r, 0.0))


def eval_point_mdn(y, fc, log_pi, mu, sigma):
    """Score the MDN predictive distribution of R = fc + residual-mixture on rainfall y."""
    pi = np.exp(log_pi)
    mu_rain = fc[:, None] + mu
    return distribution_metrics(y, pi, mu_rain, sigma)


def evaluate_pointables(y, preds):
    """Return point metrics for a dict of {model_name: predicted_array}."""
    return {name: point_metrics(y, p) for name, p in preds.items()}


__all__ = ["fit_state_mdn", "predict_state_mdn", "eval_point_mdn", "evaluate_pointables"]

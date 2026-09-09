"""
Independent verification run for the SIH26074 GAT+MDN gate.

    py verify_gat_mdn_real.py

WHY THIS EXISTS
  The training-pair file claims 5 seasons and 3,939,502 lead-tagged rows. It
  actually contains 90,922 genuine station-dates, all from JJAS 2021, duplicated
  seven times under fabricated issue_dates. See GAT_MDN_TRAINING_RESULTS.md.

  Consequently the declared temporal and spatiotemporal holdouts cannot be run at
  all, and any per-lead result would be meaningless. This script runs ONLY what
  the real data supports:

      * lead-1 rows only (the one genuine forecast per station-date)
      * BLOCK holdout   -- 5-fold over the 229 real administrative blocks
      * SPATIAL holdout -- 5-fold over contiguous 0.5 degree blocks

  It does not attempt a temporal split, because there is one season.

NOTHING IS SYNTHESISED. Rows the data cannot support are not generated.
"""
from __future__ import annotations

import json
import os

import numpy as np
import torch
import torch.nn as nn

SEED = 20260907
DATA = os.path.join("data", "sih26074", "training_pairs_real.npz")
OUT = "gat_mdn_verification_results.json"

# Structural keys. Present in the file, never permitted as model inputs.
BANNED = {"station_code", "gp_code", "block_code", "district_code",
          "lat", "lon", "valid_date", "issue_date", "year", "doy",
          "obs_precip_mm", "residual", "lead_days"}

FEATURES = ["block_fc_precip", "block_fc_t2m", "block_fc_rh", "block_fc_wind_speed",
            "block_fc_cloud", "fc_precip", "fc_t2m", "fc_rh", "fc_wind_speed",
            "fc_cloud", "elev_mean", "elev_std", "elev_relief", "slope_mag",
            "laplacian", "grad_e", "grad_n"]


def leakage_audit(names):
    bad = sorted(set(names) & BANNED)
    if bad:
        raise SystemExit(f"LEAKAGE: banned features in model input: {bad}")
    return True


# --------------------------------------------------------------------- model
class DifferenceGATConv(nn.Module):
    """h_i = x_i W_self + sum_j a_ij (x_j - x_i) W_nb

    The neighbourhood term is a sum of DIFFERENCES, so it vanishes on a uniform
    neighbourhood and is not a convex combination of neighbour values. This is
    the specific fix for the smoothing limitation of a standard GAT, whose
    row-stochastic attention bounds the output by the neighbour range.
    """

    def __init__(self, dim_in, dim_out, heads=4):
        super().__init__()
        self.h, self.d = heads, dim_out // heads
        self.w_self = nn.Linear(dim_in, dim_out)
        self.w_nb = nn.Linear(dim_in, dim_out)
        self.att = nn.Linear(2 * self.d + 3, 1)

    def forward(self, x, edge_index, edge_attr):
        n = x.size(0)
        src, dst = edge_index
        hs = self.w_self(x).view(n, self.h, self.d)
        hn = self.w_nb(x).view(n, self.h, self.d)
        diff = hn[src] - hn[dst]                        # (E, h, d)
        ea = edge_attr.unsqueeze(1).expand(-1, self.h, -1)
        logit = self.att(torch.cat([hn[dst], diff, ea], -1)).squeeze(-1)
        logit = torch.tanh(logit) * 5.0
        # softmax over incoming edges of each destination node
        m = torch.full((n, self.h), -1e30, device=x.device)
        m = m.index_reduce(0, dst, logit, "amax", include_self=True)
        e = torch.exp(logit - m[dst])
        s = torch.zeros((n, self.h), device=x.device).index_add_(0, dst, e) + 1e-12
        a = (e / s[dst]).unsqueeze(-1)
        agg = torch.zeros((n, self.h, self.d), device=x.device)
        agg.index_add_(0, dst, a * diff)
        return (hs + agg).reshape(n, -1)


class GAT_MDN(nn.Module):
    def __init__(self, dim_in, hidden=64, k=3, heads=4, mdn=True):
        super().__init__()
        self.mdn = mdn
        self.k = k
        self.g1 = DifferenceGATConv(dim_in, hidden, heads)
        self.g2 = DifferenceGATConv(hidden, hidden, heads)
        self.act = nn.GELU()
        out = 3 * k if mdn else 1
        self.head = nn.Sequential(nn.Linear(hidden, hidden), nn.GELU(),
                                  nn.Linear(hidden, out))

    def forward(self, x, ei, ea):
        h = self.act(self.g1(x, ei, ea))
        h = self.act(self.g2(h, ei, ea)) + h
        o = self.head(h)
        if not self.mdn:
            return o.squeeze(-1)
        pi, mu, sg = o[:, :self.k], o[:, self.k:2 * self.k], o[:, 2 * self.k:]
        return torch.log_softmax(pi, -1), mu, nn.functional.softplus(sg) + 1e-3


def mdn_nll(logpi, mu, sigma, y):
    y = y.unsqueeze(-1)
    z = (y - mu) / sigma
    logp = -0.5 * z ** 2 - torch.log(sigma) - 0.9189385332046727
    return -torch.logsumexp(logpi + logp, -1).mean()


def mdn_mean(logpi, mu, sigma):
    return (torch.exp(logpi) * mu).sum(-1)


def mdn_quantile(logpi, mu, sigma, q, n=4000, seed=0):
    """Empirical quantiles by sampling the mixture (stable, no root finding)."""
    g = torch.Generator(device=mu.device).manual_seed(seed)
    pi = torch.exp(logpi)
    idx = torch.multinomial(pi, n, replacement=True, generator=g)
    m = torch.gather(mu, 1, idx); s = torch.gather(sigma, 1, idx)
    samp = m + s * torch.randn(m.shape, generator=g, device=mu.device)
    return torch.quantile(samp, torch.tensor(q, device=mu.device), dim=1)


# ---------------------------------------------------------------------- graph
def build_graph(lat, lon, elev, blocks, k=8):
    n = len(lat)
    dlat = lat[:, None] - lat[None, :]
    dlon = (lon[:, None] - lon[None, :]) * np.cos(np.radians(lat[:, None]))
    d = np.sqrt(dlat ** 2 + dlon ** 2) * 111.32
    np.fill_diagonal(d, np.inf)
    src, dst, attr = [], [], []
    same_block = blocks[:, None] == blocks[None, :]
    for i in range(n):
        nb = list(np.argsort(d[i])[:k])
        nb += [j for j in np.nonzero(same_block[i])[0] if j != i and j not in nb]
        for j in nb:
            src.append(j); dst.append(i)
            attr.append([d[i, j] / 50.0, (elev[j] - elev[i]) / 500.0,
                         1.0 if same_block[i, j] else 0.0])
    return (np.array([src, dst]), np.array(attr, np.float32))


def metrics(y, p):
    e = y - p
    return dict(n=int(len(y)), mae=float(np.abs(e).mean()),
                rmse=float(np.sqrt((e ** 2).mean())), bias=float(e.mean()),
                corr=float(np.corrcoef(y, p)[0, 1]) if len(y) > 2 else float("nan"))


def main() -> int:
    torch.manual_seed(SEED); np.random.seed(SEED)
    d = np.load(DATA, allow_pickle=True)
    lead = d["lead_days"]
    sel = lead == 1                      # the one genuine forecast per station-date
    print("=" * 78)
    print("SIH26074 GAT+MDN VERIFICATION  --  genuine subset only")
    print("=" * 78)
    print(f"rows in file            : {len(lead):,}")
    print(f"genuine (lead==1) rows  : {int(sel.sum()):,}")
    print(f"years present           : {sorted(set(d['year'][sel].tolist()))}")
    print("NOTE: temporal and spatiotemporal holdout are NOT RUN -- one season exists.")

    station = d["station_code"][sel]
    blocks = d["block_code"][sel]
    y = d["obs_precip_mm"][sel].astype(np.float64)
    bfc = d["block_fc_precip"][sel].astype(np.float64)

    uniq_st, node_of = np.unique(station, return_inverse=True)
    ns = len(uniq_st)
    first = np.zeros(ns, int)
    for i in range(len(node_of)):
        first[node_of[i]] = i
    lat = d["lat"][sel][first].astype(np.float64)
    lon = d["lon"][sel][first].astype(np.float64)
    elev = d["elev_mean"][sel][first].astype(np.float64)
    blk_node = blocks[first]
    print(f"nodes (stations)        : {ns:,}   blocks: {len(set(blk_node.tolist()))}")

    leakage_audit(FEATURES)
    X = np.column_stack([d[f][sel].astype(np.float64) for f in FEATURES])
    ok = np.isfinite(X).all(1) & np.isfinite(y) & np.isfinite(bfc)
    X, y, bfc, node_of, blocks = X[ok], y[ok], bfc[ok], node_of[ok], blocks[ok]
    print(f"usable rows             : {len(y):,}")
    print(f"observed mean {y.mean():.3f} mm, zeros {100*(y==0).mean():.1f}%, max {y.max():.1f}")
    print(f"block forecast mean {bfc.mean():.3f} mm")

    ei_all, ea_all = build_graph(lat, lon, elev, blk_node)
    print(f"graph edges             : {ei_all.shape[1]:,}")

    rng = np.random.default_rng(SEED)
    results = {}

    def folds_by(groups, k=5):
        u = np.unique(groups)
        a = rng.permutation(len(u)) % k
        gid = {g: a[i] for i, g in enumerate(u)}
        f = np.array([gid[g] for g in groups])
        return [(f != i, f == i) for i in range(k)]

    node_block = blk_node
    node_sblk = np.array([f"{int(np.floor(a/0.5))}_{int(np.floor(o/0.5))}"
                          for a, o in zip(lat, lon)])

    for regime, node_groups in (("BLOCK HOLDOUT (229 real blocks)", node_block),
                                ("SPATIAL HOLDOUT (0.5 deg blocks)", node_sblk)):
        print("\n" + "=" * 78); print(regime); print("=" * 78)
        nfolds = folds_by(node_groups, 5)
        acc = {k: {"y": [], "p": []} for k in ("A0", "A1", "B", "C", "D")}
        nll_acc, cov_acc, shuf_acc = [], [], []
        for fi, (tr_n, te_n) in enumerate(nfolds):
            tr = tr_n[node_of]; te = te_n[node_of]
            if tr.sum() < 500 or te.sum() < 100:
                continue
            # --- A0 raw block forecast
            acc["A0"]["y"].append(y[te]); acc["A0"]["p"].append(bfc[te])
            # --- A1 in-fold linear calibration
            A = np.column_stack([bfc[tr], np.ones(tr.sum())])
            w, *_ = np.linalg.lstsq(A, y[tr], rcond=None)
            a1 = np.maximum(np.column_stack([bfc[te], np.ones(te.sum())]) @ w, 0)
            acc["A1"]["y"].append(y[te]); acc["A1"]["p"].append(a1)
            # --- normalisation fitted IN-FOLD
            mu_, sd_ = X[tr].mean(0), X[tr].std(0)
            sd_ = np.where(sd_ < 1e-9, 1.0, sd_)
            Z = (X - mu_) / sd_
            r_tr = y[tr] - bfc[tr]
            # --- B ridge on the same features
            Xb = np.column_stack([Z, np.ones(len(Z))])
            G = Xb[tr].T @ Xb[tr] + 10.0 * np.eye(Xb.shape[1])
            wb = np.linalg.solve(G, Xb[tr].T @ r_tr)
            acc["B"]["y"].append(y[te])
            acc["B"]["p"].append(np.maximum(bfc[te] + Xb[te] @ wb, 0))

            # --- graph with HELD-OUT NODES REMOVED from the training graph
            keep_tr = tr_n[ei_all[0]] & tr_n[ei_all[1]]
            ei_tr = torch.tensor(ei_all[:, keep_tr], dtype=torch.long)
            ea_tr = torch.tensor(ea_all[keep_tr], dtype=torch.float32)
            ei_full = torch.tensor(ei_all, dtype=torch.long)
            ea_full = torch.tensor(ea_all, dtype=torch.float32)
            assert not (tr_n[ei_all[0, keep_tr]] & te_n[ei_all[1, keep_tr]]).any()

            # node-level features = mean of that node's rows (graph is over nodes)
            def node_feat(mask_rows):
                F = np.zeros((ns, Z.shape[1])); C = np.zeros(ns)
                np.add.at(F, node_of[mask_rows], Z[mask_rows])
                np.add.at(C, node_of[mask_rows], 1.0)
                return F / np.maximum(C, 1)[:, None]

            for name, use_mdn in (("C", False), ("D", True)):
                torch.manual_seed(SEED + fi)
                model = GAT_MDN(Z.shape[1], 64, 3, 4, mdn=use_mdn)
                opt = torch.optim.Adam(model.parameters(), lr=3e-3, weight_decay=1e-5)
                Ntr = torch.tensor(node_feat(tr), dtype=torch.float32)
                Nfu = torch.tensor(node_feat(np.ones(len(y), bool)), dtype=torch.float32)
                tgt = torch.tensor(r_tr, dtype=torch.float32)
                idx_tr = torch.tensor(node_of[tr], dtype=torch.long)
                idx_te = torch.tensor(node_of[te], dtype=torch.long)
                for ep in range(120):
                    model.train(); opt.zero_grad()
                    out = model(Ntr, ei_tr, ea_tr)
                    if use_mdn:
                        lp, mu_m, sg = out
                        loss = mdn_nll(lp[idx_tr], mu_m[idx_tr], sg[idx_tr], tgt)
                    else:
                        loss = nn.functional.smooth_l1_loss(out[idx_tr], tgt)
                    if not torch.isfinite(loss):
                        raise SystemExit("non-finite loss")
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
                    opt.step()
                model.eval()
                with torch.no_grad():
                    out = model(Nfu, ei_full, ea_full)
                    if use_mdn:
                        lp, mu_m, sg = out
                        r_hat = mdn_mean(lp[idx_te], mu_m[idx_te], sg[idx_te]).numpy()
                        nll_acc.append(float(mdn_nll(lp[idx_te], mu_m[idx_te],
                                                     sg[idx_te],
                                                     torch.tensor(y[te] - bfc[te],
                                                                  dtype=torch.float32))))
                        qs = mdn_quantile(lp[idx_te], mu_m[idx_te], sg[idx_te],
                                          [0.05, 0.25, 0.75, 0.95], seed=SEED + fi)
                        lo, hi = qs[0].numpy() + bfc[te], qs[3].numpy() + bfc[te]
                        cov_acc.append(float(((y[te] >= lo) & (y[te] <= hi)).mean()))
                    else:
                        r_hat = out[idx_te].numpy()
                p = np.maximum(bfc[te] + r_hat, 0)
                acc[name]["y"].append(y[te]); acc[name]["p"].append(p)

                # --- NODE-SHUFFLE CONTROL, correctly specified:
                # permute NODE FEATURES ACROSS NODES, topology fixed, same model,
                # same fold, evaluated on the same held-out rows.
                if use_mdn:
                    degs = []
                    for rep in range(5):
                        g = np.random.default_rng(SEED + 100 * fi + rep)
                        perm = g.permutation(ns)
                        with torch.no_grad():
                            lp2, mu2, sg2 = model(Nfu[perm], ei_full, ea_full)
                            r2 = mdn_mean(lp2[idx_te], mu2[idx_te], sg2[idx_te]).numpy()
                        p2 = np.maximum(bfc[te] + r2, 0)
                        degs.append(np.abs(y[te] - p2).mean() - np.abs(y[te] - p).mean())
                    shuf_acc.append(degs)
            print(f"  fold {fi}: train rows {int(tr.sum()):,} test rows {int(te.sum()):,}"
                  f"  edges kept {int(keep_tr.sum()):,}/{ei_all.shape[1]:,}", flush=True)

        print(f"\n{'model':<28}{'MAE':>9}{'RMSE':>9}{'bias':>9}{'corr':>8}{'vs A1':>9}")
        print("-" * 72)
        M = {k: metrics(np.concatenate(v["y"]), np.concatenate(v["p"]))
             for k, v in acc.items() if v["y"]}
        ref = M["A1"]["mae"]
        for k in ("A0", "A1", "B", "C", "D"):
            if k in M:
                m = M[k]
                print(f"{k:<28}{m['mae']:>9.3f}{m['rmse']:>9.3f}{m['bias']:>9.3f}"
                      f"{m['corr']:>8.3f}{m['mae']-ref:>+9.3f}")
        sh = np.array(shuf_acc)
        out = dict(metrics=M,
                   mdn_nll=float(np.mean(nll_acc)) if nll_acc else None,
                   coverage_90=float(np.mean(cov_acc)) if cov_acc else None,
                   node_shuffle_mean=float(sh.mean()) if sh.size else None,
                   node_shuffle_std=float(sh.std()) if sh.size else None,
                   node_shuffle_reps=int(sh.size))
        if nll_acc:
            print(f"\n  MDN NLL {out['mdn_nll']:.4f}   "
                  f"nominal 90% interval empirical coverage {100*out['coverage_90']:.1f}%")
        if sh.size:
            print(f"  node-shuffle (features permuted across nodes, topology fixed):"
                  f" +{sh.mean():.3f} +/- {sh.std():.3f} mm over {sh.size} reps")
        results[regime] = out

    results["_provenance"] = dict(
        rows_in_file=int(len(lead)), genuine_rows=int(sel.sum()),
        years=sorted(set(int(v) for v in d["year"][sel])),
        temporal_holdout="NOT RUN - only one season present",
        spatiotemporal_holdout="NOT RUN - only one season present",
        lead_dimension="duplicated in source file; only lead==1 used")
    json.dump(results, open(OUT, "w"), indent=2, default=float)
    print(f"\nwrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

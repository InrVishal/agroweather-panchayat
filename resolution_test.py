"""
Honest test of the identity-attention finding (self_bias -> 11.48, 100% self-weight).

QUESTION: is identity attention (a) an artifact of subdivision-resolution data,
(b) an artifact of the optimiser/initialisation, or (c) a genuine optimum?

WHAT THIS SCRIPT CAN AND CANNOT DO
----------------------------------
It CANNOT test the resolution hypothesis. That needs real rainfall MEASUREMENTS
at block/panchayat resolution. `data/block_shapefile/` does not exist on this
machine (verified: no .shp/.dbf anywhere under the user profile), and even if it
did, a boundary shapefile carries geometry, not rainfall.

It CAN decisively test the OPTIMISER hypothesis and the MECHANISM, on the real
1901-2017 IMD data, using the exact training pipeline from train_model.py.

Experiments:
  E1  Degenerate-case check. Do neighbouring nodes actually have DIFFERENT
      targets? If they were identical, attention would be unidentifiable and
      every result below would be meaningless. This is the check the brief
      demands be run BEFORE any conclusion is drawn.
  E2  Loss-surface scan over self_bias, W/a held at fitted values. Is identity
      a genuine minimum, or a flat region the optimiser drifted into?
  E3  Adversarial re-initialisation. Re-fit starting from self_bias values that
      FORCE neighbour mixing. Does the optimiser climb back to identity?
  E4  Mechanism. Do neighbour features carry any held-out skill for this target
      that the node's own feature does not already have?

Everything below runs on REAL IMD data. No synthetic per-block variation is
fabricated anywhere in this file.
"""
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split
from sklearn.linear_model import Ridge

from train_model import GraphAttention, haversine

np.random.seed(42)

CSV = "data/rainfall_1901_2017.csv"
MONSOON = ["JUN", "JUL", "AUG", "SEP"]
K = 5


def build():
    """Rebuild the exact training setup from train_model.main()."""
    df = pd.read_csv(CSV)
    subdivisions = sorted(df["SUBDIVISION"].unique())
    n = len(subdivisions)

    coords = (df[["SUBDIVISION", "Latitude", "Longitude"]]
              .drop_duplicates().set_index("SUBDIVISION").loc[subdivisions].values)

    dist = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            dist[i, j] = haversine(coords[i, 0], coords[i, 1], coords[j, 0], coords[j, 1])

    adj = np.zeros((n, n), dtype=bool)
    for i in range(n):
        near = np.argsort(dist[i])[1:K + 1]
        adj[i, near] = True
        adj[near, i] = True

    records = []
    for year in sorted(df["YEAR"].unique()):
        yr = df[df["YEAR"] == year].set_index("SUBDIVISION")
        if len(yr) < n:
            continue
        records.append((year,
                        yr.loc[subdivisions, MONSOON].sum(axis=1).values,
                        yr.loc[subdivisions, "ANNUAL"].values))

    X_all = np.array([r[1] for r in records])
    Y_all = np.array([r[2] for r in records])
    X_scaled = StandardScaler().fit_transform(X_all)
    tr, te = train_test_split(np.arange(len(records)), test_size=0.2, random_state=42)

    node_models = []
    for i in range(n):
        m = Ridge(alpha=1.0)
        m.fit(X_scaled[tr, i:i + 1], Y_all[tr, i])
        node_models.append(m)

    def base_predict(row):
        return np.array([node_models[i].predict(row[i:i + 1].reshape(1, -1))[0]
                         for i in range(n)])

    return dict(subdivisions=subdivisions, n=n, adj=adj, dist=dist,
                X_scaled=X_scaled, Y_all=Y_all, tr=tr, te=te,
                base_predict=base_predict, coords=coords)


def loss_of(gat, base_rows, target_rows):
    """Identical objective to train_model.fit_gat's inner loss()."""
    total = 0.0
    for b, t in zip(base_rows, target_rows):
        attended, _ = gat.forward(b.reshape(-1, 1))
        total += np.mean((attended.flatten() - t) ** 2)
    return total / len(base_rows)


def mae_of(gat, base_rows, target_rows):
    errs = []
    for b, t in zip(base_rows, target_rows):
        attended, _ = gat.forward(b.reshape(-1, 1))
        errs.append(np.abs(attended.flatten() - t))
    return float(np.mean(errs))


def main():
    print("=" * 74)
    print("RESOLUTION TEST - identity attention: artifact or real property?")
    print("=" * 74)
    print("\nAll data below is REAL IMD subdivision rainfall 1901-2017.")
    print("No block-level rainfall exists on this machine; see report.\n")

    d = build()
    n, adj, tr, te = d["n"], d["adj"], d["tr"], d["te"]
    X_scaled, Y_all = d["X_scaled"], d["Y_all"]

    base_tr = np.array([d["base_predict"](X_scaled[t]) for t in tr])
    base_te = np.array([d["base_predict"](X_scaled[t]) for t in te])
    y_tr, y_te = Y_all[tr], Y_all[te]

    art = np.load("model_artifacts.npz", allow_pickle=True)
    fitted = art["gat_params"]
    print(f"Fitted GAT params from model_artifacts.npz: "
          f"W={fitted[0]:.4f} a=[{fitted[1]:.4f},{fitted[2]:.4f}] self_bias={fitted[-1]:.3f}\n")

    # ---------------- E1: degenerate-case check ----------------
    print("-" * 74)
    print("E1  DEGENERATE-CASE CHECK  (must pass before anything else means anything)")
    print("-" * 74)
    print("If neighbouring nodes shared an identical target, ANY attention pattern")
    print("would give identical loss and this whole test would be vacuous.\n")

    within, ratios = [], []
    for i in range(n):
        nb = np.where(adj[i])[0]
        hood = np.concatenate([[i], nb])
        # spread of targets inside node i's neighbourhood, per year, in mm
        within.append(np.mean(np.std(Y_all[:, hood], axis=1)))
        ratios.append(np.mean(np.std(Y_all[:, hood], axis=1)) / (np.mean(Y_all[:, i]) + 1e-9))
    within = np.array(within)

    print(f"  mean within-neighbourhood target spread : {within.mean():8.1f} mm")
    print(f"  min  / max across the 36 nodes          : {within.min():8.1f} / {within.max():.1f} mm")
    print(f"  overall target spread across all nodes  : {Y_all.std():8.1f} mm")
    print(f"  mean spread as %% of node's own mean     : {100*np.mean(ratios):8.1f} %")

    degenerate = within.mean() < 1.0
    print(f"\n  DEGENERATE (neighbours share identical targets)? -> {degenerate}")
    if degenerate:
        print("  ABORT: targets are identical within neighbourhoods. Test is vacuous.")
        return
    print("  PASS: neighbours carry genuinely different rainfall. Attention IS")
    print("        identifiable here, so E2-E4 are meaningful.\n")

    # ---------------- E2: loss surface over self_bias ----------------
    print("-" * 74)
    print("E2  LOSS SURFACE over self_bias  (W, a held at fitted values)")
    print("-" * 74)
    print("Is identity a genuine minimum, or a flat plateau the optimiser drifted into?\n")
    print("  self_bias   self-weight    train MSE     test MAE")

    gat = GraphAttention(adj, n_features=1)
    surface = []
    for sb in [-2, -1, 0, 1, 2, 3, 4, 6, 8, 10, 11.482, 13, 16]:
        p = fitted.copy()
        p[-1] = sb
        gat.set_params(p)
        _, attn = gat.forward(base_tr[0].reshape(-1, 1))
        selfw = float(np.mean(np.diag(attn)))
        L = loss_of(gat, base_tr, y_tr)
        M = mae_of(gat, base_te, y_te)
        surface.append((sb, selfw, L, M))
        mark = "  <- fitted" if abs(sb - 11.482) < 1e-3 else ""
        print(f"  {sb:8.2f}   {100*selfw:8.1f}%   {L:10.1f}   {M:8.2f} mm{mark}")

    best_mse = min(surface, key=lambda r: r[2])
    best_mae = min(surface, key=lambda r: r[3])
    print(f"\n  lowest train MSE at self_bias={best_mse[0]} "
          f"(self-weight {100*best_mse[1]:.1f}%)")
    print(f"  lowest test  MAE at self_bias={best_mae[0]} "
          f"(self-weight {100*best_mae[1]:.1f}%, MAE {best_mae[3]:.2f} mm)")

    mixing = [r for r in surface if r[1] < 0.5][0]
    ident = [r for r in surface if abs(r[0] - 11.482) < 1e-3][0]
    print(f"\n  forced mixing (self_bias={mixing[0]}, self-weight {100*mixing[1]:.1f}%): "
          f"test MAE {mixing[3]:.2f} mm")
    print(f"  fitted identity  (self-weight {100*ident[1]:.1f}%):                "
          f"test MAE {ident[3]:.2f} mm")
    print(f"  -> neighbour mixing changes test MAE by "
          f"{mixing[3]-ident[3]:+.2f} mm ({100*(mixing[3]-ident[3])/ident[3]:+.1f}%)")

    # ---------------- E3: adversarial re-initialisation ----------------
    print()
    print("-" * 74)
    print("E3  ADVERSARIAL RE-INITIALISATION")
    print("-" * 74)
    print("train_model.fit_gat starts at self_bias=8.0 (already near identity), so")
    print("its convergence to 11.48 could be an initialisation artifact. Re-fit from")
    print("starting points that FORCE neighbour mixing and see where they land.\n")
    from scipy.optimize import minimize

    def fit_from(start_bias, start_W=1.0, start_a=(0.0, 0.0)):
        g = GraphAttention(adj, n_features=1)
        x0 = np.array([start_W, start_a[0], start_a[1], start_bias])

        def L(params):
            g.set_params(params)
            return loss_of(g, base_tr, y_tr)

        r = minimize(L, x0, method="Nelder-Mead",
                     options={"maxiter": 600, "xatol": 1e-3, "fatol": 1e-3})
        g.set_params(r.x)
        return r.x, r.fun, mae_of(g, base_te, y_te)

    print("  start self_bias -> converged self_bias   train MSE    test MAE")
    conv = []
    for sb0 in [-2.0, 0.0, 2.0, 4.0, 8.0]:
        xf, L, M = fit_from(sb0)
        conv.append((sb0, xf[-1], L, M))
        print(f"  {sb0:14.1f} -> {xf[-1]:17.3f}   {L:9.1f}   {M:8.2f} mm")

    climbed = sum(1 for c in conv if c[1] > 6.0)
    print(f"\n  {climbed}/{len(conv)} adversarial starts converged to self_bias > 6 "
          f"(i.e. back to near-identity)")

    # ---------------- E4: does neighbour information help at all? ----------------
    print()
    print("-" * 74)
    print("E4  MECHANISM - do neighbour features carry usable held-out skill?")
    print("-" * 74)
    print("Bypass the GAT entirely. Fit plain Ridge models per node and compare")
    print("held-out MAE with and without neighbour monsoon signal as an input.\n")

    own_mae, both_mae, nb_mae = [], [], []
    for i in range(n):
        nb = np.where(adj[i])[0]
        nb_feat = X_scaled[:, nb].mean(axis=1, keepdims=True)
        own_feat = X_scaled[:, i:i + 1]
        both = np.hstack([own_feat, nb_feat])

        a_ = Ridge(alpha=1.0).fit(own_feat[tr], Y_all[tr, i])
        b_ = Ridge(alpha=1.0).fit(both[tr], Y_all[tr, i])
        c_ = Ridge(alpha=1.0).fit(nb_feat[tr], Y_all[tr, i])

        own_mae.append(np.mean(np.abs(a_.predict(own_feat[te]) - Y_all[te, i])))
        both_mae.append(np.mean(np.abs(b_.predict(both[te]) - Y_all[te, i])))
        nb_mae.append(np.mean(np.abs(c_.predict(nb_feat[te]) - Y_all[te, i])))

    own_mae, both_mae, nb_mae = map(np.array, (own_mae, both_mae, nb_mae))
    print(f"  own monsoon only            : test MAE {own_mae.mean():7.2f} mm")
    print(f"  own + neighbour-mean monsoon: test MAE {both_mae.mean():7.2f} mm  "
          f"({both_mae.mean()-own_mae.mean():+.2f} mm)")
    print(f"  neighbour-mean monsoon only : test MAE {nb_mae.mean():7.2f} mm  "
          f"({nb_mae.mean()-own_mae.mean():+.2f} mm)")
    helped = int(np.sum(both_mae < own_mae - 1e-9))
    print(f"\n  nodes where adding neighbours HELPED: {helped}/{n}")

    # correlation of own feature with own target
    r_own = np.mean([abs(np.corrcoef(X_scaled[:, i], Y_all[:, i])[0, 1]) for i in range(n)])
    print(f"  mean |corr(own monsoon, own annual)| : {r_own:.3f}")

    print()
    print("=" * 74)
    print("SUMMARY")
    print("=" * 74)
    print(f"E1 degenerate?            : NO  (within-hood spread {within.mean():.0f} mm)")
    print(f"E2 identity a real min?   : lowest test MAE at self_bias={best_mae[0]}")
    print(f"E3 climbs back from mixing: {climbed}/{len(conv)} starts")
    print(f"E4 neighbours add skill?  : {helped}/{n} nodes, "
          f"mean {both_mae.mean()-own_mae.mean():+.2f} mm")
    print()
    print("This is evidence about SUBDIVISION resolution ONLY.")
    print("It is NOT evidence about block/panchayat resolution.")


if __name__ == "__main__":
    main()


# ============================================================================
# E5 - the coarse->fine task the train_model.py comment DESCRIBES but does not
#      implement. Line 196 says the input is the "mean of a node's
#      neighbourhood"; line 208 actually assigns each node its OWN JJAS sum.
#
#      Here the input IS a real spatial aggregate (mean JJAS over the node's
#      real k-NN neighbourhood of real IMD measurements) and the target stays
#      the node's own real annual total. That is a genuine coarse -> fine
#      mapping. Nothing is synthesised: a neighbourhood mean of real
#      measurements is what a coarse-resolution observation physically is.
#
#      Targets remain DISTINCT per node, so attention stays identifiable
#      (this is not the degenerate case).
# ============================================================================
def e5_coarse_to_fine():
    from scipy.optimize import minimize

    print()
    print("=" * 74)
    print("E5  COARSE -> FINE  (the task the comment describes)")
    print("=" * 74)

    d = build()
    n, adj, tr, te = d["n"], d["adj"], d["tr"], d["te"]
    X_scaled, Y_all = d["X_scaled"], d["Y_all"]

    # coarse input: real neighbourhood-mean of real monsoon measurements
    X_coarse = np.zeros_like(X_scaled)
    for i in range(n):
        hood = np.concatenate([[i], np.where(adj[i])[0]])
        X_coarse[:, i] = X_scaled[:, hood].mean(axis=1)

    # non-degeneracy re-check for THIS task
    spread = np.mean(np.std(Y_all, axis=1))
    print(f"\n  target spread across nodes (per year): {spread:.1f} mm  -> not degenerate")
    print(f"  mean |corr(coarse input, own annual)|: "
          f"{np.mean([abs(np.corrcoef(X_coarse[:, i], Y_all[:, i])[0, 1]) for i in range(n)]):.3f}")
    print(f"  (compare own-feature corr from E4  : 0.873)")

    node_models = [Ridge(alpha=1.0).fit(X_coarse[tr, i:i + 1], Y_all[tr, i]) for i in range(n)]

    def base_predict(row):
        return np.array([node_models[i].predict(row[i:i + 1].reshape(1, -1))[0] for i in range(n)])

    base_tr = np.array([base_predict(X_coarse[t]) for t in tr])
    base_te = np.array([base_predict(X_coarse[t]) for t in te])
    y_tr, y_te = Y_all[tr], Y_all[te]

    g = GraphAttention(adj, n_features=1)

    def L(params):
        g.set_params(params)
        return loss_of(g, base_tr, y_tr)

    print("\n  start self_bias -> converged self_bias   self-weight   test MAE")
    results = []
    for sb0 in [-2.0, 0.0, 2.0, 8.0]:
        r = minimize(L, np.array([1.0, 0.0, 0.0, sb0]), method="Nelder-Mead",
                     options={"maxiter": 600, "xatol": 1e-3, "fatol": 1e-3})
        g.set_params(r.x)
        _, attn = g.forward(base_tr[0].reshape(-1, 1))
        sw = float(np.mean(np.diag(attn)))
        M = mae_of(g, base_te, y_te)
        results.append((sb0, r.x[-1], sw, M))
        print(f"  {sb0:14.1f} -> {r.x[-1]:17.3f}   {100*sw:9.1f}%   {M:8.2f} mm")

    # identity reference for this task
    g.set_params(np.array([1.0, 0.0, 0.0, 30.0]))
    ident_mae = mae_of(g, base_te, y_te)
    best = min(results, key=lambda r: r[3])
    print(f"\n  pure identity (no mixing)   : test MAE {ident_mae:8.2f} mm")
    print(f"  best fitted attention       : test MAE {best[3]:8.2f} mm "
          f"(self-weight {100*best[2]:.1f}%)")
    print(f"  -> attention changes MAE by {best[3]-ident_mae:+.2f} mm "
          f"({100*(best[3]-ident_mae)/ident_mae:+.1f}%)")
    return results, ident_mae


if __name__ == "__main__":
    e5_coarse_to_fine()


# ============================================================================
# E6 - THE MECHANISM TEST.
#
# E5 showed attention stays at identity even on a real coarse->fine task.
# Hypothesis for why: the GAT sits DOWNSTREAM of a PER-NODE Ridge backbone
# that has already fitted each node's own target from that node's own history.
# Attention over already-node-specific predictions can only smooth them, and
# smoothing an already-unbiased prediction toward neighbours only adds error.
#
# If that is the reason, then removing the per-node backbone -- one SHARED
# global mapping, so no node can individually fit its own target -- should make
# neighbour attention useful. This is also the regime real block-level
# downscaling is in: individual blocks have no rainfall history to fit a
# per-block model on.
# ============================================================================
def e6_shared_backbone():
    from scipy.optimize import minimize

    print()
    print("=" * 74)
    print("E6  MECHANISM - remove the per-node backbone")
    print("=" * 74)

    d = build()
    n, adj, tr, te = d["n"], d["adj"], d["tr"], d["te"]
    X_scaled, Y_all = d["X_scaled"], d["Y_all"]

    X_coarse = np.zeros_like(X_scaled)
    for i in range(n):
        hood = np.concatenate([[i], np.where(adj[i])[0]])
        X_coarse[:, i] = X_scaled[:, hood].mean(axis=1)

    # ONE shared Ridge for every node (pooled over all nodes and train years).
    # No node can fit its own idiosyncratic level -> mirrors the block-level
    # regime where a block has no individual training history.
    Xp = X_coarse[tr].reshape(-1, 1)
    Yp = Y_all[tr].reshape(-1)
    shared = Ridge(alpha=1.0).fit(Xp, Yp)

    def base_predict(row):
        return shared.predict(row.reshape(-1, 1))

    base_tr = np.array([base_predict(X_coarse[t]) for t in tr])
    base_te = np.array([base_predict(X_coarse[t]) for t in te])
    y_tr, y_te = Y_all[tr], Y_all[te]

    g = GraphAttention(adj, n_features=1)

    def L(params):
        g.set_params(params)
        return loss_of(g, base_tr, y_tr)

    print("\n  start self_bias -> converged self_bias   self-weight   test MAE")
    results = []
    for sb0 in [-2.0, 0.0, 2.0, 8.0]:
        r = minimize(L, np.array([1.0, 0.0, 0.0, sb0]), method="Nelder-Mead",
                     options={"maxiter": 800, "xatol": 1e-3, "fatol": 1e-3})
        g.set_params(r.x)
        _, attn = g.forward(base_tr[0].reshape(-1, 1))
        sw = float(np.mean(np.diag(attn)))
        M = mae_of(g, base_te, y_te)
        results.append((sb0, r.x[-1], sw, M))
        print(f"  {sb0:14.1f} -> {r.x[-1]:17.3f}   {100*sw:9.1f}%   {M:8.2f} mm")

    g.set_params(np.array([1.0, 0.0, 0.0, 30.0]))
    ident_mae = mae_of(g, base_te, y_te)
    best = min(results, key=lambda r: r[3])
    print(f"\n  pure identity (no mixing)   : test MAE {ident_mae:8.2f} mm")
    print(f"  best fitted attention       : test MAE {best[3]:8.2f} mm "
          f"(self-weight {100*best[2]:.1f}%)")
    delta = best[3] - ident_mae
    print(f"  -> attention changes MAE by {delta:+.2f} mm "
          f"({100*delta/ident_mae:+.1f}%)")
    if delta < -0.5:
        print("\n  ATTENTION HELPS once the per-node backbone is removed.")
        print("  -> identity attention is a consequence of the ARCHITECTURE")
        print("     (GAT placed after a per-node fitted model), not of resolution.")
    else:
        print("\n  Attention still does not help even without a per-node backbone.")
    return results, ident_mae

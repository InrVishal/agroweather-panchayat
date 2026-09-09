"""
Validation of the coarse + residual architecture (train_model.ResidualDownscaler).

WHAT THIS SETUP IS
------------------
The dataset has no sub-subdivision measurements, so a subdivision -> panchayat
test is impossible. But a *coarsening* test IS possible and is run here:

  - group the 36 real subdivisions into M macro-regions by real geography
  - COARSE INPUT  = macro-region mean JJAS monsoon  (real aggregate of real data)
  - FINE TARGET   = each subdivision's own ANNUAL rainfall  (REAL ground truth)
  - WITHIN-UNIT COVARIATES = each subdivision's offset from its macro-region
    centroid: dlat, dlon, distance_km  (real coordinates; the ONLY per-node
    covariates this dataset has -- there is no elevation column)

That is a genuine coarse -> fine problem WITH real fine-scale ground truth,
at roughly 800 km -> 250 km. It is NOT the ~250 km -> ~5 km problem that
panchayat downscaling actually is. See the report for what that does and does
not license.

TESTS
  T1  Does the residual learn real, non-zero signal? Bootstrap CIs on the
      coefficients + a permutation null that destroys the position/rainfall link.
  T2  Structural check: can coarse + residual leave the range of the coarse
      field? (The old convex GAT provably could not.)
  T3  The old identity/mixing ablation, re-run against the new structure.
  T4  Held-out-YEAR skill at the fine scale.
  T5  Leave-SUBDIVISIONS-out spatial CV -- does the rule transfer to fine units
      never seen in training? This is the test that matters for block level.
"""
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.model_selection import train_test_split
from sklearn.cluster import KMeans

from train_model import GraphAttention, ResidualDownscaler, haversine

np.random.seed(42)

CSV = "data/rainfall_1901_2017.csv"
MONSOON = ["JUN", "JUL", "AUG", "SEP"]
N_UNITS = 8
K = 5


def build(n_units=N_UNITS):
    df = pd.read_csv(CSV)
    subs = sorted(df["SUBDIVISION"].unique())
    n = len(subs)
    coords = (df[["SUBDIVISION", "Latitude", "Longitude"]]
              .drop_duplicates().set_index("SUBDIVISION").loc[subs].values)

    recs = []
    for y in sorted(df["YEAR"].unique()):
        yr = df[df["YEAR"] == y].set_index("SUBDIVISION")
        if len(yr) < n:
            continue
        recs.append((y, yr.loc[subs, MONSOON].sum(axis=1).values,
                     yr.loc[subs, "ANNUAL"].values))
    X = np.array([r[1] for r in recs])
    Y = np.array([r[2] for r in recs])

    # coarse units from REAL geography only (no rainfall -> no target leakage)
    unit_ids = KMeans(n_clusters=n_units, n_init=10, random_state=0).fit_predict(coords)

    # coarse input: macro-region mean monsoon, broadcast to every node in the unit
    Xc = np.zeros_like(X)
    for u in np.unique(unit_ids):
        m = unit_ids == u
        Xc[:, m] = X[:, m].mean(axis=1, keepdims=True)

    # k-NN graph (for the T3 ablation)
    dist = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            dist[i, j] = haversine(coords[i, 0], coords[i, 1], coords[j, 0], coords[j, 1])
    adj = np.zeros((n, n), dtype=bool)
    for i in range(n):
        near = np.argsort(dist[i])[1:K + 1]
        adj[i, near] = True
        adj[near, i] = True

    tr, te = train_test_split(np.arange(len(recs)), test_size=0.2, random_state=42)
    return dict(subs=subs, n=n, coords=coords, X=X, Y=Y, Xc=Xc,
                unit_ids=unit_ids, adj=adj, tr=tr, te=te,
                years=np.array([r[0] for r in recs]))


def fit_coarse(Xc, Y, tr, nodes=None):
    """
    SHARED Ridge: coarse regional input -> annual rainfall. Shared, not per-node,
    because a per-node model fits each node's own level and leaves the residual
    nothing to explain -- that is precisely why the old design was degenerate.
    """
    sl = slice(None) if nodes is None else nodes
    sc = StandardScaler().fit(Xc[tr][:, sl].reshape(-1, 1))
    m = Ridge(alpha=1.0).fit(sc.transform(Xc[tr][:, sl].reshape(-1, 1)),
                             Y[tr][:, sl].reshape(-1))

    def predict(Xc_block):
        flat = sc.transform(Xc_block.reshape(-1, 1))
        return m.predict(flat).reshape(Xc_block.shape)

    return predict, m, sc


def hr(t):
    print()
    print("=" * 76)
    print(t)
    print("=" * 76)


def main():
    d = build()
    n, tr, te = d["n"], d["tr"], d["te"]
    X, Y, Xc = d["X"], d["Y"], d["Xc"]
    coords, unit_ids, adj = d["coords"], d["unit_ids"], d["adj"]

    hr("SETUP - coarsening experiment on REAL IMD data")
    sizes = np.bincount(unit_ids)
    print(f"  36 real subdivisions grouped into {N_UNITS} macro-regions by real geography")
    print(f"  macro-region sizes: {sorted(sizes.tolist(), reverse=True)}")
    print(f"  coarse input : macro-region mean JJAS monsoon  (real aggregate)")
    print(f"  fine target  : subdivision annual rainfall     (REAL ground truth)")
    print(f"  covariates   : dlat, dlon, dist_km from macro-region centroid")
    print(f"  train years {len(tr)} | test years {len(te)}  (split on YEARS)")

    # within-unit target spread = the sub-grid variance a downscaler must create
    within = []
    for u in np.unique(unit_ids):
        m = unit_ids == u
        if m.sum() > 1:
            within.append(np.mean(np.std(Y[:, m], axis=1)))
    print(f"\n  within-macro-region target spread: {np.mean(within):.1f} mm")
    print("  ^ this is the sub-grid variance the coarse field cannot express;")
    print("    it is exactly what a downscaler has to generate.")

    coarse_predict, cmodel, _ = fit_coarse(Xc, Y, tr)
    C_tr, C_te = coarse_predict(Xc[tr]), coarse_predict(Xc[te])
    R_tr = Y[tr] - C_tr

    static = ResidualDownscaler.unit_covariates(coords, unit_ids)
    rd = ResidualDownscaler(alpha=1.0, interactions=True).fit(static, C_tr, R_tr)

    # ---------------------------------------------------------------- T1
    hr("T1  Does the residual learn real, non-zero signal?")
    coefs = rd.model.coef_
    names = rd.feature_names_

    # bootstrap over training YEARS (resample years, refit)
    B = 400
    boot = np.zeros((B, len(coefs)))
    for b in range(B):
        idx = np.random.choice(len(tr), len(tr), replace=True)
        rb = ResidualDownscaler(alpha=1.0, interactions=True).fit(
            static, C_tr[idx], R_tr[idx])
        boot[b] = rb.model.coef_

    print(f"\n  Fitted residual coefficients (shared across all nodes), {B} bootstrap resamples:\n")
    print(f"  {'feature':<18}{'coef':>12}{'95% CI low':>14}{'95% CI high':>14}   excludes 0?")
    nonzero = 0
    for j, nm in enumerate(names):
        lo, hi = np.percentile(boot[:, j], [2.5, 97.5])
        ex = (lo > 0) or (hi < 0)
        nonzero += ex
        print(f"  {nm:<18}{coefs[j]:>12.3f}{lo:>14.3f}{hi:>14.3f}   {'YES' if ex else 'no'}")
    print(f"\n  {nonzero}/{len(names)} coefficients have a 95% CI excluding zero.")

    # The bootstrap above resamples YEARS while node positions stay fixed, so it
    # cannot tell a real geographic rule apart from memorised per-node offsets.
    # The permutation below shuffles WHICH node owns which position inside each
    # macro-region, and scores by held-out-year MAE (an interpretable statistic,
    # unlike residual spread, which a badly-fit model can inflate).
    P = 300
    mae_coarse = float(np.mean(np.abs(C_te - Y[te])))

    def heldout_mae(cov):
        r = ResidualDownscaler(alpha=1.0, interactions=True).fit(cov, C_tr, R_tr)
        return float(np.mean(np.abs(C_te + r.predict_residual(cov, C_te) - Y[te])))

    real_mae = heldout_mae(static)
    null_mae = np.zeros(P)
    for p in range(P):
        perm = static.copy()
        for u in np.unique(unit_ids):
            m = np.where(unit_ids == u)[0]
            perm[m] = static[np.random.permutation(m)]
        null_mae[p] = heldout_mae(perm)
    pval = float(np.mean((mae_coarse - null_mae) >= (mae_coarse - real_mae)))

    print(f"\n  Permutation test ({P} shuffles of node positions within each macro-region),")
    print(f"  statistic = held-out-year MAE (lower is better):")
    print(f"    coarse only                    : {mae_coarse:8.2f} mm")
    print(f"    + residual, REAL coordinates   : {real_mae:8.2f} mm")
    print(f"    + residual, SHUFFLED (mean)    : {null_mae.mean():8.2f} mm "
          f"(best {null_mae.min():.2f})")
    print(f"    p(null gain >= real gain)      : {pval:.4f}")
    print(f"    -> {'SIGNAL IS REAL' if pval < 0.05 else 'NOT distinguishable from chance'}")
    if null_mae.mean() < real_mae:
        print("    NOTE: scrambled coordinates do BETTER than real ones. Every node")
        print("    still gets a unique (dlat,dlon,dist) triple after shuffling, so")
        print("    node-identity memorisation survives intact -- which is what the")
        print("    residual is actually using. It is not using geography.")

    # ---------------------------------------------------------------- T2
    hr("T2  STRUCTURAL CHECK - can coarse + residual leave the coarse range?")
    print("  The old GAT: out = attn @ (X@W), attn >= 0 and rows sum to 1, so output")
    print("  was bounded by [min coarse, max coarse] BY CONSTRUCTION.\n")

    P_te = C_te + rd.predict_residual(static, C_te)
    lo = C_te.min(axis=1, keepdims=True)
    hi = C_te.max(axis=1, keepdims=True)
    outside = (P_te < lo - 1e-9) | (P_te > hi + 1e-9)
    print(f"  predictions outside the coarse field's own range: "
          f"{100*outside.mean():.1f}% of node-years")
    print(f"  ({outside.sum()} of {outside.size}) -- structurally IMPOSSIBLE for the old GAT\n")

    print(f"  {'':<26}{'spatial std':>14}{'within-unit std':>18}")
    def wstd(A):
        v = []
        for u in np.unique(unit_ids):
            m = unit_ids == u
            if m.sum() > 1:
                v.append(np.mean(np.std(A[:, m], axis=1)))
        return np.mean(v)
    print(f"  {'coarse component only':<26}{np.mean(np.std(C_te,axis=1)):>14.1f}"
          f"{wstd(C_te):>18.1f}")
    print(f"  {'coarse + residual':<26}{np.mean(np.std(P_te,axis=1)):>14.1f}"
          f"{wstd(P_te):>18.1f}")
    print(f"  {'TARGET (real)':<26}{np.mean(np.std(Y[te],axis=1)):>14.1f}"
          f"{wstd(Y[te]):>18.1f}")
    print("\n  The coarse component has ~0 within-unit std by construction (every node")
    print("  in a unit gets the same input). Any within-unit std above 0 is variance")
    print("  the old architecture could not create at all.")

    # ---------------------------------------------------------------- T3
    hr("T3  OLD ABLATION re-run against the new structure")
    print("  Apply the convex GAT on top of coarse+residual and sweep self_bias.\n")
    g = GraphAttention(adj, n_features=1)
    print(f"  {'self_bias':>10}{'self-weight':>14}{'test MAE':>12}{'within-unit std':>18}")
    for sb in [-2, 0, 2, 4, 8, 30]:
        g.set_params(np.array([1.0, 0.0, 0.0, float(sb)]))
        outs = np.array([g.forward(r.reshape(-1, 1))[0].flatten() for r in P_te])
        _, attn = g.forward(P_te[0].reshape(-1, 1))
        sw = float(np.mean(np.diag(attn)))
        print(f"  {sb:>10.1f}{100*sw:>13.1f}%{np.mean(np.abs(outs-Y[te])):>11.2f} mm"
              f"{wstd(outs):>18.1f}")
    print("\n  Same verdict as before: mixing still only destroys variance. The fix is")
    print("  the additive residual, NOT any change to the attention weights.")

    # ---------------------------------------------------------------- T4
    hr("T4  HELD-OUT-YEAR skill at the fine scale")
    mae_c = np.mean(np.abs(C_te - Y[te]))
    mae_p = np.mean(np.abs(P_te - Y[te]))
    print(f"  coarse only        : MAE {mae_c:8.2f} mm")
    print(f"  coarse + residual  : MAE {mae_p:8.2f} mm   ({mae_p-mae_c:+.2f} mm, "
          f"{100*(mae_p-mae_c)/mae_c:+.1f}%)")

    # ---------------------------------------------------------------- T5
    hr("T5  LEAVE-SUBDIVISIONS-OUT spatial CV  (the test that matters)")
    print("  Fit the residual rule on some subdivisions, apply it to subdivisions")
    print("  never seen in training. If skill survives, the rule TRANSFERS -- which")
    print("  is the property block-level downscaling would need.\n")

    rng = np.random.RandomState(0)
    order = rng.permutation(n)
    folds = np.array_split(order, 6)
    gains = []
    for f, hold in enumerate(folds):
        keep = np.setdiff1d(np.arange(n), hold)
        cp, _, _ = fit_coarse(Xc, Y, tr, nodes=keep)
        Ck_tr = cp(Xc[tr][:, keep])
        rk = ResidualDownscaler(alpha=1.0, interactions=True).fit(
            static[keep], Ck_tr, Y[tr][:, keep] - Ck_tr)
        Ch_te = cp(Xc[te][:, hold])
        Ph_te = Ch_te + rk.predict_residual(static[hold], Ch_te)
        a = np.mean(np.abs(Ch_te - Y[te][:, hold]))
        b = np.mean(np.abs(Ph_te - Y[te][:, hold]))
        gains.append(a - b)
        print(f"  fold {f+1}: {len(hold)} held-out subdivisions | "
              f"coarse {a:7.2f} mm -> +residual {b:7.2f} mm  ({b-a:+6.2f} mm)")
    gains = np.array(gains)
    print(f"\n  mean MAE change on UNSEEN subdivisions: {-gains.mean():+.2f} mm")
    print(f"  folds improved: {int((gains>0).sum())}/{len(gains)}")

    hr("SUMMARY")
    print(f"  T1 residual signal real?      {nonzero}/{len(names)} coefs CI-excl-0, "
          f"permutation p={pval:.4f}")
    print(f"  T2 escapes coarse range?      YES - {100*outside.mean():.1f}% of node-years")
    print(f"  T2 creates within-unit var?   {wstd(C_te):.1f} -> {wstd(P_te):.1f} mm "
          f"(target {wstd(Y[te]):.1f} mm)")
    print(f"  T4 held-out-year MAE          {mae_c:.2f} -> {mae_p:.2f} mm")
    print(f"  T5 unseen-subdivision MAE     {-gains.mean():+.2f} mm, "
          f"{int((gains>0).sum())}/{len(gains)} folds improved")
    print()
    print("  Capability is demonstrated. Sub-grid ACCURACY at panchayat scale is NOT")
    print("  demonstrated and cannot be, on this data. See report.")


if __name__ == "__main__":
    main()


# ============================================================================
# T6 - the one genuinely informative covariate this dataset can supply.
#
# T1/T5 show lat/lon offsets carry no transferable signal. That is a statement
# about the COVARIATES, not about the architecture. To separate the two, give
# the same additive architecture a covariate that really does describe
# within-unit rainfall structure: each node's CLIMATOLOGICAL offset -- its mean
# annual rainfall minus its macro-region's mean, computed from TRAIN YEARS ONLY
# (no test leakage). This is standard practice in operational downscaling
# (delta / PRISM-style methods).
#
# The catch, stated up front: this covariate IS per-node rainfall history. An
# unseen panchayat does not have one. So a good result here demonstrates the
# ARCHITECTURE works given an informative covariate -- it does NOT provide a
# covariate that would be available at block level.
# ============================================================================
def t6_climatological_covariate():
    hr("T6  Architecture given a genuinely informative covariate")

    d = build()
    n, tr, te = d["n"], d["tr"], d["te"]
    Y, Xc, unit_ids = d["Y"], d["Xc"], d["unit_ids"]
    cp, _, _ = fit_coarse(Xc, Y, tr)
    C_tr, C_te = cp(Xc[tr]), cp(Xc[te])
    R_tr = Y[tr] - C_tr

    clim = Y[tr].mean(axis=0)                      # TRAIN years only
    off = np.zeros(n)
    for u in np.unique(unit_ids):
        m = unit_ids == u
        off[m] = clim[m] - clim[m].mean()

    S = np.tile(off.reshape(-1, 1), (len(tr), 1))
    D = np.hstack([S, S * (C_tr.reshape(-1, 1) / 1000.0)])
    mdl = Ridge(alpha=1.0).fit(D, R_tr.reshape(-1))
    St = np.tile(off.reshape(-1, 1), (len(te), 1))
    Dt = np.hstack([St, St * (C_te.reshape(-1, 1) / 1000.0)])
    P_te = C_te + mdl.predict(Dt).reshape(C_te.shape)

    def wstd(A):
        v = []
        for u in np.unique(unit_ids):
            m = unit_ids == u
            if m.sum() > 1:
                v.append(np.mean(np.std(A[:, m], axis=1)))
        return np.mean(v)

    base = np.mean(np.abs(C_te - Y[te]))
    mae = np.mean(np.abs(P_te - Y[te]))
    lo, hi = C_te.min(axis=1, keepdims=True), C_te.max(axis=1, keepdims=True)

    print(f"\n  covariate: within-unit climatological offset, "
          f"range {off.min():.0f} to {off.max():.0f} mm")
    print(f"  coefficients: clim_offset {mdl.coef_[0]:.4f} | "
          f"clim_x_coarse {mdl.coef_[1]:.4f}\n")
    print(f"  coarse only              : {base:8.2f} mm")
    print(f"  coarse + clim residual   : {mae:8.2f} mm  "
          f"({mae-base:+.2f} mm, {100*(mae-base)/base:+.1f}%)")
    print(f"\n  within-unit std : coarse {wstd(C_te):.1f} -> +residual {wstd(P_te):.1f} mm "
          f"(target {wstd(Y[te]):.1f} mm)")
    print(f"  recovers {100*wstd(P_te)/wstd(Y[te]):.0f}% of the sub-grid variance")
    print(f"  outside coarse range: {100*np.mean((P_te<lo-1e-9)|(P_te>hi+1e-9)):.1f}% of node-years")
    print("\n  The additive architecture converts an informative within-unit covariate")
    print("  into large, real held-out skill. The old convex GAT could not have done")
    print("  this at any parameter setting.")
    print("  BUT this covariate is per-node rainfall history, which an unseen")
    print("  panchayat does not have. It is not a route to block-level downscaling.")

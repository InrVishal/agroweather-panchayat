"""
Coarse -> fine downscaling experiment on the real IMD 0.25 degree rainfall grid.

    py GRID_RESIDUAL_TEST.py [--coarse-deg 2.0]

The question: can  prediction = coarse_component + residual_component  recover
genuine sub-coarse-unit spatial rainfall variation, and does that recovery
survive being tested on geography the model never saw?

Design
------
Fine unit   : one 0.25 deg IMD grid cell (real observed annual rainfall)
Coarse unit : a D x D degree block of fine cells (D configurable)
Coarsening  : the coarse value is the MEAN of its own fine cells, so the
              experiment is a controlled perfect-model coarsening -- no external
              dataset, no resolution mismatch, no unit-conversion confound.

Models compared
  A  coarse mean broadcast to every fine cell        (oracle coarse baseline)
  B  inverse-distance interpolation of coarse means  (naive spatial downscaler)
  C  Ridge coarse component: coarse JJAS -> coarse annual, broadcast
  D  A + Ridge residual on fine-scale covariates
  E  C + Ridge residual on fine-scale covariates

Validation
  temporal holdout, leave-coarse-units-out, and spatial block CV. The residual is
  a plain Ridge, not a network, so that any recovered signal is attributable to
  the architecture rather than to model capacity.

Nothing here modifies train_model.py, residual_test.py, resolution_test.py or
model_artifacts.npz.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
from scipy import ndimage

EXPERIMENT_VERSION = "grid-residual-1.0.0"
SEED = 20260907
GRID_DIR = os.path.join("data", "imd_grid")

MAX_MISSING_DAYS = 5
MAX_MISSING_JJAS = 2
CELL_KM = 27.6          # ~0.25 deg north-south at Indian latitudes


# ------------------------------------------------------------------ data layer
def load(coarse_deg: float):
    G = np.load(os.path.join(GRID_DIR, "imd_grid_annual.npz"))
    lat, lon, years = G["lat"], G["lon"], G["years"]
    ann, jja = G["annual_sum"], G["jjas_sum"]
    av, jv, diy = G["annual_valid"], G["jjas_valid"], G["days_in_year"]

    ever = (av > 0).any(axis=0)                       # land / in-domain mask

    # Structurally unobserved cells. A handful of border cells (Mizoram /
    # Bangladesh / Myanmar frontier) record exactly 0 mm in more than 100 of the
    # 124 years while their few non-zero years are large -- they sit inside the
    # interpolation domain but have effectively no gauge behind them. A cell whose
    # TYPICAL year records no rain at all is not a dry cell, it is an unobserved
    # one, and leaving it in would feed the downscaler pure artifact.
    # Genuinely arid cells are NOT caught by this: the Kutch coast has occasional
    # rainless years but a median around 400 mm.
    with np.errstate(invalid="ignore"):
        med = np.median(np.where(ever[None], ann, np.nan), axis=0)
    structural_zero = ever & (np.nan_to_num(med, nan=0.0) == 0.0)
    ever = ever & ~structural_zero

    ok = ((diy[:, None, None] - av) <= MAX_MISSING_DAYS) & \
         ((122 - jv) <= MAX_MISSING_JJAS)
    ok &= ever[None]

    LA, LO = np.meshgrid(lat, lon, indexing="ij")
    ci = np.floor((LA - lat[0]) / coarse_deg).astype(int)
    cj = np.floor((LO - lon[0]) / coarse_deg).astype(int)
    coarse_id = ci * 10_000 + cj

    # distance to the edge of the observed domain, in km. In peninsular India this
    # is distance to coast; along the northern land border it is distance to the
    # border. Documented as such rather than called "distance to coast".
    dist_edge = ndimage.distance_transform_edt(ever) * CELL_KM

    dem_path = os.path.join(GRID_DIR, "imd_grid_dem.npz")
    dem = np.load(dem_path) if os.path.exists(dem_path) else None

    return dict(lat=lat, lon=lon, years=years, ann=ann, jja=jja, ok=ok,
                ever=ever, coarse_id=coarse_id, LA=LA, LO=LO,
                dist_edge=dist_edge, dem=dem,
                n_structural_zero=int(structural_zero.sum()))


def build_table(D):
    """Flatten to one row per (year, land cell) that is usable in that year."""
    ok = D["ok"]
    yi, ii, jj = np.nonzero(ok)
    t = dict(
        year=D["years"][yi].astype(np.int32),
        yidx=yi.astype(np.int32),
        cell=(ii * len(D["lon"]) + jj).astype(np.int32),
        lat=D["LA"][ii, jj], lon=D["LO"][ii, jj],
        y=D["ann"][yi, ii, jj].astype(np.float64),
        jjas=D["jja"][yi, ii, jj].astype(np.float64),
        cid=D["coarse_id"][ii, jj].astype(np.int64),
        dist_edge=D["dist_edge"][ii, jj],
    )
    dem = D["dem"]
    if dem is not None:
        for k in ("elev_mean", "elev_std", "elev_relief"):
            t[k] = dem[k][ii, jj].astype(np.float64)
    return t


def coarse_aggregate(t):
    """Per (year, coarse unit) means of the fine cells inside it."""
    key = t["yidx"].astype(np.int64) * 1_000_000 + t["cid"]
    uq, inv = np.unique(key, return_inverse=True)
    n = np.bincount(inv)
    t["coarse_y"] = (np.bincount(inv, weights=t["y"]) / n)[inv]
    t["coarse_jjas"] = (np.bincount(inv, weights=t["jjas"]) / n)[inv]
    t["unit_n"] = n[inv]
    t["unit_key"] = inv
    if "elev_mean" in t:
        em = np.nan_to_num(t["elev_mean"], nan=0.0)
        t["coarse_elev"] = (np.bincount(inv, weights=em) / n)[inv]
    return t


# -------------------------------------------------------------------- features
def covariate_block(t, names, coarse_ref):
    """Assemble the residual design matrix from named fine-scale covariates."""
    cols, used = [], []
    for nm in names:
        if nm not in t:
            continue
        v = np.nan_to_num(np.asarray(t[nm], dtype=np.float64), nan=0.0)
        cols.append(v); used.append(nm)
    if not cols:
        return np.zeros((len(t["y"]), 0)), []
    X = np.column_stack(cols)
    # Interaction with the coarse rainfall level: orographic enhancement scales
    # with how wet the surrounding region is, so a fixed additive offset is the
    # wrong functional form.
    scale = coarse_ref / max(coarse_ref.mean(), 1e-9)
    X = np.hstack([X, X * scale[:, None]])
    return X, used


def coarse_centroids(t):
    """Centroid lat/lon of each coarse unit (geometry only, no target)."""
    uq, inv = np.unique(t["cid"], return_inverse=True)
    n = np.bincount(inv)
    t["coarse_lat"] = (np.bincount(inv, weights=t["lat"]) / n)[inv]
    t["coarse_lon"] = (np.bincount(inv, weights=t["lon"]) / n)[inv]
    return t


# ---------------------------------------------------------------------- models
def ridge_fit(X, y, alpha):
    """Ridge with standardisation, intercept unpenalised. Returns a predictor."""
    mu, sd = X.mean(0), X.std(0)
    sd = np.where(sd < 1e-12, 1.0, sd)
    Z = (X - mu) / sd
    ym = y.mean()
    A = Z.T @ Z + alpha * np.eye(Z.shape[1])
    b = Z.T @ (y - ym)
    w = np.linalg.solve(A, b)

    def predict(Xn):
        return ((Xn - mu) / sd) @ w + ym
    return predict, w, mu, sd


def idw_interpolate(t, tr, te, power=2.0, k=6):
    """Baseline B: inverse-distance interpolation of coarse unit means.

    The coarse field for the year being predicted is an INPUT (that is the whole
    premise of downscaling), so the interpolation sources are that year's own
    coarse unit means. Sourcing them from training years instead would make this
    a temporal extrapolation rather than a spatial baseline -- and, under a
    held-out-year split, would leave no sources at all.
    """
    out = np.empty(te.sum())
    for yi in np.unique(t["yidx"][te]):
        m_te = te & (t["yidx"] == yi)
        m_tr = t["yidx"] == yi
        if m_tr.sum() == 0:
            out[np.searchsorted(np.nonzero(te)[0], np.nonzero(m_te)[0])] = np.nan
            continue
        uq, first = np.unique(t["cid"][m_tr], return_index=True)
        src_lat = t["coarse_lat"][m_tr][first]
        src_lon = t["coarse_lon"][m_tr][first]
        src_val = t["coarse_y"][m_tr][first]
        dlat = t["lat"][m_te][:, None] - src_lat[None, :]
        dlon = (t["lon"][m_te][:, None] - src_lon[None, :]) * \
               np.cos(np.radians(t["lat"][m_te][:, None]))
        d = np.sqrt(dlat ** 2 + dlon ** 2) + 1e-9
        kk = min(k, d.shape[1])
        idx = np.argpartition(d, kk - 1, axis=1)[:, :kk]
        dd = np.take_along_axis(d, idx, 1)
        vv = src_val[idx]
        w = 1.0 / dd ** power
        pos = np.searchsorted(np.nonzero(te)[0], np.nonzero(m_te)[0])
        out[pos] = (w * vv).sum(1) / w.sum(1)
    return out


# ------------------------------------------------------------------- reporting
def metrics(y, pred, coarse, unit_key):
    e = y - pred
    mae, rmse = np.abs(e).mean(), np.sqrt((e ** 2).mean())
    ss_res = (e ** 2).sum()
    ss_coarse = ((y - coarse) ** 2).sum()
    var_expl = 1.0 - ss_res / ss_coarse if ss_coarse > 0 else np.nan

    def within_std(v):
        n = np.bincount(unit_key)
        m = np.bincount(unit_key, weights=v) / n
        return np.sqrt(((v - m[unit_key]) ** 2).sum() / len(v))

    return dict(mae=mae, rmse=rmse, var_expl=var_expl,
                pred_within_std=within_std(pred), target_within_std=within_std(y))


def fmt(name, m, extra=""):
    return (f"{name:<34} {m['mae']:>8.2f} {m['rmse']:>9.2f} "
            f"{m['pred_within_std']:>11.1f} {m['var_expl']*100:>9.1f}%  {extra}")


# ------------------------------------------------------------------------ folds
def temporal_folds(t, rng, frac=0.2):
    yrs = np.unique(t["year"])
    te_years = rng.choice(yrs, size=max(1, int(len(yrs) * frac)), replace=False)
    te = np.isin(t["year"], te_years)
    return [(~te, te)], te_years


def spatial_unit_folds(t, rng, k=5):
    uq = np.unique(t["cid"])
    perm = rng.permutation(len(uq))
    folds = []
    for f in range(k):
        hold = uq[perm[f::k]]
        te = np.isin(t["cid"], hold)
        folds.append((~te, te))
    return folds


def spatial_block_folds(t, block_deg=5.0, k=5):
    """Contiguous geographic super-blocks, so neighbours cannot leak across folds."""
    bi = np.floor((t["lat"] - t["lat"].min()) / block_deg).astype(int)
    bj = np.floor((t["lon"] - t["lon"].min()) / block_deg).astype(int)
    bid = bi * 1000 + bj
    uq = np.unique(bid)
    folds = []
    for f in range(k):
        hold = uq[f::k]
        te = np.isin(bid, hold)
        if te.sum() and (~te).sum():
            folds.append((~te, te))
    return folds


# -------------------------------------------------------------------------- run
def run_experiment(t, folds, cov_names, alpha, label, coarse_kind="A"):
    """Fit D or E across folds; return pooled out-of-sample metrics."""
    yy, pp, cc, uu = [], [], [], []
    coefs = []
    used = list(cov_names)
    for tr, te in folds:
        if tr.sum() == 0 or te.sum() == 0:
            continue
        if coarse_kind == "A":
            base_tr, base_te = t["coarse_y"][tr], t["coarse_y"][te]
        else:
            pc, _, _, _ = ridge_fit(t["coarse_jjas"][tr][:, None],
                                    t["coarse_y"][tr], 1.0)
            base_tr = pc(t["coarse_jjas"][tr][:, None])
            base_te = pc(t["coarse_jjas"][te][:, None])
        Xtr, used = covariate_block({k: v[tr] for k, v in t.items()},
                                    cov_names, base_tr)
        Xte, _ = covariate_block({k: v[te] for k, v in t.items()},
                                 cov_names, base_te)
        if Xtr.shape[1] == 0:
            pred_te = base_te
        else:
            f, w, _, _ = ridge_fit(Xtr, t["y"][tr] - base_tr, alpha)
            pred_te = base_te + f(Xte)
            coefs.append(w)
        yy.append(t["y"][te]); pp.append(pred_te)
        cc.append(t["coarse_y"][te]); uu.append(t["unit_key"][te])
    y = np.concatenate(yy); p = np.concatenate(pp)
    c = np.concatenate(cc); u = np.concatenate(uu)
    _, u = np.unique(u, return_inverse=True)
    m = metrics(y, p, c, u)
    m["label"] = label
    m["coef"] = np.mean(coefs, axis=0) if coefs else np.array([])
    m["used"] = used
    m["pred"] = p; m["y"] = y; m["coarse"] = c
    return m


def permutation_test(t, folds, cov_names, target_cov, alpha, n_perm, rng):
    """Spatially scramble one covariate, preserving its distribution."""
    real = run_experiment(t, folds, cov_names, alpha, "real")["mae"]
    cells = np.unique(t["cell"])
    idx_of = {c: i for i, c in enumerate(cells)}
    cell_pos = np.array([idx_of[c] for c in t["cell"]])
    null = []
    for _ in range(n_perm):
        t2 = dict(t)
        perm = rng.permutation(len(cells))
        for nm in ([target_cov] if isinstance(target_cov, str) else target_cov):
            if nm not in t:
                continue
            per_cell = np.zeros(len(cells))
            per_cell[cell_pos] = t[nm]              # cell-constant covariate
            t2[nm] = per_cell[perm][cell_pos]
        null.append(run_experiment(t2, folds, cov_names, alpha, "perm")["mae"])
    null = np.array(null)
    # p = P(scrambled does at least as WELL as real). Low p  -> the real covariate
    # beat almost every scramble, so it carries transferable spatial signal.
    # High p -> scrambling did not hurt (or helped): no transferable signal.
    p = (np.sum(null <= real) + 1) / (len(null) + 1)
    return real, null, p


# ------------------------------------------------------------------------ main
BASE_COVS = ["elev_mean", "elev_std", "elev_relief", "elev_anom",
             "dist_edge", "dlat", "dlon"]


def _num(m):
    return {k: float(v) for k, v in m.items()
            if isinstance(v, (int, float, np.floating))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coarse-deg", type=float, default=2.0)
    ap.add_argument("--alpha", type=float, default=10.0)
    ap.add_argument("--n-perm", type=int, default=30)
    ap.add_argument("--out", default="grid_residual_results.json")
    args = ap.parse_args()
    rng = np.random.default_rng(SEED)

    print("=" * 78)
    print("COARSE -> FINE DOWNSCALING ON THE REAL IMD 0.25 deg GRID")
    print(f"version {EXPERIMENT_VERSION} | seed {SEED} | coarse unit "
          f"{args.coarse_deg} deg | ridge alpha {args.alpha}")
    print("=" * 78)

    D = load(args.coarse_deg)
    t = build_table(D)
    t = coarse_centroids(t)
    t = coarse_aggregate(t)
    has_dem = "elev_mean" in t

    # Derived covariates are materialised as real columns so that the permutation
    # test can actually scramble them. Computing them inside the design matrix
    # would leave them untouched by permutation and fake a "no signal" result.
    t["dlat"] = t["lat"] - t["coarse_lat"]
    t["dlon"] = t["lon"] - t["coarse_lon"]
    if has_dem:
        t["elev_anom"] = np.nan_to_num(t["elev_mean"], nan=0.0) - t["coarse_elev"]

    n_cells = len(np.unique(t["cell"]))
    n_units = len(np.unique(t["cid"]))
    base_all = metrics(t["y"], t["coarse_y"], t["coarse_y"], t["unit_key"])
    print(f"\nfine cells (land)      : {n_cells:,}")
    print(f"coarse units           : {n_units:,}  "
          f"({t['unit_n'].mean():.1f} fine cells per unit)")
    print(f"years                  : {t['year'].min()} - {t['year'].max()}")
    print(f"usable cell-years      : {len(t['y']):,}")
    print(f"DEM covariates         : "
          f"{'ETOPO 2022 60s' if has_dem else 'NOT AVAILABLE'}")
    print(f"target within-unit std : {base_all['target_within_std']:.1f} mm"
          "   <- the variance a downscaler must recover")

    covs = list(BASE_COVS)
    if not has_dem:
        covs = [c for c in covs if not c.startswith("elev")]

    results = {}
    hdr = f"{'model':<34} {'MAE':>8} {'RMSE':>9} {'pred w/in':>11} {'var expl':>10}"

    # ---------------------------------------------------------- temporal holdout
    print("\n" + "=" * 78)
    print("A. TEMPORAL HOLDOUT  (held-out years; every cell was seen in training)")
    print("=" * 78)
    tfolds, te_years = temporal_folds(t, rng)
    print(f"held-out years ({len(te_years)}): "
          f"{sorted(int(y) for y in te_years)}\n")
    tr, te = tfolds[0]
    _, uk = np.unique(t["unit_key"][te], return_inverse=True)
    print(hdr)
    print("-" * 78)

    mA = metrics(t["y"][te], t["coarse_y"][te], t["coarse_y"][te], uk)
    print(fmt("A  coarse mean (oracle)", mA)); results["A_coarse_mean"] = _num(mA)

    predB = idw_interpolate(t, tr, te)
    mB = metrics(t["y"][te], predB, t["coarse_y"][te], uk)
    print(fmt("B  IDW interpolation of coarse", mB)); results["B_idw"] = _num(mB)

    pc, _, _, _ = ridge_fit(t["coarse_jjas"][tr][:, None], t["coarse_y"][tr], 1.0)
    mC = metrics(t["y"][te], pc(t["coarse_jjas"][te][:, None]),
                 t["coarse_y"][te], uk)
    print(fmt("C  Ridge coarse (JJAS->annual)", mC)); results["C_ridge_coarse"] = _num(mC)

    mD = run_experiment(t, tfolds, covs, args.alpha, "D", coarse_kind="A")
    print(fmt("D  coarse mean + residual", mD))
    results["D_coarse_plus_residual"] = _num(mD)

    mE = run_experiment(t, tfolds, covs, args.alpha, "E", coarse_kind="C")
    print(fmt("E  Ridge coarse + residual", mE))
    results["E_ridgecoarse_plus_residual"] = _num(mE)
    print(f"\ncovariates: {covs}")
    print(f"target within-unit std (held-out): {mA['target_within_std']:.1f} mm")

    # ------------------------------------------------------------ spatial holdout
    print("\n" + "=" * 78)
    print("B. SPATIAL HOLDOUT  (locations never seen during training)")
    print("=" * 78)
    print(hdr)
    print("-" * 78)

    sfolds = spatial_unit_folds(t, rng, k=5)
    mDs = run_experiment(t, sfolds, covs, args.alpha, "D-units", coarse_kind="A")
    print(fmt("D  leave-coarse-units-out (5f)", mDs))
    results["D_leave_units_out"] = _num(mDs)

    bfolds = spatial_block_folds(t, block_deg=5.0, k=5)
    mDb = run_experiment(t, bfolds, covs, args.alpha, "D-blocks", coarse_kind="A")
    print(fmt("D  spatial block CV (5 deg)", mDb))
    results["D_spatial_block_cv"] = _num(mDb)

    yy, cc, uu = [], [], []
    for tr2, te2 in bfolds:
        yy.append(t["y"][te2]); cc.append(t["coarse_y"][te2])
        uu.append(t["unit_key"][te2])
    _, ub = np.unique(np.concatenate(uu), return_inverse=True)
    mAb = metrics(np.concatenate(yy), np.concatenate(cc), np.concatenate(cc), ub)
    print(fmt("A  coarse mean, same blocks", mAb))
    results["A_coarse_spatial_block"] = _num(mAb)

    # ---------------------------------------------------------------- permutation
    print("\n" + "=" * 78)
    print(f"C. PERMUTATION TESTS  ({args.n_perm} spatial scrambles each,")
    print("   scored on held-out MAE under spatial block CV)")
    print("=" * 78)
    print(f"{'covariate':<16} {'real MAE':>9} {'scrambled':>10} {'best scr':>9} "
          f"{'p':>7}  verdict")
    print("-" * 78)
    perm_rows = {}
    for cov in covs:
        real, null, p = permutation_test(t, bfolds, covs, cov, args.alpha,
                                         args.n_perm,
                                         np.random.default_rng(SEED + 7))
        if p <= 0.05:
            verdict = "real better"
        elif p >= 0.95:
            verdict = "SCRAMBLED BETTER"
        else:
            verdict = "indistinguishable"
        print(f"{cov:<16} {real:>9.2f} {null.mean():>10.2f} {null.min():>9.2f} "
              f"{p:>7.3f}  {verdict}")
        perm_rows[cov] = dict(real_mae=float(real), null_mean=float(null.mean()),
                              null_min=float(null.min()), p=float(p),
                              verdict=verdict)
    results["permutation"] = perm_rows
    print("\np = P(scrambled MAE <= real MAE) over the permutations.")
    print("  p <= 0.05 : the real covariate beat almost every scramble -> real signal")
    print("  p >= 0.95 : scrambling did not hurt -> no transferable spatial signal")

    # ------------------------------------------------------------- structural
    print("\n" + "=" * 78)
    print("D. STRUCTURAL DIAGNOSTICS  (capability, not correctness)")
    print("=" * 78)
    p_, y_, c_ = mD["pred"], mD["y"], mD["coarse"]
    lo, hi = c_.min(), c_.max()
    outside = float(((p_ < lo) | (p_ > hi)).mean())
    print(f"coarse component range (held-out) : {lo:,.1f} .. {hi:,.1f} mm")
    print(f"predictions outside that range    : {100*outside:.2f}%")
    print(f"target within-unit std            : {mD['target_within_std']:.1f} mm")
    print(f"prediction within-unit std        : {mD['pred_within_std']:.1f} mm")
    print("\nThe additive residual is not a convex combination, so unlike the GAT it")
    print("CAN leave the coarse range. Capability is not correctness -- the held-out")
    print("MAE and the permutation tests above are what decide correctness.")
    results["range_test"] = dict(coarse_min=float(lo), coarse_max=float(hi),
                                 frac_outside=outside)

    # ------------------------------------------- is there any signal to recover?
    print("\n" + "=" * 78)
    print("E. WHERE THE CEILING IS  (persistent offset vs. transferable covariate)")
    print("=" * 78)
    print("The within-unit deviation of a cell has two parts: a PERSISTENT offset")
    print("(this cell is reliably wetter than its neighbourhood) and year-to-year")
    print("noise. Only the persistent part is predictable at all -- and it is only")
    print("useful for a NEW location if a covariate can predict it there.\n")

    dev = t["y"] - t["coarse_y"]
    cells, cinv = np.unique(t["cell"], return_inverse=True)
    tr0, te0 = tfolds[0]

    # persistent offset per cell, estimated from TRAINING YEARS ONLY
    nsum = np.bincount(cinv[tr0], minlength=len(cells))
    dsum = np.bincount(cinv[tr0], weights=dev[tr0], minlength=len(cells))
    delta = np.where(nsum > 0, dsum / np.maximum(nsum, 1), 0.0)

    pred_oracle = t["coarse_y"][te0] + delta[cinv[te0]]
    _, uk2 = np.unique(t["unit_key"][te0], return_inverse=True)
    mO = metrics(t["y"][te0], pred_oracle, t["coarse_y"][te0], uk2)
    print(hdr)
    print("-" * 78)
    print(fmt("A  coarse mean (reference)", mA))
    print(fmt("F  coarse + per-cell offset*", mO))
    print("\n* uses each cell's OWN history. Not available for a location with no")
    print("  record -- which is exactly the panchayat case. It is the CEILING on")
    print("  what any fine-scale correction could achieve here, not a usable model.")
    results["F_percell_offset_oracle"] = _num(mO)

    # what fraction of the persistent offset can covariates predict for UNSEEN cells?
    print("\nCan the covariates predict that persistent offset at a location the")
    print("model has never seen?  (offset regressed on covariates, spatial block CV)")
    cell_lat = np.zeros(len(cells)); cell_lon = np.zeros(len(cells))
    cell_lat[cinv] = t["lat"]; cell_lon[cinv] = t["lon"]
    Xc = []
    for nm in covs:
        v = np.zeros(len(cells))
        v[cinv] = np.nan_to_num(np.asarray(t[nm], dtype=np.float64), nan=0.0)
        Xc.append(v)
    Xc = np.column_stack(Xc)

    bi = np.floor((cell_lat - cell_lat.min()) / 5.0).astype(int)
    bj = np.floor((cell_lon - cell_lon.min()) / 5.0).astype(int)
    bid = bi * 1000 + bj
    ub = np.unique(bid)
    yhat = np.full(len(cells), np.nan)
    for f in range(5):
        hold = np.isin(bid, ub[f::5])
        if hold.all() or not hold.any():
            continue
        pf, _, _, _ = ridge_fit(Xc[~hold], delta[~hold], args.alpha)
        yhat[hold] = pf(Xc[hold])
    ok_m = ~np.isnan(yhat)
    ss_res = ((delta[ok_m] - yhat[ok_m]) ** 2).sum()
    ss_tot = ((delta[ok_m] - delta[ok_m].mean()) ** 2).sum()
    r2 = 1 - ss_res / ss_tot
    print(f"   persistent offset  std : {delta[ok_m].std():>8.1f} mm")
    print(f"   predicted offset   std : {yhat[ok_m].std():>8.1f} mm")
    print(f"   correlation(real, pred): {np.corrcoef(delta[ok_m], yhat[ok_m])[0,1]:>8.3f}")
    print(f"   out-of-sample R^2      : {r2:>8.3f}   "
          f"({'NEGATIVE - worse than the mean' if r2 < 0 else ''})")
    results["persistent_offset"] = dict(
        offset_std=float(delta[ok_m].std()), pred_std=float(yhat[ok_m].std()),
        corr=float(np.corrcoef(delta[ok_m], yhat[ok_m])[0, 1]), r2_spatial_cv=float(r2))

    results["meta"] = dict(version=EXPERIMENT_VERSION, seed=SEED,
                           coarse_deg=args.coarse_deg, alpha=args.alpha,
                           n_perm=args.n_perm, covariates=covs,
                           n_cells=int(n_cells), n_units=int(n_units),
                           n_rows=int(len(t["y"])), has_dem=bool(has_dem),
                           python=sys.version.split()[0], numpy=np.__version__,
                           held_out_years=[int(x) for x in sorted(te_years)])
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1)
    print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

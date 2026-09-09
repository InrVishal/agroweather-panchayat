"""
Terrain x monsoon-flow transferability experiment.

    py TERRAIN_FLOW_TEST.py [--coarse-deg 2.0] [--n-perm 20] [--nonlinear]

Hypothesis under test -- NOT "elevation predicts rainfall", but:

    Given the direction of the monsoon flow, terrain ORIENTATION and terrain
    GEOMETRY create physically meaningful windward/leeward and upslope/downwind
    rainfall differences that explain residual structure inside coarse units.

Everything reusable is imported from GRID_RESIDUAL_TEST rather than reimplemented:
the data loader, coarse aggregation, Ridge, IDW baseline, metric definitions, the
three fold generators, the fold-wise experiment runner and the permutation test.
No new rainfall or DEM acquisition happens here.

STRICTLY EXCLUDED from every model (identity-leakage guard): latitude, longitude,
dlat, dlon, cell id, coarse-unit id, administrative id, per-cell rainfall history,
and any target-derived statistic.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

import GRID_RESIDUAL_TEST as G

EXPERIMENT_VERSION = "terrain-flow-1.0.0"
SEED = G.SEED
GRID_DIR = G.GRID_DIR

DEG_M = 111_320.0          # metres per degree latitude
EPS = 1e-9

# ---- feature groups ------------------------------------------------------
# Terrain only -- no flow information. This is the control that answers
# "do flow-relative features add anything beyond terrain?"
TERRAIN_COVS = ["elev_mean", "elev_std", "elev_relief", "slope_mag", "laplacian"]

# Flow-relative -- every one requires the wind field to be defined.
FLOW_COVS = ["aspect_cos", "aspect_sin", "upslope", "w_orog", "curv_flow",
             "upwind_rise_50", "upwind_rise_100", "land_fetch"]

BANNED = {"lat", "lon", "dlat", "dlon", "cell", "cid", "yidx", "year",
          "coarse_lat", "coarse_lon", "coarse_y", "coarse_jjas", "coarse_elev",
          "unit_key", "unit_n", "y", "jjas", "dist_edge"}


# ==========================================================================
# terrain-flow field construction
# ==========================================================================
def build_fields(lat, lon, elev, ever, flow_u, flow_v):
    """Derive terrain-flow fields on the 0.25 deg grid. Returns dict of 2-D arrays."""
    nlat, nlon = elev.shape
    step = float(lat[1] - lat[0])

    # Ocean / no-land cells are treated as 0 m (sea level) for gradient purposes.
    # That is physically right at a coastline -- the terrain really does drop to
    # sea level -- and it is what makes coastal orographic slope meaningful.
    e = np.where(np.isfinite(elev), elev, 0.0).astype(np.float64)

    dy = step * DEG_M                                    # metres per cell, north
    dx = step * DEG_M * np.cos(np.radians(lat))[:, None]  # metres per cell, east

    # first derivatives (m per m)
    ge = np.gradient(e, axis=1) / dx
    gn = np.gradient(e, axis=0) / dy
    slope_mag = np.hypot(ge, gn)

    # second derivatives for curvature
    exx = np.gradient(ge, axis=1) / dx
    eyy = np.gradient(gn, axis=0) / dy
    exy = np.gradient(ge, axis=0) / dy
    laplacian = exx + eyy

    # flow unit vector (eastward fu, northward fv)
    speed = np.hypot(flow_u, flow_v)
    fu = flow_u / np.maximum(speed, EPS)
    fv = flow_v / np.maximum(speed, EPS)

    # Core orographic quantities.
    #   upslope > 0  : terrain RISES along the flow  -> windward
    #   upslope < 0  : terrain FALLS along the flow  -> leeward
    upslope = ge * fu + gn * fv                    # m per m
    cross = ge * (-fv) + gn * fu                   # cross-flow slope component
    # orientation only, independent of steepness: cos / sin of the angle between
    # the terrain gradient and the flow direction
    aspect_cos = upslope / (slope_mag + EPS)
    aspect_sin = cross / (slope_mag + EPS)
    # orographic vertical velocity proxy (m/s): how fast air is forced to rise
    w_orog = speed * upslope
    # second directional derivative along the flow: terrain curving upward
    # along the flow concentrates ascent
    curv_flow = fu * fu * exx + 2.0 * fu * fv * exy + fv * fv * eyy

    def sample_upwind(dist_km):
        """Elevation gain between a point dist_km upwind and this cell."""
        dlat = -fv * dist_km / 111.32
        dlon = -fu * dist_km / (111.32 * np.maximum(
            np.cos(np.radians(lat))[:, None], 0.2))
        ii = np.rint((np.add.outer(lat, np.zeros(nlon)) + dlat - lat[0]) / step)
        jj = np.rint((np.add.outer(np.zeros(nlat), lon) + dlon - lon[0]) / step)
        ii = np.clip(ii, 0, nlat - 1).astype(int)
        jj = np.clip(jj, 0, nlon - 1).astype(int)
        return e - e[ii, jj]

    upwind_rise_50 = sample_upwind(50.0)
    upwind_rise_100 = sample_upwind(100.0)

    # Land fetch: distance travelled over land, measured UPWIND along the flow
    # until leaving the observed domain. Directional, unlike the isotropic
    # distance-to-edge covariate that already failed its permutation test.
    fetch = np.zeros_like(e)
    STEP_KM, MAX_KM = 25.0, 1500.0
    alive = ever.copy()
    for s in range(1, int(MAX_KM / STEP_KM) + 1):
        d = s * STEP_KM
        dlat = -fv * d / 111.32
        dlon = -fu * d / (111.32 * np.maximum(np.cos(np.radians(lat))[:, None], 0.2))
        ii = np.rint((np.add.outer(lat, np.zeros(nlon)) + dlat - lat[0]) / step)
        jj = np.rint((np.add.outer(np.zeros(nlat), lon) + dlon - lon[0]) / step)
        inside = (ii >= 0) & (ii < nlat) & (jj >= 0) & (jj < nlon)
        ii = np.clip(ii, 0, nlat - 1).astype(int)
        jj = np.clip(jj, 0, nlon - 1).astype(int)
        still = inside & ever[ii, jj] & alive
        fetch = np.where(still, d, fetch)
        alive = still
        if not alive.any():
            break

    return dict(slope_mag=slope_mag, laplacian=laplacian,
                aspect_cos=aspect_cos, aspect_sin=aspect_sin,
                upslope=upslope, w_orog=w_orog, curv_flow=curv_flow,
                upwind_rise_50=upwind_rise_50, upwind_rise_100=upwind_rise_100,
                land_fetch=fetch, flow_speed=speed, flow_u=flow_u, flow_v=flow_v)


def attach(t, D, fields):
    """Add the terrain-flow fields to the row table, indexed by cell."""
    nlon = len(D["lon"])
    ii = (t["cell"] // nlon).astype(int)
    jj = (t["cell"] % nlon).astype(int)
    for k, v in fields.items():
        t[k] = np.nan_to_num(v[ii, jj].astype(np.float64), nan=0.0,
                             posinf=0.0, neginf=0.0)
    return t


def load_all(coarse_deg):
    D = G.load(coarse_deg)
    flow_path = os.path.join(GRID_DIR, "imd_grid_flow.npz")
    if not os.path.exists(flow_path):
        raise SystemExit(f"{flow_path} not found -- run prepare_flow.py first")
    F = np.load(flow_path)
    dem = D["dem"]
    if dem is None:
        raise SystemExit("DEM missing -- run prepare_dem.py first")
    fields = build_fields(D["lat"], D["lon"], dem["elev_mean"], D["ever"],
                          F["flow_u"].astype(np.float64),
                          F["flow_v"].astype(np.float64))
    t = G.build_table(D)
    t = G.coarse_centroids(t)
    t = G.coarse_aggregate(t)
    t = attach(t, D, fields)
    return D, t, fields


# ==========================================================================
# leakage audit
# ==========================================================================
def leakage_audit(t, covs):
    print("\n" + "=" * 78)
    print("LEAKAGE AUDIT")
    print("=" * 78)
    banned_used = [c for c in covs if c in BANNED]
    print(f"banned features present in the model: "
          f"{banned_used if banned_used else 'NONE'}")
    if banned_used:
        raise SystemExit("identity feature leaked into the covariate set")
    print("\ncorrelation of each covariate with raw coordinates and with the")
    print("coarse-unit mean rainfall (a high |r| with a coordinate is allowed for a")
    print("physical field, but it must still survive spatial holdout):\n")
    print(f"{'covariate':<18} {'r(lat)':>8} {'r(lon)':>8} {'r(coarse rain)':>15}")
    print("-" * 78)
    rows = {}
    for c in covs:
        v = np.asarray(t[c], dtype=np.float64)
        nnan = int(np.isnan(v).sum())
        if nnan:
            # 17 coastal cells have land_frac == 0: the 60" DEM found no
            # above-sea-level sample inside them although IMD's rainfall analysis
            # covers them. Filling at 0 m (sea level) is the physically correct
            # value there, and is what the model already does.
            print(f"   [{c}: {nnan} rows ({100*nnan/len(v):.2f}%) with no DEM "
                  f"sample -> filled at 0 m sea level]")
            v = np.nan_to_num(v, nan=0.0)
        if np.std(v) < 1e-12:
            print(f"{c:<18} {'constant':>8}")
            rows[c] = dict(r_lat=None, r_lon=None, r_coarse=None)
            continue
        rl = float(np.corrcoef(v, t["lat"])[0, 1])
        ro = float(np.corrcoef(v, t["lon"])[0, 1])
        rc = float(np.corrcoef(v, t["coarse_y"])[0, 1])
        flag = "  <-- high" if max(abs(rl), abs(ro)) > 0.7 else ""
        print(f"{c:<18} {rl:>8.3f} {ro:>8.3f} {rc:>15.3f}{flag}")
        rows[c] = dict(r_lat=rl, r_lon=ro, r_coarse=rc)
    return rows


# ==========================================================================
# main
# ==========================================================================
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coarse-deg", type=float, default=2.0)
    ap.add_argument("--alpha", type=float, default=10.0)
    ap.add_argument("--n-perm", type=int, default=20)
    ap.add_argument("--nonlinear", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out_path = args.out or f"terrain_flow_results_{args.coarse_deg:g}deg.json"
    rng = np.random.default_rng(SEED)

    print("=" * 78)
    print("TERRAIN x MONSOON-FLOW TRANSFERABILITY TEST")
    print(f"version {EXPERIMENT_VERSION} | seed {SEED} | coarse unit "
          f"{args.coarse_deg} deg | ridge alpha {args.alpha}")
    print("=" * 78)

    D, t, fields = load_all(args.coarse_deg)
    n_cells = len(np.unique(t["cell"]))
    n_units = len(np.unique(t["cid"]))
    base_all = G.metrics(t["y"], t["coarse_y"], t["coarse_y"], t["unit_key"])
    print(f"\nfine cells (land)      : {n_cells:,}  "
          f"({D['n_structural_zero']} structurally-unobserved excluded)")
    print(f"coarse units           : {n_units:,}  "
          f"({t['unit_n'].mean():.1f} fine cells per unit)")
    print(f"usable cell-years      : {len(t['y']):,}  "
          f"({t['year'].min()}-{t['year'].max()})")
    print(f"target within-unit std : {base_all['target_within_std']:.1f} mm")
    print(f"\nflow field: NCEP/NCAR R1 850 hPa JJAS climatology 1981-2010, "
          f"speed {fields['flow_speed'].min():.1f}-{fields['flow_speed'].max():.1f} m/s")
    print(f"upslope range  : {fields['upslope'].min():+.4f} .. "
          f"{fields['upslope'].max():+.4f} m/m")
    print(f"w_orog range   : {fields['w_orog'].min():+.3f} .. "
          f"{fields['w_orog'].max():+.3f} m/s")

    ALL = TERRAIN_COVS + FLOW_COVS
    leak = leakage_audit(t, ALL)

    # ---- folds, shared by every model so comparisons are like-for-like -----
    tfolds, te_years = G.temporal_folds(t, rng)
    sfolds = G.spatial_unit_folds(t, rng, k=5)
    bfolds = G.spatial_block_folds(t, block_deg=5.0, k=5)

    results = {}
    hdr = (f"{'model':<38} {'MAE':>8} {'RMSE':>9} {'pred w/in':>10} "
           f"{'var expl':>9}")

    def coarse_ref(folds):
        yy, cc, uu = [], [], []
        for tr, te in folds:
            yy.append(t["y"][te]); cc.append(t["coarse_y"][te])
            uu.append(t["unit_key"][te])
        _, u = np.unique(np.concatenate(uu), return_inverse=True)
        return G.metrics(np.concatenate(yy), np.concatenate(cc),
                         np.concatenate(cc), u)

    for name, folds in (("TEMPORAL HOLDOUT (held-out years)", tfolds),
                        ("LEAVE-COARSE-UNITS-OUT (5 fold)", sfolds),
                        ("SPATIAL BLOCK CV (5 deg blocks)", bfolds)):
        print("\n" + "=" * 78)
        print(name)
        print("=" * 78)
        print(hdr)
        print("-" * 78)
        key = name.split()[0].lower()

        mA = coarse_ref(folds)
        print(G.fmt("A  coarse-only baseline", mA))
        results[f"{key}_A_coarse"] = G._num(mA)

        if folds is tfolds:
            tr, te = folds[0]
            _, uk = np.unique(t["unit_key"][te], return_inverse=True)
            mE = G.metrics(t["y"][te], G.idw_interpolate(t, tr, te),
                           t["coarse_y"][te], uk)
        else:
            yy, pp, cc, uu = [], [], [], []
            for tr, te in folds:
                yy.append(t["y"][te]); pp.append(G.idw_interpolate(t, tr, te))
                cc.append(t["coarse_y"][te]); uu.append(t["unit_key"][te])
            _, u = np.unique(np.concatenate(uu), return_inverse=True)
            mE = G.metrics(np.concatenate(yy), np.concatenate(pp),
                           np.concatenate(cc), u)
        print(G.fmt("E  IDW interpolation", mE))
        results[f"{key}_E_idw"] = G._num(mE)

        for tag, covs in (("B  coarse + elevation/terrain", TERRAIN_COVS),
                          ("C  coarse + terrain-flow", FLOW_COVS),
                          ("D  coarse + elevation + flow", ALL)):
            m = G.run_experiment(t, folds, covs, args.alpha, tag, coarse_kind="A")
            d_coarse = m["mae"] - mA["mae"]
            d_idw = m["mae"] - mE["mae"]
            print(G.fmt(tag, m, f"dA {d_coarse:+7.2f}  dIDW {d_idw:+7.2f}"))
            r = G._num(m)
            r["delta_vs_coarse"] = float(d_coarse)
            r["delta_vs_idw"] = float(d_idw)
            results[f"{key}_{tag.split()[0]}"] = r

    # ---- permutation tests, under spatial block CV ------------------------
    print("\n" + "=" * 78)
    print(f"PERMUTATION TESTS  ({args.n_perm} spatial scrambles per feature,")
    print("   full feature set D, scored on held-out MAE under spatial block CV)")
    print("=" * 78)
    print(f"{'covariate':<18} {'real MAE':>9} {'scrambled':>10} {'best scr':>9} "
          f"{'delta':>8} {'p':>7}  verdict")
    print("-" * 78)
    perm = {}
    for cov in ALL:
        real, null, p = G.permutation_test(
            t, bfolds, ALL, cov, args.alpha, args.n_perm,
            np.random.default_rng(SEED + 7))
        verdict = ("real better" if p <= 0.05 else
                   "SCRAMBLED BETTER" if p >= 0.95 else "indistinguishable")
        print(f"{cov:<18} {real:>9.2f} {null.mean():>10.2f} {null.min():>9.2f} "
              f"{real-null.mean():>+8.2f} {p:>7.3f}  {verdict}")
        perm[cov] = dict(real_mae=float(real), null_mean=float(null.mean()),
                         null_min=float(null.min()),
                         delta=float(real - null.mean()), p=float(p),
                         verdict=verdict)
    results["permutation"] = perm
    print("\np = P(scrambled MAE <= real MAE).  p<=0.05 real signal; p>=0.95 none.")

    # ---- one controlled nonlinear formulation -----------------------------
    if args.nonlinear:
        print("\n" + "=" * 78)
        print("CONTROLLED NONLINEAR FORMULATION (single fixed config, no search)")
        print("=" * 78)
        try:
            from sklearn.tree import DecisionTreeRegressor
        except ImportError:
            print("sklearn unavailable -- skipped")
        else:
            yy, pp, cc, uu = [], [], [], []
            for tr, te in bfolds:
                Xtr = np.column_stack([t[c][tr] for c in ALL])
                Xte = np.column_stack([t[c][te] for c in ALL])
                base_tr, base_te = t["coarse_y"][tr], t["coarse_y"][te]
                mdl = DecisionTreeRegressor(max_depth=4, min_samples_leaf=2000,
                                            random_state=SEED)
                mdl.fit(Xtr, t["y"][tr] - base_tr)
                yy.append(t["y"][te]); pp.append(base_te + mdl.predict(Xte))
                cc.append(t["coarse_y"][te]); uu.append(t["unit_key"][te])
            _, u = np.unique(np.concatenate(uu), return_inverse=True)
            mN = G.metrics(np.concatenate(yy), np.concatenate(pp),
                           np.concatenate(cc), u)
            mA = coarse_ref(bfolds)
            print(hdr); print("-" * 78)
            print(G.fmt("A  coarse-only baseline", mA))
            print(G.fmt("N  depth-4 tree residual", mN,
                        f"dA {mN['mae']-mA['mae']:+7.2f}"))
            r = G._num(mN); r["delta_vs_coarse"] = float(mN["mae"] - mA["mae"])
            results["nonlinear_tree_spatial_block"] = r

    results["meta"] = dict(
        version=EXPERIMENT_VERSION, seed=SEED, coarse_deg=args.coarse_deg,
        alpha=args.alpha, n_perm=args.n_perm,
        terrain_covs=TERRAIN_COVS, flow_covs=FLOW_COVS,
        n_cells=int(n_cells), n_units=int(n_units), n_rows=int(len(t["y"])),
        target_within_std=float(base_all["target_within_std"]),
        leakage=leak, python=sys.version.split()[0], numpy=np.__version__,
        flow_source="NCEP/NCAR R1 850hPa JJAS LTM 1981-2010",
        held_out_years=[int(x) for x in sorted(te_years)])
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=1)
    print(f"\nwrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

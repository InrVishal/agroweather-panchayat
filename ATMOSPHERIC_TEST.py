"""
Atmospheric-state phase: does time-varying atmosphere make fine-scale rainfall
structure transferable to unseen locations and unseen times?

    py ATMOSPHERIC_TEST.py

THIS IS HISTORICAL ATMOSPHERIC-STATE SPATIAL GENERALISATION. NOT FORECASTING.
Reanalysis fields are same-time analyses, not forecasts. No result here may be
described as forecast skill.

THE HYPOTHESIS
  Four phases of covariates failed, all of them time-invariant geography times a
  1981-2010 mean wind. The measured failure mode was regime dependence: a model
  fitted on the Western Ghats was 383 mm worse than nothing on the interior.
  If the orographic response depends on the moisture, speed and direction of the
  air arriving ON THE DAY, then the day's atmospheric state should supply the
  missing regime information. That is the only claim being tested.

WHAT IS DELIBERATELY NOT DONE
  No latitude, longitude, station identity, station history, station climatology,
  administrative identity or target-derived statistic. No per-region models. No
  hyperparameter search. No tuning against held-out blocks or the test years.
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

import GRID_RESIDUAL_TEST as G

STATIONS = os.path.join("data", "ksndmc", "ksndmc_daily_jjas.npz")
ATMOS = os.path.join("data", "atmos", "ncep_daily_karnataka.npz")

TERRAIN = ["elev_mean", "elev_std", "elev_relief", "slope_mag", "laplacian"]
ATMOS_RAW = ["u850", "v850", "w500", "q850", "t850", "z500", "pwat", "slp", "speed"]
# The heart of the hypothesis: terrain evaluated against the DAY's flow.
ATMOS_OROG = ["upslope_day", "w_orog_day", "qflux_orog", "curv_day", "aspect_cos_day"]
ATMOSPHERIC = ATMOS_RAW + ATMOS_OROG

BANNED = {"lat", "lon", "code", "station", "gp_code", "district", "cell",
          "obs_station", "obs_year", "obs_doy", "obs_rain", "y", "coarse",
          "grad_e", "grad_n", "hess_xx", "hess_yy", "hess_xy", "day", "year", "doy"}

GHATS = {"Uttara Kannada", "Dakshina Kannada", "Udupi", "Kodagu",
         "Chikmagalur", "Chikkamagaluru", "Shimoga", "Shivamogga", "Hassan"}


# ------------------------------------------------------------------ load/match
def load():
    S = np.load(STATIONS, allow_pickle=False)
    A = np.load(ATMOS, allow_pickle=False)

    lat, lon = S["lat"], S["lon"]
    ns = len(lat)

    # global day axis
    ay, ad = A["year"].astype(int), A["doy"].astype(int)
    akey = ay * 1000 + ad
    okey = S["obs_year"].astype(int) * 1000 + S["obs_doy"].astype(int)
    days = np.unique(okey[np.isin(okey, akey)])
    dpos = {k: i for i, k in enumerate(days)}
    apos = {k: i for i, k in enumerate(akey)}
    nd = len(days)

    # dense rainfall matrix, NaN where not observed -- never zero-filled
    R = np.full((ns, nd), np.nan, np.float32)
    keep = np.isin(okey, days)
    R[S["obs_station"][keep], [dpos[k] for k in okey[keep]]] = S["obs_rain"][keep]

    # nearest 2.5 deg cell per station (lat DESCENDS)
    ai = np.abs(A["lat"][None, :] - lat[:, None]).argmin(1)
    aj = np.abs(A["lon"][None, :] - lon[:, None]).argmin(1)
    tsel = np.array([apos[k] for k in days])

    F = {}
    for nm in ["u850", "v850", "w500", "q850", "t850", "z500", "pwat", "slp"]:
        F[nm] = A[nm][tsel][:, ai, aj].T.astype(np.float32)     # (station, day)

    # model precipitation on its own Gaussian grid -> mm/day
    pi = np.abs(A["prate_lat"][None, :] - lat[:, None]).argmin(1)
    pj = np.abs(A["prate_lon"][None, :] - lon[:, None]).argmin(1)
    coarse = (A["prate"][tsel][:, pi, pj].T * 86400.0).astype(np.float32)

    return S, A, R, F, coarse, days, lat, lon


def build_features(S, F, coarse):
    """Per (station, day) features. Terrain is static; the interactions are not."""
    u, v = F["u850"], F["v850"]
    speed = np.hypot(u, v)
    eps = 1e-9
    fu, fv = u / np.maximum(speed, eps), v / np.maximum(speed, eps)

    ge = S["grad_e"][:, None]
    gn = S["grad_n"][:, None]
    slope = S["slope_mag"][:, None]

    X = dict(F)
    X["speed"] = speed
    # Same V.grad(h) formulation as TERRAIN_FLOW_TEST, with the DAY's wind
    # instead of a 40-year climatology. This is the whole experiment.
    X["upslope_day"] = ge * fu + gn * fv
    X["w_orog_day"] = speed * X["upslope_day"]
    X["qflux_orog"] = F["q850"] * X["w_orog_day"]
    X["aspect_cos_day"] = X["upslope_day"] / (slope + eps)
    X["curv_day"] = (fu * fu * S["hess_xx"][:, None]
                     + 2.0 * fu * fv * S["hess_xy"][:, None]
                     + fv * fv * S["hess_yy"][:, None])
    for nm in TERRAIN:
        X[nm] = np.repeat(S[nm][:, None], u.shape[1], axis=1).astype(np.float32)
    return X


# ------------------------------------------------------------------- modelling
def design(X, covs, rows, base):
    cols = [np.nan_to_num(X[c][rows], nan=0.0).astype(np.float64) for c in covs]
    if not cols:
        return np.zeros((len(base), 0))
    M = np.column_stack(cols)
    scale = base / max(np.abs(base).mean(), 1e-9)
    return np.hstack([M, M * scale[:, None]])


def base_of(y, c, tr, te, kind):
    """Coarse component, calibrated on TRAINING data only where applicable."""
    if kind == "raw":
        return c[tr], c[te]
    if kind == "offset":
        d = (y[tr] - c[tr]).mean()
        return c[tr] + d, c[te] + d
    A = np.column_stack([c[tr], np.ones(tr.sum())])
    w, *_ = np.linalg.lstsq(A, y[tr], rcond=None)
    return A @ w, np.column_stack([c[te], np.ones(te.sum())]) @ w


def fit_predict(X, y, c, folds, covs, alpha, base_kind="linear"):
    yy, pp, cc, ii = [], [], [], []
    for tr, te in folds:
        if tr.sum() < 100 or te.sum() < 10:
            continue
        b_tr, b_te = base_of(y, c, tr, te, base_kind)
        Xtr = design(X, covs, tr, b_tr)
        Xte = design(X, covs, te, b_te)
        if Xtr.shape[1] == 0:
            pred = b_te
        else:
            f, *_ = G.ridge_fit(Xtr, y[tr] - b_tr, alpha)
            pred = b_te + f(Xte)
        # rainfall cannot be negative; applied identically to every model
        pp.append(np.maximum(pred, 0.0))
        yy.append(y[te]); cc.append(b_te); ii.append(np.nonzero(te)[0])
    if not yy:
        return None
    yv = np.concatenate(yy); pv = np.concatenate(pp)
    e = yv - pv
    return dict(n=len(yv), mae=float(np.abs(e).mean()),
                rmse=float(np.sqrt((e ** 2).mean())), bias=float(e.mean()),
                corr=float(np.corrcoef(yv, pv)[0, 1]),
                y=yv, pred=pv, rows=np.concatenate(ii))


def idw_daily(R, lat, lon, tr_st, rows_s, rows_d, k=6, power=2.0):
    """Model E: for each held-out station-day, interpolate from TRAINING stations
    observed on that same day.

    A STATION IS NEVER A SOURCE FOR ITSELF. Under a spatial split that happens
    automatically, because the held-out station is absent from training. Under a
    TEMPORAL split every station appears in training on other days, so without an
    explicit self-exclusion each test station becomes its own zero-distance
    neighbour and IDW simply returns the answer. Before this guard existed the
    temporal holdout reported MAE 0.010 and correlation 1.000 -- which is what
    exposed the bug.
    """
    src = np.nonzero(tr_st)[0]
    if len(src) < k + 1:
        return np.full(len(rows_s), np.nan)
    dlat = lat[rows_s][:, None] - lat[src][None, :]
    dlon = (lon[rows_s][:, None] - lon[src][None, :]) * np.cos(np.radians(lat[rows_s][:, None]))
    d = np.sqrt(dlat ** 2 + dlon ** 2)
    # exclude self-matches by STATION INDEX, not by distance
    d = np.where(src[None, :] == rows_s[:, None], np.inf, d) + 1e-9
    idx = np.argpartition(d, min(k * 3, d.shape[1] - 1), axis=1)[:, :k * 3]
    dd = np.take_along_axis(d, idx, 1)
    vals = R[src[idx], rows_d[:, None]]
    w = np.where(np.isfinite(vals) & np.isfinite(dd), 1.0 / dd ** power, 0.0)
    vals = np.nan_to_num(vals, nan=0.0)
    s = w.sum(1)
    return np.where(s > 0, (w * vals).sum(1) / np.maximum(s, 1e-12), np.nan)


# ----------------------------------------------------------------------- folds
def blocks_of(lat, lon, deg):
    return (np.floor(lat / deg).astype(int) * 10000
            + np.floor(lon / deg).astype(int))


def hdr(t):
    print("\n" + "=" * 78); print(t); print("=" * 78)


def show(name, m, ref=None):
    if m is None:
        print(f"{name:<36} (insufficient data)"); return
    d = "" if ref is None else f"{m['mae']-ref:>+9.3f}"
    print(f"{name:<36}{m['mae']:>9.3f}{m['rmse']:>9.2f}{m['bias']:>9.3f}"
          f"{m['corr']:>8.3f}{d}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--alpha", type=float, default=10.0)
    ap.add_argument("--block-deg", type=float, default=0.5)
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--perm", type=int, default=20)
    ap.add_argument("--out", default="atmospheric_results.json")
    a = ap.parse_args()
    rng = np.random.default_rng(G.SEED)

    hdr("ATMOSPHERIC-STATE PHASE  --  historical spatial generalisation, NOT forecasting")
    S, A, R, F, coarse_m, days, lat, lon = load()
    X = build_features(S, F, coarse_m)
    ns, nd = R.shape
    print(f"stations {ns:,}   days {nd:,}   "
          f"years {days.min()//1000}-{days.max()//1000}  (JJAS only)")

    ok = np.isfinite(R)
    rs, rd = np.nonzero(ok)
    y = R[rs, rd].astype(np.float64)
    c = np.clip(coarse_m[rs, rd].astype(np.float64), 0, None)
    print(f"station-days {len(y):,}   zeros {100*(y==0).mean():.1f}%   "
          f"mean {y.mean():.2f} mm   max {y.max():.1f}")
    print(f"NCEP prate at stations: mean {c.mean():.2f} mm/day  "
          f"corr with gauge {np.corrcoef(y, c)[0,1]:.3f}")

    Xr = {k: v[rs, rd].astype(np.float64) for k, v in X.items()}
    yr_of = (days // 1000)[rd]

    bad = sorted(set(TERRAIN + ATMOSPHERIC) & BANNED)
    if bad:
        raise SystemExit(f"LEAKAGE: banned covariates present: {bad}")

    hdr("1. LEAKAGE AUDIT   (a physical field may correlate with geography;"
        " it must still transfer)")
    print(f"{'covariate':<18}{'r(lat)':>9}{'r(lon)':>9}{'r(coarse)':>11}"
          f"{'r(target)':>11}")
    print("-" * 60)
    la, lo = lat[rs], lon[rs]
    leak = {}
    for nm in TERRAIN + ATMOSPHERIC:
        v = Xr[nm]
        if v.std() < 1e-12:
            print(f"{nm:<18}{'constant':>9}"); continue
        r = [float(np.corrcoef(v, z)[0, 1]) for z in (la, lo, c, y)]
        leak[nm] = r
        print(f"{nm:<18}{r[0]:>9.3f}{r[1]:>9.3f}{r[2]:>11.3f}{r[3]:>11.3f}")

    # ------------------------------------------------------------ fold builders
    blk = blocks_of(lat, lon, a.block_deg)
    ub = np.unique(blk)
    bfold_st = np.zeros(ns, int)
    for b, f in zip(ub, rng.permutation(len(ub)) % a.folds):
        bfold_st[blk == b] = f
    cell = blocks_of(lat, lon, 0.25)
    uc = np.unique(cell)
    cfold_st = np.zeros(ns, int)
    for cc_, f in zip(uc, rng.permutation(len(uc)) % a.folds):
        cfold_st[cell == cc_] = f
    isg = np.array([d in GHATS for d in S["district"]])

    sblocks = [(bfold_st[rs] != i, bfold_st[rs] == i) for i in range(a.folds)]
    scells = [(cfold_st[rs] != i, cfold_st[rs] == i) for i in range(a.folds)]
    TR_Y, TE_Y = yr_of <= 2020, yr_of >= 2023
    temporal = [(TR_Y, TE_Y)]
    spatiotemporal = [((bfold_st[rs] != i) & TR_Y, (bfold_st[rs] == i) & TE_Y)
                      for i in range(a.folds)]

    print(f"\n{a.block_deg} deg blocks: {len(ub)}   0.25 deg cells: {len(uc)}")
    print(f"Ghats/coastal stations {int(isg.sum())}, interior {int((~isg).sum())}")
    print(f"temporal split (declared in the plan): train <=2020 "
          f"({int(TR_Y.sum()):,} rows), test >=2023 ({int(TE_Y.sum()):,} rows)")

    MODELS = [("A0 coarse only (NCEP prate)", [], "raw"),
              ("A1 coarse + offset", [], "offset"),
              ("A2 coarse recalibrated", [], "linear"),
              ("B  + terrain (control)", TERRAIN, "linear"),
              ("C  + atmospheric state", ATMOSPHERIC, "linear"),
              ("D  + terrain + atmosphere", TERRAIN + ATMOSPHERIC, "linear")]

    results = {}
    for label, folds in (("2. SPATIAL BLOCK HOLDOUT", sblocks),
                         ("3. LEAVE-CELL-OUT", scells),
                         ("4. TEMPORAL HOLDOUT (train<=2020, test>=2023)", temporal),
                         ("5. SPATIOTEMPORAL HOLDOUT (unseen block AND unseen year)",
                          spatiotemporal)):
        hdr(label)
        print(f"{'model':<36}{'MAE':>9}{'RMSE':>9}{'bias':>9}{'corr':>8}{'vs A2':>9}")
        print("-" * 80)
        ms = {}
        for nm, covs, bk in MODELS:
            ms[nm.split()[0]] = fit_predict(Xr, y, c, folds, covs, a.alpha, bk)
        ref = ms["A2"]["mae"]
        for nm, _, _ in MODELS:
            show(nm, ms[nm.split()[0]], ref)
        # IDW
        pe, ye = [], []
        for tr, te in folds:
            tr_st = np.zeros(ns, bool)
            tr_st[np.unique(rs[tr])] = True
            p = idw_daily(R, lat, lon, tr_st, rs[te], rd[te])
            m = np.isfinite(p)
            pe.append(p[m]); ye.append(y[te][m])
        pv, yv = np.concatenate(pe), np.concatenate(ye)
        e = yv - pv
        E = dict(n=len(yv), mae=float(np.abs(e).mean()),
                 rmse=float(np.sqrt((e**2).mean())), bias=float(e.mean()),
                 corr=float(np.corrcoef(yv, pv)[0, 1]))
        show("E  IDW from training gauges", E, ref)
        ms["E"] = E
        best = min((ms[k]["mae"], k) for k in ("B", "C", "D") if ms[k])
        # The honest reference is the BEST baseline, not a chosen one. Here the
        # raw coarse field beats its own calibration, because calibration
        # minimises squared error while MAE is reported on a 57%-zero target.
        bb = min((ms[k]["mae"], k) for k in ("A0", "A1", "A2"))
        print(f"\n  best model {best[1]}: vs A2 {best[0]-ref:+.3f}   "
              f"vs BEST baseline {bb[1]} {best[0]-bb[0]:+.3f}   "
              f"vs IDW {best[0]-E['mae']:+.3f}")
        print(f"  atmosphere beyond terrain (D - B): "
              f"{ms['D']['mae']-ms['B']['mae']:+.3f} mm/day")
        results[label] = {k: {kk: vv for kk, vv in v.items()
                              if isinstance(vv, (int, float))}
                          for k, v in ms.items() if v}

    # ---------------------------------------------------------------- region
    hdr("6. LEAVE-REGION-OUT")
    print(f"{'held out':<20}{'model':<14}{'MAE':>9}{'vs A2':>9}")
    print("-" * 54)
    reg = {}
    for rlab, mask in (("Ghats + coast", isg), ("interior", ~isg)):
        te = mask[rs]
        folds = [(~te, te)]
        ma = fit_predict(Xr, y, c, folds, [], a.alpha, "linear")
        md = fit_predict(Xr, y, c, folds, TERRAIN + ATMOSPHERIC, a.alpha, "linear")
        mb = fit_predict(Xr, y, c, folds, TERRAIN, a.alpha, "linear")
        if ma is None:
            continue
        for nm, m in (("A2 coarse", ma), ("B terrain", mb), ("D terr+atmos", md)):
            print(f"{rlab:<20}{nm:<14}{m['mae']:>9.3f}{m['mae']-ma['mae']:>+9.3f}")
        reg[rlab] = dict(A2=ma["mae"], B=mb["mae"], D=md["mae"], n=int(te.sum()))

    # ----------------------------------------------------------- permutation
    hdr(f"7. PERMUTATION ({a.perm} draws, spatial block CV)")
    print("spatial scramble = shuffle the covariate ACROSS STATIONS (destroys the")
    print("space-covariate link); temporal shuffle = shuffle whole DAYS (destroys")
    print("the time-covariate link, which is what this phase is actually testing).")
    print(f"\n{'covariate':<18}{'mode':<10}{'real':>9}{'scrambled':>11}{'diff':>9}"
          f"{'p':>8}  verdict")
    print("-" * 78)
    ALL = TERRAIN + ATMOSPHERIC
    real = fit_predict(Xr, y, c, sblocks, ALL, a.alpha)["mae"]
    perms = {}
    day_of = rd
    for cov in ["w_orog_day", "qflux_orog", "upslope_day", "q850", "pwat",
                "w500", "u850", "speed"]:
        for mode in ("spatial", "temporal"):
            null = []
            for _ in range(a.perm):
                X2 = dict(Xr)
                if mode == "spatial":
                    p = rng.permutation(ns)
                    X2[cov] = X[cov][p[rs], rd]
                else:
                    p = rng.permutation(nd)
                    X2[cov] = X[cov][rs, p[day_of]]
                X2[cov] = np.nan_to_num(X2[cov], nan=0.0).astype(np.float64)
                null.append(fit_predict(X2, y, c, sblocks, ALL, a.alpha)["mae"])
            null = np.array(null)
            pval = (np.sum(null <= real) + 1) / (len(null) + 1)
            v = ("real better" if pval <= 0.05 else
                 "SCRAMBLED BETTER" if pval >= 0.95 else "no signal")
            print(f"{cov:<18}{mode:<10}{real:>9.3f}{null.mean():>11.3f}"
                  f"{real-null.mean():>+9.3f}{pval:>8.3f}  {v}")
            perms[f"{cov}:{mode}"] = dict(real=float(real),
                                          scrambled=float(null.mean()),
                                          diff=float(real - null.mean()),
                                          p=float(pval))

    # --------------------------------------------------------- regime analysis
    hdr("8. ATMOSPHERIC REGIME ANALYSIS  (regimes defined from PREDICTORS ONLY)")
    mA = fit_predict(Xr, y, c, sblocks, [], a.alpha)
    mB = fit_predict(Xr, y, c, sblocks, TERRAIN, a.alpha)
    mD = fit_predict(Xr, y, c, sblocks, TERRAIN + ATMOSPHERIC, a.alpha)
    o = mD["rows"]
    ea = np.abs(mA["y"] - mA["pred"]); eb = np.abs(mB["y"] - mB["pred"])
    ed = np.abs(mD["y"] - mD["pred"])
    spd = Xr["speed"][o]; q = Xr["q850"][o]; w = Xr["w500"][o]
    up = Xr["upslope_day"][o]
    bearing = np.degrees(np.arctan2(Xr["u850"][o], Xr["v850"][o])) % 360.0
    print(f"{'regime':<30}{'n':>9}{'MAE A2':>9}{'MAE B':>9}{'MAE D':>9}"
          f"{'D-A2':>8}{'D-B':>8}")
    print("-" * 82)
    regimes = [
        ("flow speed low  (<p33)", spd < np.percentile(spd, 33)),
        ("flow speed high (>p67)", spd > np.percentile(spd, 67)),
        ("moist  q850 > p67", q > np.percentile(q, 67)),
        ("dry    q850 < p33", q < np.percentile(q, 33)),
        ("ascent  omega500 < 0", w < 0),
        ("subsid. omega500 > 0", w > 0),
        ("westerly flow (225-315)", (bearing >= 225) & (bearing < 315)),
        ("other flow direction", ~((bearing >= 225) & (bearing < 315))),
        ("windward  upslope_day>0", up > 0),
        ("leeward   upslope_day<0", up < 0),
    ]
    regd = {}
    for nm, m in regimes:
        if m.sum() < 50:
            continue
        print(f"{nm:<30}{int(m.sum()):>9}{ea[m].mean():>9.3f}{eb[m].mean():>9.3f}"
              f"{ed[m].mean():>9.3f}{ed[m].mean()-ea[m].mean():>+8.3f}"
              f"{ed[m].mean()-eb[m].mean():>+8.3f}")
        regd[nm] = dict(n=int(m.sum()), A2=float(ea[m].mean()),
                        B=float(eb[m].mean()), D=float(ed[m].mean()))

    hdr("9. DOES THE MODEL HELP WHERE STATIC TERRAIN FAILED?")
    gain = eb - ed
    print(f"station-days where atmosphere beats terrain-only: "
          f"{100*(gain>0).mean():.1f}%")
    st_of = rs[o]
    ug, inv = np.unique(st_of, return_inverse=True)
    per = np.bincount(inv, weights=gain) / np.bincount(inv)
    print(f"stations helped                                 : "
          f"{100*(per>0).mean():.1f}%")
    srt = np.sort(per)[::-1]
    tot = per.sum()
    for f in (0.01, 0.05, 0.10):
        k = max(1, int(len(srt) * f))
        print(f"  top {100*f:>4.0f}% of stations account for "
              f"{100*srt[:k].sum()/tot if tot else float('nan'):>7.1f}% of the gain")

    out = dict(version="atmospheric-1.0.0", seed=G.SEED,
               stations=int(ns), days=int(nd), station_days=int(len(y)),
               years=[int(days.min()//1000), int(days.max()//1000)],
               coarse="NCEP/NCAR R1 prate (model precipitation, not ground truth)",
               atmos_resolution_deg=2.5,
               leakage=leak, results=results, regions=reg,
               permutations=perms, regimes=regd,
               helped_stations=float((per > 0).mean()))
    json.dump(out, open(a.out, "w"), indent=2, default=float)
    print(f"\nwrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

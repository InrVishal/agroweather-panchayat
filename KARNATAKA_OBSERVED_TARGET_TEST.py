"""
Karnataka observed-target experiment: does the terrain-flow hypothesis that
failed against the IMD gridded target succeed against real gauge observations?

    py KARNATAKA_OBSERVED_TARGET_TEST.py

THE QUESTION

  Three phases of covariate work failed against the IMD 0.25 deg gridded target.
  That target is Shepard inverse-distance interpolation from at most 4 gauges
  within 1.5 degrees, over a network averaging ~2,600 stations/year -- so about
  59% of cells contain no gauge at all in a given year, and much of its sub-cell
  structure is interpolation geometry rather than observed rainfall.

  This experiment re-runs the SAME hypothesis, with the SAME features and the
  SAME estimator, against 3,504 real rain gauges. If the physics now transfers,
  the earlier failure was an artifact of the target. If it still fails, the
  physics genuinely does not carry transferable fine-scale information.

WHAT IS DELIBERATELY NOT DONE
  No new covariate is invented. No latitude, longitude, station identity,
  station history or target-derived feature is used. No per-region model is
  fitted. Nothing is tuned against the held-out blocks.

THIS IS HISTORICAL SPATIAL GENERALISATION, NOT FORECASTING.
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

import GRID_RESIDUAL_TEST as G
import TERRAIN_FLOW_TEST as T

DATA = os.path.join("data", "ksndmc", "ksndmc_stations_2023.npz")

# Exactly the feature sets from the failed experiment. Nothing added.
TERRAIN = list(T.TERRAIN_COVS)          # elev_mean, elev_std, elev_relief, slope_mag, laplacian
FLOW = list(T.FLOW_COVS)                # aspect_*, upslope, w_orog, curv_flow, upwind_rise_*, land_fetch
BANNED = set(T.BANNED) | {"district", "taluk", "kgis", "rain", "coarse", "station"}

# Coastal and Western Ghats districts, used only to define held-out REGIONS.
# They are never a model input.
GHATS = {"UDUPI", "DAKSHINA KANNADA", "UTTARA KANNADA", "KODAGU",
         "CHIKKAMAGALURU", "SHIVAMOGGA", "HASSAN"}


def load():
    d = np.load(DATA, allow_pickle=False)
    t = {k: d[k] for k in d.files}
    t["y"] = t["rain"].astype(np.float64)
    t["coarse_y"] = t["coarse"].astype(np.float64)
    _, t["unit_key"] = np.unique(t["cell"], return_inverse=True)
    t["yidx"] = np.zeros(len(t["y"]), int)
    return t


def leakage_audit(t, covs):
    """Refuse to run if a banned feature reached the covariate set."""
    bad = sorted(set(covs) & BANNED)
    if bad:
        raise SystemExit(f"LEAKAGE: banned covariates present: {bad}")
    print(f"\n{'covariate':<18}{'r(lat)':>9}{'r(lon)':>9}{'r(coarse)':>11}"
          f"{'min':>11}{'max':>11}")
    print("-" * 70)
    for nm in covs:
        v = np.nan_to_num(t[nm], nan=0.0)
        if v.std() < 1e-12:
            print(f"{nm:<18}{'constant':>9}")
            continue
        rl = np.corrcoef(v, t["lat"])[0, 1]
        ro = np.corrcoef(v, t["lon"])[0, 1]
        rc = np.corrcoef(v, t["coarse_y"])[0, 1]
        print(f"{nm:<18}{rl:>9.3f}{ro:>9.3f}{rc:>11.3f}{v.min():>11.4g}{v.max():>11.4g}")
    print("A physical field may correlate with geography -- the Ghats really are")
    print("in the west -- but it must still survive spatial holdout.")


def spatial_blocks(t, block_deg, k, rng):
    """k-fold CV over contiguous geographic blocks. Never a random station split."""
    bi = np.floor(t["lat"] / block_deg).astype(int)
    bj = np.floor(t["lon"] / block_deg).astype(int)
    key = bi * 10000 + bj
    uq = np.unique(key)
    assign = rng.permutation(len(uq)) % k
    fold = np.zeros(len(key), int)
    for b, a in zip(uq, assign):
        fold[key == b] = a
    return [(fold != i, fold == i) for i in range(k)], len(uq)


def cell_folds(t, k, rng):
    """Leave whole 0.25 deg cells out: the unseen-location case."""
    uq = np.unique(t["cell"])
    assign = rng.permutation(len(uq)) % k
    fold = np.zeros(len(t["cell"]), int)
    for c, a in zip(uq, assign):
        fold[t["cell"] == c] = a
    return [(fold != i, fold == i) for i in range(k)]


def idw_stations(t, tr, te, power=2.0, k=6):
    """Model E: IDW from TRAINING STATION OBSERVATIONS.

    Fundamentally different from the IDW baseline in the gridded experiment.
    There, the target had itself been produced by inverse-distance interpolation,
    so IDW was reproducing the target's own generating process. Here the target
    is a direct gauge reading and IDW is an honest competing predictor: for each
    held-out station, interpolate from training gauges only. The held-out
    station's own value is never available to it.
    """
    slat, slon, sval = t["lat"][tr], t["lon"][tr], t["y"][tr]
    qlat, qlon = t["lat"][te], t["lon"][te]
    dlat = qlat[:, None] - slat[None, :]
    dlon = (qlon[:, None] - slon[None, :]) * np.cos(np.radians(qlat[:, None]))
    d = np.sqrt(dlat ** 2 + dlon ** 2) + 1e-9
    kk = min(k, d.shape[1])
    idx = np.argpartition(d, kk - 1, axis=1)[:, :kk]
    dd = np.take_along_axis(d, idx, 1)
    w = 1.0 / dd ** power
    return (w * sval[idx]).sum(1) / w.sum(1)


def base_of(t, tr, te, kind):
    """The coarse component, optionally calibrated on TRAINING data only.

    The raw IMD cell value sits about 127 mm above the gauge mean, so a model
    that merely absorbs that offset in its intercept would beat the raw coarse
    baseline while containing no spatial information whatever. 'offset' and
    'linear' give the baseline that same freedom, which is what makes the
    terrain comparison honest -- and strictly harder.
    """
    c_tr, c_te = t["coarse_y"][tr], t["coarse_y"][te]
    if kind == "raw":
        return c_tr, c_te
    if kind == "offset":
        d = (t["y"][tr] - c_tr).mean()
        return c_tr + d, c_te + d
    if kind == "linear":
        A = np.column_stack([c_tr, np.ones(len(c_tr))])
        w, *_ = np.linalg.lstsq(A, t["y"][tr], rcond=None)
        return A @ w, np.column_stack([c_te, np.ones(len(c_te))]) @ w
    raise ValueError(kind)


def run(t, folds, covs, alpha, label, base_kind="linear"):
    """Fit coarse + ridge(covariates) fold-wise; pooled out-of-sample metrics."""
    yy, pp, cc, uu, ii = [], [], [], [], []
    coefs = []
    for tr, te in folds:
        if tr.sum() == 0 or te.sum() == 0:
            continue
        base_tr, base_te = base_of(t, tr, te, base_kind)
        Xtr, used = G.covariate_block({k: v[tr] for k, v in t.items()
                                       if isinstance(v, np.ndarray)}, covs, base_tr)
        Xte, _ = G.covariate_block({k: v[te] for k, v in t.items()
                                    if isinstance(v, np.ndarray)}, covs, base_te)
        if Xtr.shape[1] == 0:
            pred = base_te
        else:
            f, w, _, _ = G.ridge_fit(Xtr, t["y"][tr] - base_tr, alpha)
            pred = base_te + f(Xte)
            coefs.append(w)
        yy.append(t["y"][te]); pp.append(pred)
        cc.append(base_te); uu.append(t["unit_key"][te]); ii.append(np.nonzero(te)[0])
    y = np.concatenate(yy); p = np.concatenate(pp)
    c = np.concatenate(cc); u = np.concatenate(uu); ix = np.concatenate(ii)
    _, u2 = np.unique(u, return_inverse=True)
    e = y - p
    m = dict(label=label, n=len(y), mae=float(np.abs(e).mean()),
             rmse=float(np.sqrt((e ** 2).mean())), bias=float(e.mean()),
             corr=float(np.corrcoef(y, p)[0, 1]) if len(y) > 2 else np.nan)
    ss = ((y - c) ** 2).sum()
    m["var_expl"] = float(1.0 - (e ** 2).sum() / ss) if ss > 0 else np.nan
    m["pred"], m["y"], m["coarse"], m["rows"] = p, y, c, ix
    m["coef"] = np.mean(coefs, axis=0) if coefs else np.array([])
    return m


def baseline_idw(t, folds):
    yy, pp, cc = [], [], []
    for tr, te in folds:
        if tr.sum() == 0 or te.sum() == 0:
            continue
        pp.append(idw_stations(t, tr, te))
        yy.append(t["y"][te]); cc.append(t["coarse_y"][te])
    y = np.concatenate(yy); p = np.concatenate(pp); c = np.concatenate(cc)
    e = y - p
    ss = ((y - c) ** 2).sum()
    return dict(label="E  IDW from training gauges", n=len(y),
                mae=float(np.abs(e).mean()), rmse=float(np.sqrt((e ** 2).mean())),
                bias=float(e.mean()), corr=float(np.corrcoef(y, p)[0, 1]),
                var_expl=float(1.0 - (e ** 2).sum() / ss) if ss > 0 else np.nan)


def permute(t, folds, covs, target, alpha, n_perm, rng):
    """Scramble one covariate across stations, preserving its distribution."""
    real = run(t, folds, covs, alpha, "real")["mae"]
    null = []
    for _ in range(n_perm):
        t2 = dict(t)
        perm = rng.permutation(len(t["y"]))
        for nm in ([target] if isinstance(target, str) else target):
            t2[nm] = t[nm][perm]
        null.append(run(t2, folds, covs, alpha, "perm")["mae"])
    null = np.array(null)
    # low p -> the real covariate beat almost every scramble
    p = (np.sum(null <= real) + 1) / (len(null) + 1)
    return real, null, p


def hdr(title):
    print("\n" + "=" * 74); print(title); print("=" * 74)


def line(m, ref=None):
    d = "" if ref is None else f"{m['mae'] - ref:>+9.2f}"
    return (f"{m['label']:<34}{m['mae']:>9.2f}{m['rmse']:>10.2f}"
            f"{m['bias']:>9.2f}{m['corr']:>8.3f}{m['var_expl'] * 100:>9.1f}%{d}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--alpha", type=float, default=10.0)
    ap.add_argument("--block-deg", type=float, default=0.5)
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--perm", type=int, default=40)
    ap.add_argument("--out", default="karnataka_observed_results.json")
    a = ap.parse_args()
    rng = np.random.default_rng(G.SEED)

    hdr("KARNATAKA OBSERVED-TARGET EXPERIMENT   (historical spatial generalisation)")
    t = load()
    ALL = TERRAIN + FLOW
    print(f"stations {len(t['y']):,}   IMD cells {len(np.unique(t['cell'])):,}   "
          f"year {int(t['year'][0])}")
    print(f"observed rainfall  {t['y'].min():.0f} .. {t['y'].max():.0f} mm   "
          f"median {np.median(t['y']):.0f}")

    # ---------------- Phase 11: target-independence check -------------------
    hdr("1. TARGET INDEPENDENCE: gauge cell mean vs IMD gridded value")
    uq, inv, cnt = np.unique(t["cell"], return_inverse=True, return_counts=True)
    gmean = np.bincount(inv, weights=t["y"]) / np.bincount(inv)
    imd = np.bincount(inv, weights=t["coarse_y"]) / np.bincount(inv)
    ok = cnt >= 5
    r = np.corrcoef(gmean[ok], imd[ok])[0, 1]
    bias = float((imd[ok] - gmean[ok]).mean())
    mae = float(np.abs(imd[ok] - gmean[ok]).mean())
    print(f"cells with >=5 gauges: {int(ok.sum())}")
    print(f"  correlation gauge-mean vs IMD : {r:.4f}")
    print(f"  IMD minus gauge mean          : bias {bias:+.1f} mm, MAE {mae:.1f} mm")
    print(f"  gauge cell-mean spread        : {gmean[ok].std():.1f} mm")
    if r > 0.98 and mae < 50:
        print("  -> NEAR-IDENTICAL: the same gauges probably drive both. STOP.")
    else:
        print("  -> The two disagree substantially, so the gauge target carries")
        print("     information the gridded product does not. Independence is")
        print("     supported but NOT proven; station-level overlap is untested.")

    # ---------------- structure present -------------------------------------
    hdr("2. HOW MUCH WITHIN-CELL STRUCTURE IS THERE TO EXPLAIN?")
    dev = t["y"] - gmean[inv]
    multi = cnt[inv] >= 2
    print(f"within-cell deviation std : {dev[multi].std():>8.1f} mm")
    print(f"between-cell std          : {gmean.std():>8.1f} mm")
    print(f"share of variance within  : "
          f"{100 * dev[multi].var() / (dev[multi].var() + gmean.std() ** 2):>7.1f}%")
    print(f"|deviation| median        : {np.median(np.abs(dev[multi])):>8.1f} mm")
    print("This is MEASURED within-cell rainfall variation, not interpolation.")

    leakage_audit(t, ALL)

    # ---------------- Phase 7/8: validation regimes -------------------------
    bfolds, nblk = spatial_blocks(t, a.block_deg, a.folds, rng)
    cfolds = cell_folds(t, a.folds, rng)
    ntr = [int(tr.sum()) for tr, _ in bfolds]
    nte = [int(te.sum()) for _, te in bfolds]
    print(f"\nspatial blocks: {nblk} blocks of {a.block_deg} deg, {a.folds} folds")
    print(f"  train sizes {ntr}\n  test  sizes {nte}")

    MODELS = [("A0 coarse only, raw IMD cell", [], "raw"),
              ("A1 coarse + fitted offset", [], "offset"),
              ("A2 coarse, linear recalibration", [], "linear"),
              ("B  + elevation/terrain", TERRAIN, "linear"),
              ("C  + terrain x flow", FLOW, "linear"),
              ("D  + both", ALL, "linear")]
    results = {}
    for regime, folds in (("SPATIAL BLOCK HOLDOUT", bfolds),
                          ("LEAVE-CELL-OUT", cfolds)):
        hdr(f"3. {regime}")
        print(f"{'model':<34}{'MAE':>9}{'RMSE':>10}{'bias':>9}{'corr':>8}"
              f"{'varexp':>10}{'vs A':>9}")
        print("-" * 89)
        ms = {}
        base = None
        for lab, covs, bk in MODELS:
            m = run(t, folds, covs, a.alpha, lab, bk)
            if lab.startswith("A2"):
                base = m["mae"]
            ms[lab.split()[0]] = m
        base = ms["A2"]["mae"]
        for lab, _, _ in MODELS:
            print(line(ms[lab.split()[0]], base))
        e = baseline_idw(t, folds)
        print(line(e, base)); ms["E"] = e
        best = min((ms[k]["mae"], k) for k in "BCD")
        print(f"\n  best terrain model: {best[1]}  MAE {best[0]:.2f}")
        print(f"  vs RAW coarse (A0)         : {best[0] - ms['A0']['mae']:+.2f} mm")
        print(f"  vs CALIBRATED coarse (A2)  : {best[0] - base:+.2f} mm"
              f"   {'BETTER' if best[0] < base else 'WORSE'}   <-- the fair test")
        print(f"  vs IDW (E)                 : {best[0] - ms['E']['mae']:+.2f} mm"
              f"   {'BETTER' if best[0] < ms['E']['mae'] else 'WORSE'}")
        print(f"  calibration alone (A2-A0)  : {base - ms['A0']['mae']:+.2f} mm"
              f"  of the raw gain is pure bias correction, not spatial skill")
        results[regime] = {k: {kk: vv for kk, vv in v.items()
                               if isinstance(vv, (int, float, str))}
                           for k, v in ms.items()}

    # ---------------- Phase 8: leave-region-out -----------------------------
    hdr("4. LEAVE-REGION-OUT  (one physical relationship, transferred)")
    isg = np.array([d in GHATS for d in t["district"]])
    print(f"Ghats/coastal stations {int(isg.sum()):,}   interior {int((~isg).sum()):,}")
    print(f"{'held-out region':<24}{'model':<10}{'MAE':>9}{'vs A':>9}{'vs IDW':>9}")
    print("-" * 62)
    reg = {}
    for rlab, te in (("Ghats + coast", isg), ("interior plains", ~isg)):
        folds = [(~te, te)]
        ma = run(t, folds, [], a.alpha, "A2", "linear")
        md = run(t, folds, ALL, a.alpha, "D", "linear")
        me = baseline_idw(t, folds)
        for lab, m in (("A2 coarse", ma), ("D terrain", md), ("E IDW", me)):
            print(f"{rlab:<24}{lab:<10}{m['mae']:>9.2f}"
                  f"{m['mae'] - ma['mae']:>+9.2f}{m['mae'] - me['mae']:>+9.2f}")
        reg[rlab] = dict(A=ma["mae"], D=md["mae"], E=me["mae"], n=int(te.sum()))

    # ---------------- Phase 10: permutation ---------------------------------
    hdr(f"5. PERMUTATION TEST  ({a.perm} spatial scrambles, spatial block CV)")
    print(f"{'covariate':<18}{'real MAE':>10}{'scrambled':>11}{'diff':>9}"
          f"{'p':>8}   verdict")
    print("-" * 74)
    perms = {}
    for cov in ["w_orog", "upslope", "aspect_cos", "aspect_sin", "slope_mag",
                "elev_mean", "upwind_rise_100", "land_fetch"]:
        real, null, p = permute(t, bfolds, ALL, cov, a.alpha, a.perm, rng)
        d = real - null.mean()
        v = ("real better" if p <= 0.05 else
             "SCRAMBLED BETTER" if p >= 0.95 else "no signal")
        print(f"{cov:<18}{real:>10.2f}{null.mean():>11.2f}{d:>+9.2f}{p:>8.3f}   {v}")
        perms[cov] = dict(real=float(real), scrambled=float(null.mean()),
                          diff=float(d), p=float(p))

    # ---------------- Phase 13.4: concentration -----------------------------
    hdr("6. IS ANY SKILL BROAD, OR CARRIED BY A FEW STATIONS / ONE REGION?")
    ma = run(t, bfolds, [], a.alpha, "A")
    md = run(t, bfolds, ALL, a.alpha, "D")
    gain = np.abs(ma["y"] - ma["coarse"]) - np.abs(md["y"] - md["pred"])
    print(f"stations helped by model D : {100 * (gain > 0).mean():.1f}%")
    print(f"stations hurt   by model D : {100 * (gain < 0).mean():.1f}%")
    srt = np.sort(gain)[::-1]
    for f in (0.01, 0.05, 0.10):
        k = max(1, int(len(srt) * f))
        sh = srt[:k].sum() / gain.sum() if gain.sum() != 0 else np.nan
        print(f"  top {100 * f:>4.0f}% of stations account for {100 * sh:>7.1f}% "
              f"of total MAE gain")
    rel = np.nan_to_num(t["elev_relief"], nan=0.0)[md["rows"]]
    print(f"\n{'terrain regime':<26}{'n':>7}{'MAE A':>10}{'MAE D':>10}{'delta':>9}")
    print("-" * 62)
    ea = np.abs(ma["y"] - ma["coarse"]); ed = np.abs(md["y"] - md["pred"])
    for lab, m in (("plains  relief <100 m", rel < 100),
                   ("low hills 100-400 m", (rel >= 100) & (rel < 400)),
                   ("hills   400-1000 m", (rel >= 400) & (rel < 1000)),
                   ("mountains >=1000 m", rel >= 1000)):
        if m.sum() == 0:
            continue
        print(f"{lab:<26}{int(m.sum()):>7}{ea[m].mean():>10.2f}{ed[m].mean():>10.2f}"
              f"{ed[m].mean() - ea[m].mean():>+9.2f}")

    # ---------------- windward / leeward sanity -----------------------------
    hdr("7. PHYSICAL SANITY: windward vs leeward in the OBSERVED gauges")
    up = np.nan_to_num(t["upslope"], nan=0.0)
    steep = np.nan_to_num(t["slope_mag"], nan=0.0)
    for lab, m in (("all stations", np.ones(len(up), bool)),
                   ("steep only (top 30%)", steep > np.percentile(steep, 70))):
        w = m & (up > 0); l = m & (up < 0)
        dw, dl = dev[w].mean(), dev[l].mean()
        print(f"{lab:<24} windward {dw:>+8.1f} mm (n={int(w.sum())})  "
              f"leeward {dl:>+8.1f} mm (n={int(l.sum())})  diff {dw - dl:>+8.1f}"
              f"  {'expected sign' if dw > dl else 'WRONG SIGN'}")

    out = dict(version="karnataka-observed-1.0.0", seed=G.SEED, year=int(t["year"][0]),
               n_stations=int(len(t["y"])), n_cells=int(len(uq)),
               independence=dict(corr=float(r), bias=bias, mae=mae),
               within_cell_std=float(dev[multi].std()),
               between_cell_std=float(gmean.std()),
               results=results, regions=reg, permutations=perms,
               helped_frac=float((gain > 0).mean()))
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, default=float)
    print(f"\nwrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

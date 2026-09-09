"""
Physical sanity checks for the terrain-flow experiment.

    py TERRAIN_FLOW_DIAGNOSTICS.py [--coarse-deg 2.0]

MAE alone cannot tell you whether a model learned physics or noise. This script asks
whether the relationships are physically interpretable:

  * does the persistent rainfall residual actually rise with windward exposure?
  * does it fall on leeward slopes?
  * are effects monotone, or do they reverse arbitrarily?
  * does the model make wild predictions over flat terrain, where it should not?
  * is any apparent skill carried by one anomalous region or a handful of cells?

Reads only existing artifacts. Modifies nothing.
"""
from __future__ import annotations

import argparse

import numpy as np

import GRID_RESIDUAL_TEST as G
import TERRAIN_FLOW_TEST as T


def binned(x, y, w, nbin=10, labels=None):
    """Mean of y within quantile bins of x. Returns (edges, means, counts)."""
    qs = np.linspace(0, 100, nbin + 1)
    edges = np.unique(np.percentile(x, qs))
    if len(edges) < 3:
        return None
    idx = np.clip(np.searchsorted(edges, x, side="right") - 1, 0, len(edges) - 2)
    n = np.bincount(idx, minlength=len(edges) - 1)
    s = np.bincount(idx, weights=y, minlength=len(edges) - 1)
    with np.errstate(invalid="ignore"):
        m = s / np.maximum(n, 1)
    return edges, np.where(n > 0, m, np.nan), n


def table(title, edges, means, counts, unit=""):
    print(f"\n{title}")
    print(f"  {'bin range':>26} {'n cells':>9} {'mean residual':>15}")
    print("  " + "-" * 54)
    for i in range(len(means)):
        if counts[i] == 0:
            continue
        print(f"  {edges[i]:>11.4g} .. {edges[i+1]:<11.4g} {counts[i]:>9d} "
              f"{means[i]:>13.1f} mm")
    ok = np.isfinite(means) & (counts > 0)
    if ok.sum() >= 3:
        first, last = means[ok][0], means[ok][-1]
        d = np.diff(means[ok])
        mono = "increasing" if (d > 0).mean() >= 0.75 else (
            "decreasing" if (d < 0).mean() >= 0.75 else "NON-MONOTONE")
        print(f"  -> lowest bin {first:+.1f} mm, highest bin {last:+.1f} mm, "
              f"spread {last-first:+.1f} mm, {mono}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coarse-deg", type=float, default=2.0)
    ap.add_argument("--alpha", type=float, default=10.0)
    args = ap.parse_args()
    rng = np.random.default_rng(G.SEED)

    print("=" * 74)
    print(f"TERRAIN-FLOW PHYSICAL DIAGNOSTICS   coarse unit {args.coarse_deg} deg")
    print("=" * 74)

    D, t, fields = T.load_all(args.coarse_deg)

    # Persistent per-cell residual: mean deviation from the coarse unit over all
    # years. Year-to-year noise averages out, leaving the stable spatial pattern
    # that any transferable covariate would have to explain.
    dev = t["y"] - t["coarse_y"]
    cells, cinv = np.unique(t["cell"], return_inverse=True)
    n = np.bincount(cinv)
    resid = np.bincount(cinv, weights=dev) / n

    def cellwise(name):
        v = np.zeros(len(cells))
        v[cinv] = np.nan_to_num(np.asarray(t[name], dtype=np.float64), nan=0.0)
        return v

    print(f"\ncells: {len(cells):,}   persistent residual std: {resid.std():.1f} mm")
    print(f"range: {resid.min():+.0f} .. {resid.max():+.0f} mm")

    print("\n" + "=" * 74)
    print("1. PERSISTENT RESIDUAL vs EACH PHYSICAL FEATURE")
    print("=" * 74)
    print("If a feature carries orographic signal, the residual should vary")
    print("systematically and monotonically across its range.")

    for feat, title in (
            ("elev_mean", "residual vs ELEVATION (m)"),
            ("slope_mag", "residual vs SLOPE MAGNITUDE (m/m)"),
            ("aspect_cos", "residual vs WINDWARD COMPONENT  cos(aspect-flow)"),
            ("upslope", "residual vs UPSLOPE  grad.flow (m/m)"),
            ("w_orog", "residual vs OROGRAPHIC UPLIFT  speed*upslope (m/s)"),
            ("curv_flow", "residual vs TERRAIN CONVERGENCE along flow"),
            ("upwind_rise_100", "residual vs UPWIND RISE over 100 km (m)"),
            ("land_fetch", "residual vs LAND FETCH upwind (km)")):
        v = cellwise(feat)
        r = binned(v, resid, None, nbin=10)
        if r:
            table(title, *r)

    print("\n" + "=" * 74)
    print("2. WINDWARD vs LEEWARD  (the central physical claim)")
    print("=" * 74)
    up = cellwise("upslope")
    steep = cellwise("slope_mag")
    hilly = steep > np.percentile(steep, 70)
    for label, mask in (("all cells", np.ones(len(cells), bool)),
                        ("steep cells only (top 30% slope)", hilly)):
        w = mask & (up > 0)
        l = mask & (up < 0)
        print(f"\n{label}:")
        print(f"   windward (upslope>0): n={w.sum():5d}  mean residual "
              f"{resid[w].mean():+8.1f} mm")
        print(f"   leeward  (upslope<0): n={l.sum():5d}  mean residual "
              f"{resid[l].mean():+8.1f} mm")
        print(f"   difference          : {resid[w].mean()-resid[l].mean():+8.1f} mm"
              f"   {'(physically expected sign)' if resid[w].mean() > resid[l].mean() else '(WRONG SIGN)'}")

    print("\n" + "=" * 74)
    print("3. FLAT-TERRAIN BEHAVIOUR  (a terrain model must not run wild here)")
    print("=" * 74)
    bfolds = G.spatial_block_folds(t, block_deg=5.0, k=5)
    ALL = T.TERRAIN_COVS + T.FLOW_COVS
    m = G.run_experiment(t, bfolds, ALL, args.alpha, "D", coarse_kind="A")
    pred, y_, c_ = m["pred"], m["y"], m["coarse"]
    corr = pred - c_
    # rebuild the row mask matching run_experiment's concatenation order
    order = np.concatenate([np.nonzero(te)[0] for _, te in bfolds])
    steep_row = np.nan_to_num(t["slope_mag"], nan=0.0)[order]
    flat = steep_row < np.percentile(steep_row, 25)
    mount = steep_row > np.percentile(steep_row, 90)
    for label, mask in (("flattest 25% of rows", flat),
                        ("steepest 10% of rows", mount)):
        print(f"   {label:<24} correction  mean {corr[mask].mean():+8.1f}  "
              f"std {corr[mask].std():7.1f}  |max| {np.abs(corr[mask]).max():8.1f} mm")
    print("\n   A physically sensible terrain model applies small corrections on flat")
    print("   ground and large ones in mountains. If the flat-terrain std is")
    print("   comparable to the mountain std, the model is not doing orography.")

    print("\n" + "=" * 74)
    print("4. PERFORMANCE BY TERRAIN REGIME  (is skill carried by one regime?)")
    print("=" * 74)
    relief_row = np.nan_to_num(t["elev_relief"], nan=0.0)[order]
    err_d = np.abs(y_ - pred)
    err_a = np.abs(y_ - c_)
    print(f"   {'regime':<28} {'n rows':>9} {'MAE coarse':>11} {'MAE model':>10} "
          f"{'delta':>8}")
    print("   " + "-" * 70)
    for label, mask in (
            ("plains   relief < 100 m", relief_row < 100),
            ("low hills 100-400 m", (relief_row >= 100) & (relief_row < 400)),
            ("hills    400-1000 m", (relief_row >= 400) & (relief_row < 1000)),
            ("mountains >= 1000 m", relief_row >= 1000)):
        if mask.sum() == 0:
            continue
        print(f"   {label:<28} {mask.sum():>9d} {err_a[mask].mean():>11.2f} "
              f"{err_d[mask].mean():>10.2f} {err_d[mask].mean()-err_a[mask].mean():>+8.2f}")

    print("\n" + "=" * 74)
    print("5. PERFORMANCE BY MONSOON-FLOW REGIME")
    print("=" * 74)
    fu = np.nan_to_num(t["flow_u"], nan=0.0)[order]
    fv = np.nan_to_num(t["flow_v"], nan=0.0)[order]
    bearing = np.degrees(np.arctan2(fu, fv)) % 360.0
    print(f"   {'flow toward':<28} {'n rows':>9} {'MAE coarse':>11} {'MAE model':>10} "
          f"{'delta':>8}")
    print("   " + "-" * 70)
    for label, mask in (
            ("NE quadrant  (0-90 deg)", bearing < 90),
            ("SE quadrant  (90-180)", (bearing >= 90) & (bearing < 180)),
            ("SW quadrant  (180-270)", (bearing >= 180) & (bearing < 270)),
            ("NW quadrant  (270-360)", bearing >= 270)):
        if mask.sum() == 0:
            continue
        print(f"   {label:<28} {mask.sum():>9d} {err_a[mask].mean():>11.2f} "
              f"{err_d[mask].mean():>10.2f} {err_d[mask].mean()-err_a[mask].mean():>+8.2f}")

    print("\n" + "=" * 74)
    print("6. CONCENTRATION CHECK  (is the result carried by a few cells?)")
    print("=" * 74)
    gain = err_a - err_d                       # positive = model helped
    cell_row = t["cell"][order]
    uq, inv = np.unique(cell_row, return_inverse=True)
    per_cell = np.bincount(inv, weights=gain) / np.bincount(inv)
    tot = per_cell.sum()
    srt = np.sort(per_cell)[::-1]
    for frac in (0.01, 0.05, 0.10):
        k = max(1, int(len(srt) * frac))
        share = srt[:k].sum() / tot if tot != 0 else np.nan
        print(f"   top {100*frac:>4.0f}% of cells ({k:>4d}) account for "
              f"{100*share:>7.1f}% of the total MAE gain")
    print(f"   cells where the model HELPS : {100*(per_cell>0).mean():.1f}%")
    print(f"   cells where the model HURTS : {100*(per_cell<0).mean():.1f}%")
    print("\n   A physically real effect should help a broad majority of cells.")
    print("   Skill concentrated in a few percent of cells is a local artifact.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

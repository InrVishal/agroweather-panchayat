"""ECMWF IFS JJAS 2025 error decomposition — the SAME analysis applied to GFS.

Run: py analysis/ecmwf_decomposition_2025.py

NO MODEL IS TRAINED. Nothing is fitted for prediction. Station and cell offsets are
diagnostics that bound how much structure exists.

The decomposition, the join, the alignments, the split and the criterion are IMPORTED from
`error_decomposition_2025` rather than reimplemented, so ECMWF cannot be flattered by a
different definition of error. The only thing that changes is the forecast cube.

Criterion (pre-registered before the GFS numbers existed, git eaed791, unchanged):
    PROCEED if R_oos >= 10% of MSE_total.
"""
import datetime as dt
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from error_decomposition_2025 import (ALIGNMENTS, SPLIT, decompose, group_mean, join,
                                      cell_bias_table, load as load_gfs)

ECMWF_DIR = "data/sih26074/ecmwf"
OUT_JSON = "analysis/ECMWF_ERROR_DECOMPOSITION_2025.json"
GFS_JSON = "analysis/error_decomposition_2025.json"
THRESHOLD = 10.0        # percent of MSE_total — pre-registered, not to be changed


def load_ecmwf():
    """Assemble (run, lead, lat, lon) cumulative cube from whichever leads are present."""
    leads, cubes, runs, lat, lon = [], [], None, None, None
    for L in range(1, 8):
        p = f"{ECMWF_DIR}/jjas2025_cum_lead{L}.npz"
        if not os.path.exists(p):
            continue
        z = np.load(p, allow_pickle=False)
        if runs is None:
            runs = [dt.date.fromisoformat(str(s)) for s in z["run_date"]]
            lat, lon = z["lat"], z["lon"]
        else:
            assert [dt.date.fromisoformat(str(s)) for s in z["run_date"]] == runs
            assert np.array_equal(lat, z["lat"]) and np.array_equal(lon, z["lon"])
        leads.append(L)
        cubes.append(z["cum_precip_mm"])
    if not cubes:
        raise SystemExit("no ECMWF lead cubes found — run acquire_ecmwf_jjas2025.py first")
    cum = np.stack(cubes, axis=1)                     # (run, lead, lat, lon)
    return cum, leads, runs, lat, lon


def daily_from_cumulative(cum, leads):
    """daily(N) = cum[N] - cum[N-1]. Identical construction to the GFS pipeline.

    Only contiguous leads starting at 1 can be differenced; anything else is refused
    rather than approximated."""
    assert leads == list(range(1, len(leads) + 1)), f"non-contiguous leads {leads}"
    return np.diff(cum, axis=1, prepend=np.zeros_like(cum[:, :1]))


def station_structure(J, w, label):
    """Same diagnostics as the GFS analysis: interleaved vs seasonal persistence."""
    uk, inv = np.unique(J["st"], return_inverse=True)

    def offsets(mask, minday=15):
        c = np.bincount(inv[mask], minlength=len(uk))
        t = np.bincount(inv[mask], weights=w[mask], minlength=len(uk))
        s = np.full(len(uk), np.nan)
        g = c >= minday
        s[g] = t[g] / c[g]
        return s, c

    tr = np.array([d < SPLIT for d in J["date"]])
    te = ~tr
    odd = np.array([d.toordinal() % 2 == 1 for d in J["date"]])
    ev = ~odd
    s_tr, _ = offsets(tr)
    s_te, _ = offsets(te)
    s_o, _ = offsets(odd)
    s_e, _ = offsets(ev)
    s_all, c_all = offsets(np.ones(len(w), bool))
    ok = np.isfinite(s_tr) & np.isfinite(s_te)
    ok2 = np.isfinite(s_o) & np.isfinite(s_e)
    g = np.isfinite(s_all)
    out = dict(
        n_stations=int(g.sum()),
        corr_odd_even=float(np.corrcoef(s_o[ok2], s_e[ok2])[0, 1]),
        corr_early_late=float(np.corrcoef(s_tr[ok], s_te[ok])[0, 1]),
        sd_offsets_all=float(np.nanstd(s_all[g])),
        sd_offsets_early=float(np.nanstd(s_tr[ok])),
        sd_offsets_late=float(np.nanstd(s_te[ok])),
        sampling_noise_sd=float(np.sqrt(np.mean(w ** 2) / np.median(c_all[g]))),
        median_days_per_station=float(np.median(c_all[g])))

    e = J["obs"] - J["fc"]
    res = {}
    for name, (est, evl) in {"registered_jun_jul_to_aug_sep": (tr, te),
                             "interleaved_odd_even": (odd, ev)}.items():
        s, _ = offsets(est)
        ap = s[inv]
        have = np.isfinite(ap) & evl
        mse_t = float((e[evl] ** 2).mean())
        before = float((w[have] ** 2).mean())
        after = float(((w[have] - ap[have]) ** 2).mean())
        mae_b = float(np.abs(e[have]).mean())
        mae_a = float(np.abs(e[have] - ap[have]).mean())
        res[name] = dict(n_eval=int(have.sum()), mse_total_eval=mse_t,
                         within_mse_before=before, within_mse_after=after,
                         mse_removed=before - after,
                         R_oos_pct=100 * (before - after) / mse_t,
                         mae_before=mae_b, mae_after=mae_a, mae_change=mae_a - mae_b)
    out["R_oos"] = res
    out["persistent_offsets"] = s_all
    out["station_index"] = uk
    return out


def terrain_test(o, ss, label):
    """Same ETOPO features as the GFS analysis. No new features introduced."""
    uk, s_all = ss["station_index"], ss["persistent_offsets"]
    g = np.isfinite(s_all)
    out = {}
    for f in ("elev_mean", "elev_relief", "slope_mag", "elev_std"):
        r = float(np.corrcoef(s_all[g], o[f][uk[g]])[0, 1])
        out[f] = dict(corr=r, r2=r * r)
    best = max(out.values(), key=lambda d: d["r2"])
    out["best_r2"] = best["r2"]
    return out


def main():
    cum, leads, runs, lat, lon = load_ecmwf()
    print(f"ECMWF cube: {cum.shape} (run, lead, lat, lon), leads {leads}, "
          f"{len(runs)} runs {runs[0]}..{runs[-1]}")
    daily = daily_from_cumulative(cum, leads)

    _, _, _, _, o, s_i, s_date, s_rain, gi, gj = load_gfs()   # same gauge data + indices
    # gauge cell indices are computed against the SAME IMD axes, so gi/gj are reusable;
    # assert that explicitly rather than assume it.
    zg = np.load("data/sih26074/gfs/jjas2025_cum.npz", allow_pickle=False)
    assert np.array_equal(zg["lat"], lat) and np.array_equal(zg["lon"], lon), \
        "ECMWF and GFS cubes are not on the same axes — comparison would be invalid"

    report = dict(
        generated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        criterion=dict(metric="R_oos", threshold_pct=THRESHOLD,
                       registered="analysis/DECISION_CRITERION_PREREGISTERED.md",
                       git="eaed791", changed_after_seeing_results=False),
        dataset=dict(
            observations=dict(name="Karnataka rainfall (Manual - Daily)",
                              source="National Water Data Portal / KSNDMC",
                              type="OBSERVATION (real point gauges)",
                              season="JJAS 2025", n_gauges_reporting=737,
                              convention_documented_by_source=False),
            forecast=dict(name="ECMWF IFS oper 0.25 deg", source="s3://ecmwf-forecasts",
                          type="FORECAST (operational, class=od type=fc stream=oper)",
                          variable="tp", native_units="m", stored_units="mm",
                          unit_conversion="x1000", resolution_deg=0.25,
                          cycle_utc=0, leads_acquired=leads,
                          n_runs=len(runs), packing="grid_ccsds (template 5.42)",
                          decoder="ecCodes 2.46.3 + hand-written metadata parser",
                          longitude_convention="180..359.75, 0..179.75 (wrapped)"),
            domain=dict(lat=[float(lat[0]), float(lat[-1])],
                        lon=[float(lon[0]), float(lon[-1])],
                        shape=[len(lat), len(lon)], spacing_deg=0.25,
                        interpolation="none - index selection only")),
        alignments={})

    for shift, meta in ALIGNMENTS.items():
        print(f"\n{'=' * 78}\nALIGNMENT: {meta['name']}  ({meta['interval']})\n{'=' * 78}")
        A = dict(meta=meta, leads={})
        J = join(daily, runs, 1, shift, s_i, s_date, s_rain, gi, gj)
        d, parts = decompose(J, f"ecmwf_lead1_{meta['name']}")
        A["lead1"] = d
        A["lead1"]["cell_bias_distribution"] = cell_bias_table(J, parts)

        t = d["mse_total"]
        print(f"\n[C] TOTAL lead-1   n={d['n_station_days']}  cells={d['n_cells']}")
        print(f"    MAE {d['mae_total']:.3f}  RMSE {d['rmse_total']:.3f}  "
              f"bias {d['bias_total']:+.3f}  corr {d['corr_total']:.3f}")
        print(f"    observed mean {d['obs_mean']:.3f}   forecast mean {d['fc_mean']:.3f}")
        print(f"\n[D] DECOMPOSITION (cross term {d['cross_term']:.2e})")
        print(f"    MSE_total        {t:9.3f}  100.0%")
        print(f"      within-cell    {d['mse_within']:9.3f}  {100*d['mse_within']/t:5.1f}%")
        print(f"        persistent   {d['mse_within_persistent_insample']:9.3f}  "
              f"{100*d['mse_within_persistent_insample']/t:5.1f}%  (in-sample)")
        print(f"        transient    {d['mse_within_transient_insample']:9.3f}  "
              f"{100*d['mse_within_transient_insample']/t:5.1f}%")
        print(f"      cell-mean      {d['mse_cellmean']:9.3f}  "
              f"{100*d['mse_cellmean']/t:5.1f}%")
        print(f"        systematic   {d['mse_cell_bias_insample']:9.3f}  "
              f"{100*d['mse_cell_bias_insample']/t:5.1f}%  (in-sample)")
        print(f"        transient    {d['mse_cell_transient_insample']:9.3f}  "
              f"{100*d['mse_cell_transient_insample']/t:5.1f}%")

        cellday = np.array([f"{a}_{b}|{dd}" for a, b, dd in
                            zip(J["ci"], J["cj"], J["date"])])
        ybar, _, _ = group_mean(J["obs"], cellday)
        w = J["obs"] - ybar
        ss = station_structure(J, w, meta["name"])
        A["station_structure"] = {k: v for k, v in ss.items()
                                  if k not in ("persistent_offsets", "station_index")}
        A["terrain"] = terrain_test(o, ss, meta["name"])

        print(f"\n[STATION STRUCTURE]  n={ss['n_stations']}")
        print(f"    corr(odd, even)          {ss['corr_odd_even']:+.4f}")
        print(f"    corr(Jun-Jul, Aug-Sep)   {ss['corr_early_late']:+.4f}")
        print(f"    offset sd  all {ss['sd_offsets_all']:.3f}   early "
              f"{ss['sd_offsets_early']:.3f} -> late {ss['sd_offsets_late']:.3f}")
        print(f"    sampling-noise sd expectation {ss['sampling_noise_sd']:.3f}")
        print(f"\n[R_oos]  threshold {THRESHOLD:.0f}% of MSE_total")
        for k, v in ss["R_oos"].items():
            print(f"    {k:32s} R_oos {v['R_oos_pct']:+7.2f}%   "
                  f"MSE removed {v['mse_removed']:+8.3f}   "
                  f"MAE {v['mae_before']:.3f} -> {v['mae_after']:.3f} "
                  f"({v['mae_change']:+.3f})")
        print(f"\n[TERRAIN] (same ETOPO features as the GFS analysis)")
        for f in ("elev_mean", "elev_relief", "slope_mag", "elev_std"):
            print(f"    corr(persistent offset, {f:12s}) = "
                  f"{A['terrain'][f]['corr']:+.4f}   R2 {A['terrain'][f]['r2']:.4f}")
        reg = ss["R_oos"]["registered_jun_jul_to_aug_sep"]["R_oos_pct"]
        best = ss["R_oos"]["interleaved_odd_even"]["R_oos_pct"]
        A["terrain"]["reachable_pct_of_mse"] = max(best, 0.0) / 100 * \
            A["terrain"]["best_r2"] * 100
        print(f"    best terrain R2 {A['terrain']['best_r2']:.4f} -> "
              f"{A['terrain']['reachable_pct_of_mse']:.3f}% of MSE reachable")

        print(f"\n[LEADS 1-{len(leads)}]")
        print(f"    {'lead':>4} {'n':>7} {'MAE':>8} {'RMSE':>8} {'bias':>8} "
              f"{'corr':>7} {'fc spatial sd':>14}")
        for L in leads:
            JL = join(daily, runs, L, shift, s_i, s_date, s_rain, gi, gj)
            e = JL["obs"] - JL["fc"]
            row = dict(lead=L, n=int(len(e)), mae=float(np.abs(e).mean()),
                       rmse=float(np.sqrt((e ** 2).mean())), bias=float(e.mean()),
                       corr=float(np.corrcoef(JL["obs"], JL["fc"])[0, 1]),
                       fc_spatial_sd=float(daily[:, L - 1].std()))
            A["leads"][L] = row
            print(f"    {L:>4} {row['n']:>7} {row['mae']:>8.3f} {row['rmse']:>8.3f} "
                  f"{row['bias']:>+8.3f} {row['corr']:>7.3f} {row['fc_spatial_sd']:>14.3f}")

        A["decision"] = dict(R_oos_registered_pct=reg, R_oos_best_case_pct=best,
                             threshold_pct=THRESHOLD,
                             passes=bool(reg >= THRESHOLD))
        report["alignments"][meta["name"]] = A

    primary = report["alignments"]["shift_1_imd_convention"]
    reg = primary["decision"]["R_oos_registered_pct"]
    report["primary_alignment"] = "shift_1_imd_convention"
    report["decision"] = dict(
        R_oos_pct=reg, threshold_pct=THRESHOLD,
        passes=bool(reg >= THRESHOLD),
        status=("ECMWF INFORMATION-VALUE GATE PASSED" if reg >= THRESHOLD
                else "DO NOT PROCEED - ECMWF SUB-GRID SIGNAL INSUFFICIENT"))

    # ---------------- direct comparison with GFS ----------------
    if os.path.exists(GFS_JSON):
        gfs = json.load(open(GFS_JSON))
        cmp_ = {}
        for al in ("shift_0_utc_day", "shift_1_imd_convention"):
            g = gfs["alignments"][al]["lead1"]
            e = report["alignments"][al]["lead1"]
            cmp_[al] = dict(
                gfs={k: g[k] for k in ("mae_total", "rmse_total", "bias_total",
                                       "corr_total", "mse_total", "mse_within",
                                       "mse_cellmean", "mse_cell_bias_insample",
                                       "mse_cell_transient_insample",
                                       "mse_within_transient_insample")},
                ecmwf={k: e[k] for k in ("mae_total", "rmse_total", "bias_total",
                                         "corr_total", "mse_total", "mse_within",
                                         "mse_cellmean", "mse_cell_bias_insample",
                                         "mse_cell_transient_insample",
                                         "mse_within_transient_insample")},
                gfs_cellmean_frac=100 * g["mse_cellmean"] / g["mse_total"],
                ecmwf_cellmean_frac=100 * e["mse_cellmean"] / e["mse_total"])
        report["comparison_with_gfs"] = cmp_

    os.makedirs("analysis", exist_ok=True)
    json.dump(report, open(OUT_JSON, "w"), indent=1, default=float)
    print(f"\n{'=' * 78}")
    print(f"R_oos (registered split, primary alignment) = {reg:+.2f}%   "
          f"threshold {THRESHOLD:.0f}%")
    print(report["decision"]["status"])
    print(f"written {OUT_JSON}")


if __name__ == "__main__":
    main()

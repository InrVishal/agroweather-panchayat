"""JJAS 2025 forecast error decomposition — GFS 0.25 deg vs Karnataka gauges.

Run: py analysis/error_decomposition_2025.py

NO MODEL IS TRAINED HERE. Nothing is fitted for prediction. The per-station and per-cell
offsets computed below are DIAGNOSTICS used to bound how much structure exists; they are
never used as predictive features, and the out-of-sample versions exist precisely so that
the bound is not inflated by in-sample fitting.

Criterion pre-registered in analysis/DECISION_CRITERION_PREREGISTERED.md before any of
these numbers existed (git commit eaed791).

Both temporal alignments are carried throughout, because the NWDP resource page does not
document its own day convention. Neither is declared authoritative.
"""
import csv
import datetime as dt
import json
import os

import numpy as np

CUBE = "data/sih26074/gfs/jjas2025_cum.npz"
OBS = "data/ksndmc/ksndmc_daily_jjas.npz"
OUTDIR = "data/sih26074/gfs"
SPLIT = dt.date(2025, 8, 1)          # estimate on Jun-Jul, evaluate on Aug-Sep

ALIGNMENTS = {
    0: dict(name="shift_0_utc_day",
            desc="gauge date D treated as UTC day D (00Z-00Z). Naive alignment.",
            interval="00:00 UTC D -> 00:00 UTC D+1 (assumed)"),
    1: dict(name="shift_1_imd_convention",
            desc="gauge date D covers the 24 h ending 08:30 IST on D = 03:00 UTC D-1 -> "
                 "03:00 UTC D, matched to the GFS accumulation for UTC day D-1 "
                 "(21 of 24 hours overlap).",
            interval="03:00 UTC D-1 -> 03:00 UTC D (IMD/IARI convention)"),
}


def load():
    z = np.load(CUBE, allow_pickle=False)
    cum = z["cum_precip_mm"]
    daily = np.diff(cum, axis=1, prepend=np.zeros_like(cum[:, :1]))   # cum[N]-cum[N-1]
    runs = [dt.date.fromisoformat(str(s)) for s in z["run_date"]]
    lat, lon = z["lat"], z["lon"]
    o = np.load(OBS, allow_pickle=True)
    m = o["obs_year"] == 2025
    s_i = o["obs_station"][m]
    s_date = np.array([dt.date(2025, 1, 1) + dt.timedelta(days=int(d) - 1)
                       for d in o["obs_doy"][m]])
    s_rain = o["obs_rain"][m].astype(np.float64)
    gi = np.abs(o["lat"][:, None] - lat[None, :]).argmin(1)
    gj = np.abs(o["lon"][:, None] - lon[None, :]).argmin(1)
    return daily, runs, lat, lon, o, s_i, s_date, s_rain, gi, gj


def join(daily, runs, lead, shift, s_i, s_date, s_rain, gi, gj):
    """gauge_date = run_date + (lead-1) + shift.  No interpolation, no filling."""
    rmap = {r + dt.timedelta(days=lead - 1 + shift): k for k, r in enumerate(runs)}
    k = np.array([rmap.get(d, -1) for d in s_date])
    ok = k >= 0
    return dict(k=k[ok], st=s_i[ok], date=s_date[ok], obs=s_rain[ok],
                ci=gi[s_i[ok]], cj=gj[s_i[ok]],
                fc=daily[k[ok], lead - 1, gi[s_i[ok]], gj[s_i[ok]]].astype(np.float64))


def group_mean(vals, keys):
    """Mean of `vals` within each group, broadcast back to element level."""
    uk, inv = np.unique(keys, return_inverse=True)
    cnt = np.bincount(inv)
    tot = np.bincount(inv, weights=vals)
    return (tot / cnt)[inv], inv, cnt


def decompose(J, label):
    """Exact squared-error decomposition. Cross terms vanish by construction."""
    obs, fc = J["obs"], J["fc"]
    cellday = np.array([f"{a}_{b}|{d}" for a, b, d in zip(J["ci"], J["cj"], J["date"])])
    ybar, cd_inv, cd_cnt = group_mean(obs, cellday)

    e = obs - fc                     # total error, per station-day
    w = obs - ybar                   # within-cell deviation
    m = ybar - fc                    # cell-mean error

    mse_t = float((e ** 2).mean())
    mse_w = float((w ** 2).mean())
    mse_m = float((m ** 2).mean())
    cross = float((2 * w * m).mean())

    out = dict(label=label, n_station_days=int(len(obs)),
               n_cell_days=int(len(np.unique(cellday))),
               n_cells=int(len(np.unique([f"{a}_{b}" for a, b in zip(J["ci"], J["cj"])]))),
               obs_mean=float(obs.mean()), fc_mean=float(fc.mean()),
               mse_total=mse_t, mse_within=mse_w, mse_cellmean=mse_m,
               cross_term=cross,
               mae_total=float(np.abs(e).mean()),
               rmse_total=float(np.sqrt(mse_t)),
               bias_total=float(e.mean()),
               corr_total=float(np.corrcoef(obs, fc)[0, 1]),
               mae_within_nonadditive=float(np.abs(w).mean()),
               mae_cellmean_nonadditive=float(np.abs(m).mean()))

    # ---- within-cell: persistent (per station) vs transient -------------------
    s_hat, st_inv, st_cnt = group_mean(w, J["st"])
    u = w - s_hat
    out["mse_within_persistent_insample"] = float((s_hat ** 2).mean())
    out["mse_within_transient_insample"] = float((u ** 2).mean())

    # ---- cell-mean: systematic bias vs transient ------------------------------
    cell = np.array([f"{a}_{b}" for a, b in zip(J["ci"], J["cj"])])
    b_hat, c_inv, c_cnt = group_mean(m, cell)
    r = m - b_hat
    out["mse_cell_bias_insample"] = float((b_hat ** 2).mean())
    out["mse_cell_transient_insample"] = float((r ** 2).mean())

    # ---- OUT OF SAMPLE: estimate on Jun-Jul, evaluate on Aug-Sep --------------
    tr = np.array([d < SPLIT for d in J["date"]])
    te = ~tr
    res = dict(n_train=int(tr.sum()), n_test=int(te.sum()))
    if tr.any() and te.any():
        mse_t_te = float((e[te] ** 2).mean())
        res["mse_total_test"] = mse_t_te
        res["mse_within_test"] = float((w[te] ** 2).mean())
        res["mse_cellmean_test"] = float((m[te] ** 2).mean())

        # station-persistent offsets from the training half only
        uk, inv_all = np.unique(J["st"], return_inverse=True)
        s_tr = np.full(len(uk), np.nan)
        cnt = np.bincount(inv_all[tr], minlength=len(uk))
        tot = np.bincount(inv_all[tr], weights=w[tr], minlength=len(uk))
        good = cnt > 0
        s_tr[good] = tot[good] / cnt[good]
        s_ap = s_tr[inv_all]
        have = np.isfinite(s_ap) & te
        # variance removed by applying the training offsets to the test half
        before = float((w[have] ** 2).mean())
        after = float(((w[have] - s_ap[have]) ** 2).mean())
        res.update(within_oos_n=int(have.sum()),
                   within_oos_mse_before=before, within_oos_mse_after=after,
                   within_oos_mse_removed=before - after,
                   within_oos_frac_of_total=(before - after) / mse_t_te)

        # cell bias from the training half only
        ukc, inv_c = np.unique(cell, return_inverse=True)
        b_tr = np.full(len(ukc), np.nan)
        cntc = np.bincount(inv_c[tr], minlength=len(ukc))
        totc = np.bincount(inv_c[tr], weights=m[tr], minlength=len(ukc))
        goodc = cntc > 0
        b_tr[goodc] = totc[goodc] / cntc[goodc]
        b_ap = b_tr[inv_c]
        havec = np.isfinite(b_ap) & te
        beforec = float((m[havec] ** 2).mean())
        afterc = float(((m[havec] - b_ap[havec]) ** 2).mean())
        res.update(cellbias_oos_n=int(havec.sum()),
                   cellbias_oos_mse_before=beforec, cellbias_oos_mse_after=afterc,
                   cellbias_oos_mse_removed=beforec - afterc,
                   cellbias_oos_frac_of_total=(beforec - afterc) / mse_t_te)
    out["out_of_sample"] = res

    # ---- multi-gauge subset, for the pure within-cell statistics --------------
    multi = cd_cnt[cd_inv] >= 2
    out["multi_gauge"] = dict(
        n_station_days=int(multi.sum()),
        n_cell_days=int(len(np.unique(cellday[multi]))),
        mae=float(np.abs(w[multi]).mean()),
        rmse=float(np.sqrt((w[multi] ** 2).mean())),
        sd=float(w[multi].std(ddof=1)),
        variance=float(w[multi].var(ddof=1)),
        mean_gauges_per_cellday=float(cd_cnt[cd_inv][multi].mean()))
    return out, dict(e=e, w=w, m=m, cellday=cellday, cell=cell)


def cell_bias_table(J, parts):
    cell = parts["cell"]
    uk, inv = np.unique(cell, return_inverse=True)
    cnt = np.bincount(inv)
    b = np.bincount(inv, weights=parts["m"]) / cnt
    ob = np.bincount(inv, weights=J["obs"]) / cnt
    fb = np.bincount(inv, weights=J["fc"]) / cnt
    return dict(n_cells=int(len(uk)),
                mean_bias=float(b.mean()), sd_bias=float(b.std(ddof=1)),
                mae_of_cell_bias=float(np.abs(b).mean()),
                rmse_of_cell_bias=float(np.sqrt((b ** 2).mean())),
                min_bias=float(b.min()), max_bias=float(b.max()),
                p10=float(np.percentile(b, 10)), p50=float(np.percentile(b, 50)),
                p90=float(np.percentile(b, 90)),
                corr_cellmean_obs_vs_fc=float(np.corrcoef(ob, fb)[0, 1]),
                cells_wet_bias=int((b > 0).sum()), cells_dry_bias=int((b < 0).sum()))


def main():
    daily, runs, lat, lon, o, s_i, s_date, s_rain, gi, gj = load()
    report = dict(generated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  split_date=SPLIT.isoformat(), alignments={})

    for shift, meta in ALIGNMENTS.items():
        print(f"\n{'=' * 78}\nALIGNMENT: {meta['name']}  ({meta['interval']})\n{'=' * 78}")
        A = dict(meta=meta, leads={})

        # ---------------- lead 1 decomposition -----------------
        J = join(daily, runs, 1, shift, s_i, s_date, s_rain, gi, gj)
        d, parts = decompose(J, f"lead1_{meta['name']}")
        A["lead1"] = d
        A["lead1"]["cell_bias_distribution"] = cell_bias_table(J, parts)

        print(f"\n[C] TOTAL lead-1 error   n={d['n_station_days']}  "
              f"cells={d['n_cells']}  cell-days={d['n_cell_days']}")
        print(f"    MAE {d['mae_total']:.3f}   RMSE {d['rmse_total']:.3f}   "
              f"bias {d['bias_total']:+.3f}   corr {d['corr_total']:.3f}")
        print(f"    observed mean {d['obs_mean']:.3f}   forecast mean {d['fc_mean']:.3f}")

        mg = d["multi_gauge"]
        print(f"\n[A] WITHIN-CELL observation variance (cell-days with >=2 gauges)")
        print(f"    station-days {mg['n_station_days']}   cell-days {mg['n_cell_days']}"
              f"   mean gauges/cell-day {mg['mean_gauges_per_cellday']:.2f}")
        print(f"    MAE {mg['mae']:.3f}   RMSE {mg['rmse']:.3f}   sd {mg['sd']:.3f}   "
              f"variance {mg['variance']:.3f}")

        cb = A["lead1"]["cell_bias_distribution"]
        print(f"\n[B] SYSTEMATIC CELL BIAS (obs cell-mean - forecast), {cb['n_cells']} cells")
        print(f"    mean {cb['mean_bias']:+.3f}   sd {cb['sd_bias']:.3f}   "
              f"MAE {cb['mae_of_cell_bias']:.3f}   RMSE {cb['rmse_of_cell_bias']:.3f}")
        print(f"    p10 {cb['p10']:+.3f}  median {cb['p50']:+.3f}  p90 {cb['p90']:+.3f}"
              f"   range {cb['min_bias']:+.2f}..{cb['max_bias']:+.2f}")
        print(f"    corr(cell obs mean, cell fc mean) {cb['corr_cellmean_obs_vs_fc']:.3f}"
              f"   wet-biased cells {cb['cells_wet_bias']}  dry {cb['cells_dry_bias']}")

        print(f"\n[D] VARIANCE DECOMPOSITION (exact; cross term {d['cross_term']:.2e})")
        t = d["mse_total"]
        print(f"    MSE_total          {t:9.3f}   100.0%")
        print(f"      within-cell      {d['mse_within']:9.3f}   "
              f"{100 * d['mse_within'] / t:5.1f}%")
        print(f"        persistent (in-sample)  {d['mse_within_persistent_insample']:9.3f}"
              f"   {100 * d['mse_within_persistent_insample'] / t:5.1f}%")
        print(f"        transient  (in-sample)  {d['mse_within_transient_insample']:9.3f}"
              f"   {100 * d['mse_within_transient_insample'] / t:5.1f}%")
        print(f"      cell-mean        {d['mse_cellmean']:9.3f}   "
              f"{100 * d['mse_cellmean'] / t:5.1f}%")
        print(f"        systematic (in-sample)  {d['mse_cell_bias_insample']:9.3f}"
              f"   {100 * d['mse_cell_bias_insample'] / t:5.1f}%")
        print(f"        transient  (in-sample)  {d['mse_cell_transient_insample']:9.3f}"
              f"   {100 * d['mse_cell_transient_insample'] / t:5.1f}%")

        oos = d["out_of_sample"]
        if "within_oos_frac_of_total" in oos:
            print(f"\n    OUT OF SAMPLE (offsets from Jun-Jul, evaluated Aug-Sep)")
            print(f"      test station-days {oos['n_test']}   MSE_total(test) "
                  f"{oos['mse_total_test']:.3f}")
            print(f"      within-cell persistent removed  "
                  f"{oos['within_oos_mse_removed']:8.3f}   "
                  f"** R_oos = {100 * oos['within_oos_frac_of_total']:.2f}% **")
            print(f"      cell bias removed               "
                  f"{oos['cellbias_oos_mse_removed']:8.3f}   "
                  f"{100 * oos['cellbias_oos_frac_of_total']:.2f}%")

        # ---------------- leads 1-7 -----------------
        print(f"\n[TASK 5] leads 1-7")
        print(f"    {'lead':>4} {'n':>7} {'MAE':>8} {'RMSE':>8} {'bias':>8} "
              f"{'corr':>7} {'fc spatial sd':>14}")
        for L in range(1, 8):
            JL = join(daily, runs, L, shift, s_i, s_date, s_rain, gi, gj)
            e = JL["obs"] - JL["fc"]
            row = dict(lead=L, n=int(len(e)), mae=float(np.abs(e).mean()),
                       rmse=float(np.sqrt((e ** 2).mean())), bias=float(e.mean()),
                       corr=float(np.corrcoef(JL["obs"], JL["fc"])[0, 1]),
                       fc_spatial_sd=float(daily[:, L - 1].std()))
            A["leads"][L] = row
            print(f"    {L:>4} {row['n']:>7} {row['mae']:>8.3f} {row['rmse']:>8.3f} "
                  f"{row['bias']:>+8.3f} {row['corr']:>7.3f} {row['fc_spatial_sd']:>14.3f}")

        report["alignments"][meta["name"]] = A

        # ---------------- save the join (lead 1) -----------------
        if shift == 1:
            save_join(J, o, lat, lon, meta, runs)

    os.makedirs("analysis", exist_ok=True)
    json.dump(report, open("analysis/error_decomposition_2025.json", "w"), indent=1)
    print("\nwritten analysis/error_decomposition_2025.json")


def save_join(J, o, lat, lon, meta, runs):
    """Task 2: the joined dataset plus a per-record provenance table."""
    codes = o["code"]
    run_dates = [(d - dt.timedelta(days=0)).isoformat() for d in J["date"]]
    np.savez_compressed(
        f"{OUTDIR}/join_jjas2025_lead1.npz",
        station_code=codes[J["st"]],
        station_lat=o["lat"][J["st"]], station_lon=o["lon"][J["st"]],
        gauge_date=np.array([d.isoformat() for d in J["date"]]),
        cell_i=J["ci"].astype(np.int16), cell_j=J["cj"].astype(np.int16),
        cell_lat=lat[J["ci"]], cell_lon=lon[J["cj"]],
        obs_rain_mm=J["obs"].astype(np.float32),
        gfs_rain_mm=J["fc"].astype(np.float32),
        gfs_run_time=np.array([(d - dt.timedelta(days=1)).isoformat() + "T00:00:00Z"
                               for d in J["date"]]),
        gfs_valid_time=np.array([d.isoformat() + "T00:00:00Z" for d in J["date"]]),
        lead_days=np.full(len(J["obs"]), 1, np.int8),
        alignment=np.array([meta["name"]]),
        observation_interval=np.array([meta["interval"]]),
        note=np.array(["gauge date D matched to the GFS accumulation for UTC day D-1; "
                       "no interpolation, no filling, no synthetic values"]))
    with open(f"{OUTDIR}/join_jjas2025_lead1_provenance.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["gauge_date", "observation_interval", "gfs_run_time", "gfs_valid_time",
                    "lead_days", "station_code", "station_lat", "station_lon",
                    "cell_i", "cell_j", "cell_lat", "cell_lon",
                    "observed_rain_mm", "gfs_forecast_rain_mm"])
        for n in range(len(J["obs"])):
            d = J["date"][n]
            w.writerow([d.isoformat(), meta["interval"],
                        (d - dt.timedelta(days=1)).isoformat() + "T00:00:00Z",
                        d.isoformat() + "T00:00:00Z", 1,
                        codes[J["st"][n]], f'{o["lat"][J["st"][n]]:.4f}',
                        f'{o["lon"][J["st"][n]]:.4f}',
                        int(J["ci"][n]), int(J["cj"][n]),
                        f'{lat[J["ci"][n]]:.2f}', f'{lon[J["cj"][n]]:.2f}',
                        f'{J["obs"][n]:.2f}', f'{J["fc"][n]:.4f}'])
    print(f"\n    saved join: {OUTDIR}/join_jjas2025_lead1.npz "
          f"and _provenance.csv ({len(J['obs'])} records)")


if __name__ == "__main__":
    main()

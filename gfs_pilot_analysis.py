"""JJAS 2025 pilot analysis: lead variation, forecast vintage, and skill-vs-lead.

Run: py gfs_pilot_analysis.py

This is a DATA-QUALITY experiment, not model training. Nothing here is fitted; no
parameters are estimated; no model is trained. It answers three questions:

  section 6  do the forecast fields genuinely vary with lead?
  section 5  does the same valid day differ between forecast vintages?
  section 11 how does raw forecast skill change with lead, against a real target?

Target: KSNDMC / National Water Data Portal daily gauge rainfall, JJAS 2025 (real point
observations). The locally available IMD gridded product holds annual and JJAS SUMS for
1901-2024 only -- it has no daily 2025 field -- so it cannot serve as the daily target
here. That is stated rather than worked around.

A 0.25 deg forecast cell is compared against a point gauge inside it. That is a genuine
scale mismatch and it inflates the error; it is reported as a property of the comparison,
not hidden. Nothing below establishes fine-scale forecasting skill.
"""
import datetime as dt
import json

import numpy as np

CUBE = "data/sih26074/gfs/jjas2025_cum.npz"
OBS = "data/ksndmc/ksndmc_daily_jjas.npz"
OUT = "data/sih26074/gfs/pilot_analysis.json"


def daily_from_cumulative(cum):
    """The ONLY admissible construction: successive differences of the cumulative
    records. Summing the cumulative records themselves would double count."""
    return np.diff(cum, axis=1, prepend=np.zeros_like(cum[:, :1]))


def main():
    z = np.load(CUBE, allow_pickle=False)
    cum = z["cum_precip_mm"]
    lat, lon = z["lat"], z["lon"]
    runs = [dt.date.fromisoformat(str(s)) for s in z["run_date"]]
    leads = [int(x) for x in z["lead_days"]]
    daily = daily_from_cumulative(cum)
    out = {}

    # ---------------------------------------------------------------- section 6
    print("[section 6] lead variation, India domain\n")
    print(f"{'lead':>5} {'valid day':>12} {'mean mm/day':>12} {'spatial sd':>11} "
          f"{'max':>8} {'dry %':>7}")
    rows = []
    for i, n in enumerate(leads):
        f = daily[:, i]
        rows.append(dict(lead_days=n, offset_days=n - 1,
                         mean=float(f.mean()), spatial_sd=float(f.std()),
                         max=float(f.max()), dry_pct=float(100 * (f < 0.1).mean())))
        print(f"{n:>5} {'run+' + str(n - 1):>12} {f.mean():>12.3f} {f.std():>11.3f} "
              f"{f.max():>8.1f} {100 * (f < 0.1).mean():>7.1f}")
    out["lead_variation"] = rows

    print("\npairwise field differences between leads of the SAME run "
          "(mean |lead_a - lead_b| over all runs and cells, mm/day)")
    print("        " + "".join(f"{'L' + str(b):>8}" for b in leads))
    pw = {}
    for a in leads:
        line = f"  L{a:<5}"
        for b in leads:
            if b <= a:
                line += f"{'.':>8}"
            else:
                v = float(np.abs(daily[:, a - 1] - daily[:, b - 1]).mean())
                pw[f"{a}-{b}"] = v
                line += f"{v:>8.3f}"
        print(line)
    out["lead_pairwise_mean_abs_diff"] = pw

    # ---------------------------------------------------------------- section 5
    print("\n[section 5] same valid day, different forecast vintages\n")
    idx = {r: i for i, r in enumerate(runs)}
    vint, shown = [], 0
    for r in runs:
        for na in leads:
            v = r + dt.timedelta(days=na - 1)
            for nb in leads:
                rb = v - dt.timedelta(days=nb - 1)
                if nb <= na or rb not in idx:
                    continue
                A, B = daily[idx[r], na - 1], daily[idx[rb], nb - 1]
                d = A - B
                vint.append(dict(valid_date=v.isoformat(),
                                 run_a=r.isoformat(), lead_a=na,
                                 run_b=rb.isoformat(), lead_b=nb,
                                 mae=float(np.abs(d).mean()),
                                 rmse=float(np.sqrt((d ** 2).mean())),
                                 corr=float(np.corrcoef(A.ravel(), B.ravel())[0, 1]),
                                 pct_cells_differ=float(100 * (d != 0).mean())))
    print(f"{'valid date':>12} {'run A':>12} {'lA':>3} {'run B':>12} {'lB':>3} "
          f"{'MAE':>7} {'RMSE':>7} {'corr':>6} {'cells differ %':>15}")
    for x in vint[:12]:
        print(f"{x['valid_date']:>12} {x['run_a']:>12} {x['lead_a']:>3} {x['run_b']:>12} "
              f"{x['lead_b']:>3} {x['mae']:>7.3f} {x['rmse']:>7.3f} {x['corr']:>6.3f} "
              f"{x['pct_cells_differ']:>15.2f}")
    mae = np.array([x["mae"] for x in vint])
    pct = np.array([x["pct_cells_differ"] for x in vint])
    cor = np.array([x["corr"] for x in vint])
    print(f"\n  {len(vint)} vintage pairs")
    print(f"  MAE            mean {mae.mean():.3f}  min {mae.min():.3f}  max {mae.max():.3f}")
    print(f"  corr           mean {cor.mean():.3f}  min {cor.min():.3f}")
    print(f"  cells differing  mean {pct.mean():.2f}%  min {pct.min():.2f}%")
    print(f"  bit-identical pairs: {int((pct == 0).sum())} of {len(vint)}")
    out["vintage"] = dict(n_pairs=len(vint), mae_mean=float(mae.mean()),
                          mae_min=float(mae.min()), corr_mean=float(cor.mean()),
                          pct_cells_differ_mean=float(pct.mean()),
                          pct_cells_differ_min=float(pct.min()),
                          identical_pairs=int((pct == 0).sum()),
                          examples=vint[:12])

    # --------------------------------------------------------------- section 11
    print("\n[section 11] forecast skill vs lead, against real gauge observations\n")
    o = np.load(OBS, allow_pickle=True)
    st_lat, st_lon = o["lat"], o["lon"]
    m = o["obs_year"] == 2025
    s_i, s_doy, s_rain = o["obs_station"][m], o["obs_doy"][m], o["obs_rain"][m]
    s_date = np.array([dt.date(2025, 1, 1) + dt.timedelta(days=int(d) - 1) for d in s_doy])
    # nearest 0.25 deg cell per station (exact grid, no interpolation)
    gi = np.abs(st_lat[:, None] - lat[None, :]).argmin(1)
    gj = np.abs(st_lon[:, None] - lon[None, :]).argmin(1)
    print(f"  gauges {len(st_lat)}, station-days {m.sum()}, "
          f"distinct 0.25 deg cells holding a gauge {len({(a, b) for a, b in zip(gi, gj)})}")
    print(f"  gauges per occupied cell: "
          f"{len(st_lat) / len({(a, b) for a, b in zip(gi, gj)}):.1f} mean\n")
    print(f"{'lead':>5} {'n pairs':>9} {'MAE':>8} {'RMSE':>8} {'bias':>8} {'corr':>7}")
    skill = []
    for i, n in enumerate(leads):
        # valid day for (run r, lead n) is r + (n-1)
        rmap = {r + dt.timedelta(days=n - 1): k for k, r in enumerate(runs)}
        k = np.array([rmap.get(d, -1) for d in s_date])
        ok = k >= 0
        if not ok.any():
            continue
        fc = daily[k[ok], i, gi[s_i[ok]], gj[s_i[ok]]]
        ob = s_rain[ok]
        d = fc - ob
        skill.append(dict(lead_days=n, offset_days=n - 1, n=int(ok.sum()),
                          mae=float(np.abs(d).mean()),
                          rmse=float(np.sqrt((d ** 2).mean())),
                          bias=float(d.mean()),
                          corr=float(np.corrcoef(fc, ob)[0, 1])))
        s = skill[-1]
        print(f"{n:>5} {s['n']:>9} {s['mae']:>8.3f} {s['rmse']:>8.3f} {s['bias']:>8.3f} "
              f"{s['corr']:>7.3f}")
    out["skill_vs_lead"] = skill
    out["skill_note"] = ("0.25 deg forecast cell vs point gauge; scale mismatch inflates "
                         "the error. Target = KSNDMC daily gauge rainfall JJAS 2025. "
                         "This is raw forecast skill, no model, no calibration.")
    obs_mean = float(s_rain.mean())
    out["obs_mean_mm_day"] = obs_mean
    print(f"\n  observed mean {obs_mean:.3f} mm/day, {100 * (s_rain == 0).mean():.1f}% dry")
    if len(skill) > 1:
        print(f"  MAE degradation lead 1 -> lead 7: "
              f"{skill[-1]['mae'] - skill[0]['mae']:+.3f} mm/day")
        print(f"  correlation lead 1 -> lead 7: {skill[0]['corr']:.3f} -> "
              f"{skill[-1]['corr']:.3f}")

    json.dump(out, open(OUT, "w"), indent=1)
    print(f"\nwritten {OUT}")


if __name__ == "__main__":
    main()

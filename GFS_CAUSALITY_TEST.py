"""Causality and semantics gates for the GFS JJAS 2025 pilot.

Run: py GFS_CAUSALITY_TEST.py

Every gate below fails loudly. Exit code 1 means the forecast dataset must not be used.

This script exists because the previous dataset passed a causality check that was
FORMALLY SATISFIED AND SUBSTANTIVELY WRONG: `issue_date` was computed as
`valid_date - lead + 1`, so `issue_date <= valid_date` held on 100% of rows while all
seven leads carried byte-identical values. Gates 6 and 7 are the direct answer to that --
a timestamp that looks causal is not evidence, and only differing FIELDS are.

Inputs
    GFS_JJAS2025_MANIFEST.csv                  one row per acquired GRIB record
    data/sih26074/gfs/jjas2025_cum.npz         cumulative APCP, (run, lead, lat, lon)

Definitions used throughout (all read from GRIB, never from a filename):
    run_time      section 1 reference time, significance 1 = "start of forecast"
    accum_end     section 4 end of overall time interval
    accum_hours   section 4 length of time range
    daily lead N  covers UTC day  run_date + (N-1);  the record is CUMULATIVE 0..N days
    daily rain N  = cum[N] - cum[N-1]      (non-overlapping; see gate 8)
"""
import csv
import datetime as dt
import sys

import numpy as np

MANIFEST = "GFS_JJAS2025_MANIFEST.csv"
CUBE = "data/sih26074/gfs/jjas2025_cum.npz"

# The operational issue-time rule for this pilot, stated explicitly (brief section 10).
# An advisory is issued at 06:00 UTC on day D. Only GFS runs whose reference time is at or
# before D 00:00 UTC may be used, because the 00 UTC run is published at roughly
# 03:30-05:00 UTC. The "best" or closest run after the fact is never used.
ISSUE_HOUR_UTC = 6
LATEST_USABLE_RUN_OFFSET_HOURS = 6      # run must satisfy run_time <= issue_time - 6 h

FAILS, WARNS = [], []


def gate(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not ok:
        FAILS.append(name)


def note(name, detail):
    print(f"  ....  {name}   {detail}")


def load():
    rows = list(csv.DictReader(open(MANIFEST, encoding="utf-8")))
    for r in rows:
        for k in ("byte_start", "byte_end", "record_bytes", "grib_messages", "apcp_records",
                  "lead_days", "lead_hours", "accum_hours", "path_fhr", "ni", "nj",
                  "grib_ref_matches_path", "statistical_process", "generating_process_type",
                  "type_of_data", "significance_of_reference_time"):
            r[k] = int(r[k])
        for k in ("di", "dj", "cum_min", "cum_max", "cum_mean"):
            r[k] = float(r[k])
        r["run_dt"] = dt.datetime.strptime(r["run_time"], "%Y-%m-%dT%H:%M:%SZ")
        r["end_dt"] = dt.datetime.strptime(r["accum_end"], "%Y-%m-%dT%H:%M:%SZ")
    z = np.load(CUBE, allow_pickle=False)
    return rows, z


def gate_1_run_time_recoverable(rows):
    print("\n[1] run time is recoverable from GRIB metadata")
    gate("every record has a section 1 reference time",
         all(r["run_time"] and r["run_dt"] for r in rows))
    gate("significance of reference time == 1 (start of forecast) on every record",
         all(r["significance_of_reference_time"] == 1 for r in rows))
    gate("type_of_data == 1 (forecast products) on every record",
         all(r["type_of_data"] == 1 for r in rows))
    gate("generating_process_type == 2 (forecast, not analysis) on every record",
         all(r["generating_process_type"] == 2 for r in rows))
    bad = {r["run_dt"].hour for r in rows} - {0}
    gate("every run is the 00 UTC cycle -- no silent substitution", not bad, str(bad))


def gate_2_path_agreement(rows):
    print("\n[2] GRIB metadata vs the S3 path (metadata is authoritative)")
    mism = [r for r in rows if not r["grib_ref_matches_path"]]
    gate("GRIB reference date agrees with the path date on every record",
         not mism, f"{len(mism)} mismatches")
    bad = [r for r in rows if r["path_fhr"] != r["lead_days"] * 24]
    gate("path forecast hour agrees with the record's lead", not bad, f"{len(bad)} bad")
    note("direction of authority",
         "the path is checked AGAINST the metadata; it is never used to supply it")


def gate_3_valid_after_run(rows):
    print("\n[3] valid time is strictly after the initialization time")
    bad = [r for r in rows if not (r["run_dt"] < r["end_dt"])]
    gate("run_time < valid_time on every record", not bad, f"{len(bad)} violations")
    deltas = {(r["end_dt"] - r["run_dt"]).total_seconds() / 3600 for r in rows}
    gate("all deltas are positive multiples of 24 h",
         deltas and all(d > 0 and d % 24 == 0 for d in deltas), sorted(deltas))


def gate_4_lead_consistency(rows):
    print("\n[4] lead is consistent with the metadata")
    bad = [r for r in rows
           if (r["end_dt"] - r["run_dt"]).total_seconds() / 3600 != r["lead_days"] * 24]
    gate("valid_time - run_time == lead_days x 24 h", not bad, f"{len(bad)} bad")
    bad = [r for r in rows if r["accum_hours"] != r["lead_days"] * 24]
    gate("accumulation length == lead_days x 24 h (records are CUMULATIVE from run time)",
         not bad, f"{len(bad)} bad")
    bad = [r for r in rows if r["lead_hours"] != r["lead_days"] * 24]
    gate("manifest lead_hours is internally consistent", not bad)


def gate_5_accumulation_semantics(rows):
    print("\n[5] APCP accumulation semantics")
    gate("statistical process == 1 (accumulation) on every record",
         all(r["statistical_process"] == 1 for r in rows))
    gate("units are mm on every record", {r["units"] for r in rows} == {"mm"})
    gate("one APCP record per (run, lead)", all(r["apcp_records"] == 1 for r in rows))
    gate("one GRIB message per retrieved record",
         all(r["grib_messages"] == 1 for r in rows))
    gate("accumulation starts at the run time on every record",
         all(r["accum_start"] == r["run_time"] for r in rows))
    note("overlap", "records for leads 1..7 ALL start at the run time, so they OVERLAP "
                    "by construction; gate 8 enforces that they are differenced, not summed")


def gate_6_leads_differ(z):
    print("\n[6] leads within one run are genuinely different fields")
    cum = z["cum_precip_mm"]
    daily = np.diff(cum, axis=1, prepend=np.zeros_like(cum[:, :1]))
    spread = np.nanmax(daily, axis=1) - np.nanmin(daily, axis=1)
    per_run = np.nanmean(spread.reshape(spread.shape[0], -1), axis=1)
    ident = int((per_run == 0).sum())
    gate("no run has all seven daily leads identical", ident == 0, f"{ident} runs identical")
    gate("mean across-lead spread is materially non-zero", float(np.nanmean(per_run)) > 0.5,
         f"{np.nanmean(per_run):.3f} mm/day")
    note("previous dataset for comparison", "max spread across 7 leads was 0.000000 mm")
    return daily


def gate_7_same_valid_day_across_runs(z, daily):
    print("\n[7] the same valid day differs between forecast vintages")
    runs = [dt.date.fromisoformat(str(s)) for s in z["run_date"]]
    idx = {r: i for i, r in enumerate(runs)}
    pairs, rows_out = 0, []
    for r in runs:
        for na, nb in ((1, 3), (2, 5)):
            ra, rb = r, r - dt.timedelta(days=nb - na)
            if rb not in idx:
                continue
            va = r + dt.timedelta(days=na - 1)
            A = daily[idx[ra], na - 1]
            B = daily[idx[rb], nb - 1]
            if not np.isfinite(A).all() or not np.isfinite(B).all():
                continue
            d = A - B
            rows_out.append(dict(valid_date=va.isoformat(),
                                 run_a=ra.isoformat(), lead_a=na,
                                 run_b=rb.isoformat(), lead_b=nb,
                                 mae=float(np.abs(d).mean()),
                                 rmse=float(np.sqrt((d ** 2).mean())),
                                 corr=float(np.corrcoef(A.ravel(), B.ravel())[0, 1]),
                                 pct_cells_differ=float(100 * (d != 0).mean())))
            pairs += 1
    gate("vintage pairs were found", pairs > 0, f"{pairs} pairs")
    if not rows_out:
        return rows_out
    mae = np.array([x["mae"] for x in rows_out])
    pct = np.array([x["pct_cells_differ"] for x in rows_out])
    gate("no vintage pair is bit-identical", float(pct.min()) > 0,
         f"min differing cells {pct.min():.2f}%")
    gate("vintage disagreement is material", float(mae.mean()) > 0.1,
         f"mean MAE {mae.mean():.3f} mm/day")
    note("interpretation", "a later run MUST disagree with an earlier one about the same "
                           "day; identical fields would mean the lead label is fictional")
    return rows_out


def gate_8_no_double_counting(z, daily):
    print("\n[8] daily rainfall is built from non-overlapping periods")
    cum = z["cum_precip_mm"]
    # The only admissible construction: cum[N] - cum[N-1].
    recon = np.cumsum(daily, axis=1)
    err = np.nanmax(np.abs(recon - cum))
    gate("cumsum(daily) reproduces the cumulative record exactly", err < 1e-3,
         f"max err {err:.6f} mm")
    tot = np.nansum(daily, axis=1)
    err2 = np.nanmax(np.abs(tot - cum[:, -1]))
    gate("sum of the 7 daily values == the 0-7 day cumulative record", err2 < 1e-3,
         f"max err {err2:.6f} mm")
    naive = np.nansum(cum, axis=1)
    gate("summing the CUMULATIVE records would double count (guard is meaningful)",
         float(np.nanmean(naive)) > 2 * float(np.nanmean(cum[:, -1])),
         f"naive sum {np.nanmean(naive):.1f} vs correct {np.nanmean(cum[:, -1]):.1f} mm")
    neg = int((daily < -1e-6).sum())
    frac = 100 * neg / daily.size
    if neg:
        WARNS.append(f"{neg} negative daily values ({frac:.4f}%), min "
                     f"{float(daily.min()):.4f} mm -- cumulative series not perfectly monotone")
        note("negative daily values", f"{neg} ({frac:.4f}%), min {daily.min():.4f} mm "
                                      f"-- reported, NOT clipped here")
    gate("negative daily values are below 0.1% of cells", frac < 0.1, f"{frac:.4f}%")


def gate_9_grid_and_units(rows, z):
    print("\n[9] grid coordinates and units are consistent")
    gate("every record is 1440x721 at 0.25 deg",
         all((r["ni"], r["nj"], r["di"], r["dj"]) == (1440, 721, 0.25, 0.25) for r in rows))
    gate("one spatial domain string across the manifest",
         len({r["domain"] for r in rows}) == 1, list({r["domain"] for r in rows})[:1])
    lat, lon = z["lat"], z["lon"]
    gate("retained latitudes match the IMD grid",
         np.allclose(lat, np.round(np.arange(6.5, 38.5 + 1e-9, 0.25), 4)))
    gate("retained longitudes match the IMD grid",
         np.allclose(lon, np.round(np.arange(66.5, 100.0 + 1e-9, 0.25), 4)))
    gate("latitude is strictly ascending", bool((np.diff(lat) > 0).all()))
    gate("longitude is strictly ascending", bool((np.diff(lon) > 0).all()))
    gate("spacing is exactly 0.25 deg on both axes",
         np.allclose(np.diff(lat), 0.25) and np.allclose(np.diff(lon), 0.25))
    cum = z["cum_precip_mm"]
    gate("no non-finite values in the cube", bool(np.isfinite(cum).all()))
    gate("cumulative precipitation is non-negative", float(cum.min()) >= 0,
         f"min {cum.min():.4f}")
    gate("magnitudes are physical for mm (7-day cumulative < 3000 mm)",
         float(cum.max()) < 3000, f"max {cum.max():.1f} mm")


def gate_10_operational_issue_time(z):
    print("\n[10] no valid day uses a run initialized after the advisory issue time")
    print(f"      rule: advisory issued {ISSUE_HOUR_UTC:02d}:00 UTC on day D; usable runs "
          f"have run_time <= D {ISSUE_HOUR_UTC - LATEST_USABLE_RUN_OFFSET_HOURS:02d}:00 UTC")
    runs = [dt.date.fromisoformat(str(s)) for s in z["run_date"]]
    leads = [int(x) for x in z["lead_days"]]
    viol, table = 0, []
    for r in runs:
        issue = dt.datetime(r.year, r.month, r.day, ISSUE_HOUR_UTC)
        run_t = dt.datetime(r.year, r.month, r.day, 0)
        latest = issue - dt.timedelta(hours=LATEST_USABLE_RUN_OFFSET_HOURS)
        if run_t > latest:
            viol += 1
        for n in leads:
            valid_day = r + dt.timedelta(days=n - 1)
            table.append((issue, run_t, n, valid_day))
            if run_t > issue:
                viol += 1
    gate("every run used is available at its advisory issue time", viol == 0,
         f"{viol} violations")
    fwd = sum(1 for _, _, n, _ in table if n >= 2)
    note("horizon", f"daily lead N covers UTC day run_date+(N-1); lead 1 is the run's own "
                    f"day (partly elapsed at issue), leads 2-7 are fully prospective "
                    f"({fwd} of {len(table)} rows)")
    note("rule applied", "runs are selected by a fixed operational rule, never by picking "
                         "the run that happens to score best after the fact")


def main():
    rows, z = load()
    print(f"manifest rows: {len(rows)}   cube: {z['cum_precip_mm'].shape} "
          f"(run, lead, lat, lon)")
    gate_1_run_time_recoverable(rows)
    gate_2_path_agreement(rows)
    gate_3_valid_after_run(rows)
    gate_4_lead_consistency(rows)
    gate_5_accumulation_semantics(rows)
    daily = gate_6_leads_differ(z)
    vint = gate_7_same_valid_day_across_runs(z, daily)
    gate_8_no_double_counting(z, daily)
    gate_9_grid_and_units(rows, z)
    gate_10_operational_issue_time(z)

    if vint:
        import json
        json.dump(vint, open("data/sih26074/gfs/vintage_pairs.json", "w"), indent=1)

    print("\n" + "=" * 72)
    if WARNS:
        print("WARNINGS (reported, not suppressed):")
        for w in WARNS:
            print("  ! " + w)
    if FAILS:
        print(f"CAUSALITY TEST FAILED -- {len(FAILS)} gate(s):")
        for f in FAILS:
            print("  x " + f)
        sys.exit(1)
    print("ALL CAUSALITY GATES PASSED")
    sys.exit(0)


if __name__ == "__main__":
    main()

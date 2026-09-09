"""
Descriptive resolution analysis of the IMD 0.25 degree gridded rainfall record.

    py GRID_RESOLUTION_TEST.py

Answers, before any model is fitted:

  * raw data integrity  -- dimensions, orientation, continuity, missing values,
    negatives, suspicious zeros, duplicate coordinates, land mask
  * does the 0.25 deg grid contain real spatial variation that DISAPPEARS when
    aggregated to coarser units?  (the premise the whole downscaling idea rests on)

Reads only the derived aggregates written by prepare_imd_grid.py. Touches no
frozen file.
"""
from __future__ import annotations

import json
import os

import numpy as np

GRID_DIR = os.path.join("data", "imd_grid")
NPZ = os.path.join(GRID_DIR, "imd_grid_annual.npz")

# A cell-year is usable only if nearly the whole year was observed. Missing days
# are excluded from sums by prepare_imd_grid.py, never zero-filled, so a year with
# many missing days would otherwise masquerade as a dry year.
MAX_MISSING_DAYS = 5          # of 365/366  (~1.4%)
MAX_MISSING_JJAS = 2          # of 122


def load():
    if not os.path.exists(NPZ):
        raise SystemExit(f"{NPZ} not found -- run prepare_imd_grid.py first")
    d = np.load(NPZ, allow_pickle=False)
    return {k: d[k] for k in d.files}


def h(title):
    print("\n" + "=" * 74)
    print(title)
    print("=" * 74)


# --------------------------------------------------------------------------- QC
def integrity(D):
    h("1. RAW DATA INTEGRITY")
    lat, lon, years = D["lat"], D["lon"], D["years"]
    ann, jja = D["annual_sum"], D["jjas_sum"]
    av, jv = D["annual_valid"], D["jjas_valid"]
    diy = D["days_in_year"]

    ny, nlat, nlon = ann.shape
    print(f"grid                 : {nlat} lat x {nlon} lon = {nlat*nlon:,} cells")
    print(f"latitude             : {lat[0]:.2f} .. {lat[-1]:.2f}  step {lat[1]-lat[0]:.2f}  "
          f"({'ascending' if lat[1] > lat[0] else 'DESCENDING'})")
    print(f"longitude            : {lon[0]:.2f} .. {lon[-1]:.2f}  step {lon[1]-lon[0]:.2f}  "
          f"({'ascending' if lon[1] > lon[0] else 'DESCENDING'})")
    print(f"years                : {years[0]} .. {years[-1]}  n={ny}")
    gaps = np.diff(years)
    print(f"year continuity      : {'continuous' if np.all(gaps == 1) else 'GAPS ' + str(years[:-1][gaps != 1])}")
    print(f"duplicate years      : {ny - len(set(years.tolist()))}")
    print(f"time steps total     : {int(diy.sum()):,} days")
    print(f"leap years seen      : {int((diy == 366).sum())}")

    # duplicate coordinates
    dup = (len(lat) - len(np.unique(lat))) + (len(lon) - len(np.unique(lon)))
    print(f"duplicate coords     : {dup}")

    # Land mask: a cell is land/in-domain if it was ever observed.
    ever = (av > 0).any(axis=0)
    print(f"\nland (in-domain) cells: {int(ever.sum()):,} of {nlat*nlon:,} "
          f"({100*ever.sum()/(nlat*nlon):.1f}%) -- the rest is sea/outside India")

    # missing-day statistics over land only
    land_av = av[:, ever]
    miss = diy[:, None] - land_av
    print(f"missing days, land cell-years:")
    print(f"   mean {miss.mean():.2f}   median {np.median(miss):.0f}   max {miss.max()}")
    print(f"   cell-years with 0 missing : {100*(miss == 0).mean():.2f}%")
    print(f"   cell-years with >{MAX_MISSING_DAYS} missing: {100*(miss > MAX_MISSING_DAYS).mean():.3f}%")
    frac_missing = miss.sum() / (land_av.size * diy.mean())
    print(f"   overall missing-data fraction: {100*frac_missing:.4f}%")

    # anomalies -- reported, not repaired
    land_ann = ann[:, ever]
    print(f"\nanomaly probes (reported, NOT silently cleaned):")
    print(f"   negative annual totals   : {int((land_ann < 0).sum())}")
    zero = (land_ann == 0)
    print(f"   exactly-zero annual totals: {int(zero.sum())} "
          f"({100*zero.mean():.4f}% of land cell-years)")
    if zero.any():
        zy = years[np.where(zero.any(axis=1))[0]]
        print(f"     -> years involved: {zy.tolist()[:12]}{' ...' if len(zy) > 12 else ''}")
    print(f"   annual total > 12,000 mm : {int((land_ann > 12000).sum())}")
    print(f"   max annual total         : {land_ann.max():,.1f} mm")
    print(f"   JJAS > annual (impossible): {int((jja[:, ever] > land_ann + 1e-3).sum())}")

    ck = os.path.join(GRID_DIR, "checksums.json")
    if os.path.exists(ck):
        m = json.load(open(ck, encoding="utf-8"))
        neg = sum(f["n_negative"] for f in m["files"])
        print(f"\nnegative DAILY values (non-missing), all years: {neg}")
        print(f"max daily rainfall in record: {max(f['max_daily'] for f in m['files']):,.1f} mm")
    return ever


def usable_mask(D, ever):
    """Boolean [year, cell] over land cells: is this cell-year usable?"""
    diy = D["days_in_year"]
    av = D["annual_valid"][:, ever]
    jv = D["jjas_valid"][:, ever]
    ok = ((diy[:, None] - av) <= MAX_MISSING_DAYS) & ((122 - jv) <= MAX_MISSING_JJAS)
    return ok


# ------------------------------------------------------------------ resolution
def blocks(lat, lon, ever, deg):
    """Assign each land cell to a coarse deg x deg block. Returns integer labels."""
    LA, LO = np.meshgrid(lat, lon, indexing="ij")
    bi = np.floor((LA - lat[0]) / deg).astype(int)
    bj = np.floor((LO - lon[0]) / deg).astype(int)
    lab = bi * 10_000 + bj
    return lab[ever]


def variance_decomposition(D, ever, ok):
    h("2. DOES FINE-SCALE VARIATION SURVIVE AGGREGATION?")
    lat, lon, years = D["lat"], D["lon"], D["years"]
    ann = D["annual_sum"][:, ever]

    print("Spatial statistics of ANNUAL rainfall at 0.25 deg, per year (usable cells):\n")
    print(f"{'year':>6} {'n':>6} {'mean':>9} {'std':>8} {'min':>8} {'p10':>8} "
          f"{'p50':>8} {'p90':>8} {'max':>9}")
    show = [int(y) for y in (years[0], years[len(years)//4], years[len(years)//2],
                             years[3*len(years)//4], years[-1])]
    for i, y in enumerate(years):
        if int(y) not in show:
            continue
        v = ann[i][ok[i]]
        print(f"{y:>6} {v.size:>6} {v.mean():>9.1f} {v.std():>8.1f} {v.min():>8.1f} "
              f"{np.percentile(v,10):>8.1f} {np.percentile(v,50):>8.1f} "
              f"{np.percentile(v,90):>8.1f} {v.max():>9.1f}")

    allstd = np.array([ann[i][ok[i]].std() for i in range(len(years))])
    print(f"\nacross all {len(years)} years: mean spatial std = {allstd.mean():.1f} mm "
          f"(range {allstd.min():.1f} - {allstd.max():.1f})")

    print("\nVariance decomposition -- how much 0.25 deg spatial variance is LOST")
    print("when cells are aggregated into coarser units:\n")
    print(f"{'coarse unit':>14} {'units':>7} {'cells/unit':>11} {'between':>10} "
          f"{'within':>10} {'% within':>9}")
    results = {}
    for deg, name in ((1.0, "1.0 deg"), (2.0, "2.0 deg"), (3.0, "3.0 deg")):
        lab = blocks(lat, lon, ever, deg)
        bet_l, wit_l, nun, cpu = [], [], [], []
        for i in range(len(years)):
            m = ok[i]
            v, g = ann[i][m], lab[m]
            uq, inv = np.unique(g, return_inverse=True)
            gm = np.bincount(inv, weights=v) / np.bincount(inv)
            grand = v.mean()
            # total = between + within  (population decomposition)
            between = (np.bincount(inv) * (gm - grand) ** 2).sum() / v.size
            within = ((v - gm[inv]) ** 2).sum() / v.size
            bet_l.append(between); wit_l.append(within)
            nun.append(uq.size); cpu.append(v.size / uq.size)
        b, w = np.mean(bet_l), np.mean(wit_l)
        pct = 100 * w / (b + w)
        results[deg] = dict(between=b, within=w, pct_within=pct,
                            units=np.mean(nun), cells_per_unit=np.mean(cpu))
        print(f"{name:>14} {np.mean(nun):>7.0f} {np.mean(cpu):>11.1f} "
              f"{b:>10.0f} {w:>10.0f} {pct:>8.1f}%")

    print("\n'% within' is the share of total spatial variance that lies INSIDE coarse")
    print("units -- exactly the variance a coarse-only model must discard, and the")
    print("variance a downscaler would have to recover. Std equivalents:")
    for deg in results:
        r = results[deg]
        print(f"   {deg:.1f} deg: within-unit std = {np.sqrt(r['within']):>7.1f} mm   "
              f"between-unit std = {np.sqrt(r['between']):>7.1f} mm")
    return results


def compare_to_baseline(D, ever, ok):
    h("3. COMPARISON WITH THE FROZEN 36-SUBDIVISION DATASET")
    csv = os.path.join("data", "rainfall_1901_2017.csv")
    if not os.path.exists(csv):
        print("subdivision CSV not found -- skipped")
        return
    import csv as _csv
    rows = list(_csv.DictReader(open(csv, encoding="utf-8")))
    sub_ann, sub_year = {}, {}
    for r in rows:
        try:
            y = int(r["YEAR"]); a = float(r["ANNUAL"])
        except (ValueError, KeyError):
            continue
        sub_year.setdefault(y, []).append(a)
    ys = sorted(k for k in sub_year if len(sub_year[k]) >= 30)
    sub_std = np.array([np.std(sub_year[y]) for y in ys])
    print(f"36-subdivision annual rainfall, {len(ys)} years:")
    print(f"   mean spatial std across 36 units : {sub_std.mean():>8.1f} mm")

    years = D["years"]
    ann = D["annual_sum"][:, ever]
    sel = [i for i, y in enumerate(years) if int(y) in set(ys)]
    grid_std = np.array([ann[i][ok[i]].std() for i in sel])
    print(f"0.25 deg grid, same {len(sel)} years:")
    print(f"   mean spatial std across cells    : {grid_std.mean():>8.1f} mm")
    print(f"\nratio (grid std / subdivision std) : {grid_std.mean()/sub_std.mean():>8.2f}x")
    print("\nNote: these are different spatial supports, so this is a scale comparison,")
    print("not a like-for-like error metric. The 36 subdivisions are area aggregates;")
    print("the grid cells are ~700 km2 each.")


def main():
    D = load()
    ever = integrity(D)
    ok = usable_mask(D, ever)
    n_land = int(ever.sum())
    print(f"\nusable cell-years: {int(ok.sum()):,} of {ok.size:,} "
          f"({100*ok.mean():.2f}%)  [rule: <={MAX_MISSING_DAYS} missing days/yr, "
          f"<={MAX_MISSING_JJAS} missing JJAS days]")
    print(f"land cells: {n_land:,}")
    variance_decomposition(D, ever, ok)
    compare_to_baseline(D, ever, ok)
    print()


if __name__ == "__main__":
    main()

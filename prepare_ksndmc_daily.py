"""
Build the Karnataka DAILY JJAS gauge dataset for the atmospheric-state phase.

    py prepare_ksndmc_daily.py

Source: National Water Data Portal (Ministry of Jal Shakti), dataset
"Rainfall Manual Daily Karnataka", licence Other (Open). Chunked CSVs carrying
Station Code, GP name/code, latitude, longitude, monitoring date and daily
rainfall in mm.

Unlike the annual 2023 file used in the previous phase, this is a COMPLETE daily
series -- dry days are recorded as 0, not omitted -- so seasonal quantities can
be computed without ever treating "not observed" as "no rain".

Keeps June-September only. Attaches terrain from the ETOPO 2022 30 arc-second
window already acquired by prepare_ksndmc.py, including the raw elevation
gradients needed to dot against each day's wind.

NO RAINFALL IS FABRICATED OR INTERPOLATED. Rows failing QC are dropped and counted.
"""
from __future__ import annotations

import csv
import collections
import datetime as dt
import glob
import hashlib
import json
import os

import numpy as np

import prepare_ksndmc as P

VERSION = "ksndmc-daily-prep-1.0.0"
RAW = os.path.join("data", "ksndmc", "raw")
OUT_DIR = os.path.join("data", "ksndmc")

# ---------------------------------------------------------------------------
# PREDECLARED QUALITY CONTROL, fixed before any result was computed.
# ---------------------------------------------------------------------------
QC_RULES = {
    "date_parse": "monitoring date must parse as dd-mm-YYYY",
    "rain_numeric": "daily rainfall must be numeric",
    "rain_nonneg": "daily rainfall >= 0 (negatives are instrument faults)",
    "rain_ceiling": ("daily rainfall <= 1000 mm -- above India's highest recorded "
                     "daily total outside the Meghalaya hills, so such values are "
                     "telemetry faults (cumulative counters that failed to reset), "
                     "not weather"),
    "coord_valid": "coordinates finite and inside Karnataka",
    "season_complete": ("a station-year is used only if >= 100 of the 122 JJAS days "
                        "are present, so seasonal quantities are not built from "
                        "fragments"),
}
RAIN_CEILING_MM = 1000.0
MIN_JJAS_DAYS = 100
JJAS = (6, 9)


def main() -> int:
    files = sorted(glob.glob(os.path.join(RAW, "karnataka_rainfall_data_*.csv")))
    if not files:
        raise SystemExit("FAIL: no daily rainfall CSVs found")
    print("=" * 74)
    print(f"KARNATAKA DAILY JJAS GAUGE DATASET   {VERSION}")
    print("=" * 74)
    for f in files:
        print(f"  {os.path.basename(f):<44} {os.path.getsize(f):>13,} bytes")

    qc = collections.Counter()
    meta = {}                       # code -> (lat, lon, gp_code, district)
    recs = collections.defaultdict(list)   # code -> [(year, doy, mm)]
    total = 0
    for f in files:
        with open(f, encoding="utf-8", errors="replace", newline="") as fh:
            rd = csv.DictReader(fh)
            rain_col = next(c for c in rd.fieldnames if c.startswith("Rainfal"))
            for r in rd:
                total += 1
                try:
                    d = dt.datetime.strptime(r["Monitoring Date"], "%d-%m-%Y").date()
                except (TypeError, ValueError):
                    qc["date_parse"] += 1
                    continue
                if not (JJAS[0] <= d.month <= JJAS[1]):
                    continue
                try:
                    mm = float(r[rain_col])
                except (TypeError, ValueError):
                    qc["rain_numeric"] += 1
                    continue
                if mm < 0:
                    qc["rain_nonneg"] += 1
                    continue
                if mm > RAIN_CEILING_MM:
                    qc["rain_ceiling"] += 1
                    continue
                code = r["Station Code"]
                if code not in meta:
                    try:
                        la, lo = float(r["Latitude"]), float(r["Longitude"])
                    except (TypeError, ValueError):
                        meta[code] = None
                        qc["coord_valid"] += 1
                        continue
                    if not (11.0 < la < 19.0 and 73.5 < lo < 79.0):
                        meta[code] = None
                        qc["coord_valid"] += 1
                        continue
                    meta[code] = (la, lo, r.get("GP Code", ""), r.get("District", ""))
                if meta[code] is None:
                    continue
                recs[code].append((d.year, d.timetuple().tm_yday, mm))
        print(f"  parsed {os.path.basename(f)}  running JJAS stations: {len(recs):,}",
              flush=True)

    print(f"\nrows read: {total:,}")
    for k, n in qc.items():
        print(f"  dropped {k:<16}: {n:>8,}   [{QC_RULES[k]}]")

    # ---- season completeness -----------------------------------------------
    codes, lat, lon, gp, dist = [], [], [], [], []
    s_idx, s_year, s_doy, s_rain = [], [], [], []
    dropped_sy = kept_sy = 0
    for code, rows in recs.items():
        by_year = collections.defaultdict(list)
        for y, doy, mm in rows:
            by_year[y].append((doy, mm))
        good = {y: v for y, v in by_year.items() if len(v) >= MIN_JJAS_DAYS}
        dropped_sy += len(by_year) - len(good)
        if not good:
            continue
        i = len(codes)
        la, lo, g, dd = meta[code]
        codes.append(code); lat.append(la); lon.append(lo); gp.append(g); dist.append(dd)
        for y, v in good.items():
            kept_sy += 1
            for doy, mm in v:
                s_idx.append(i); s_year.append(y); s_doy.append(doy); s_rain.append(mm)
    qc["season_complete"] = dropped_sy

    lat = np.array(lat); lon = np.array(lon)
    s_idx = np.array(s_idx, np.int32); s_year = np.array(s_year, np.int16)
    s_doy = np.array(s_doy, np.int16); s_rain = np.array(s_rain, np.float32)
    print(f"  dropped season_complete : {dropped_sy:>8,}   "
          f"[{QC_RULES['season_complete']}]")
    print(f"\nstations {len(codes):,}   station-years {kept_sy:,}   "
          f"station-days {len(s_rain):,}")
    print(f"years {s_year.min()}..{s_year.max()}")
    print(f"daily rainfall: zeros {100*(s_rain==0).mean():.1f}%  "
          f"mean {s_rain.mean():.2f}  p99 {np.percentile(s_rain,99):.1f}  "
          f"max {s_rain.max():.1f} mm")

    # ---- terrain at each station, from the DEM already acquired -------------
    i0 = int(round((P.WIN_LAT[0] + 90.0) / P.DEM_RES))
    i1 = int(round((P.WIN_LAT[1] + 90.0) / P.DEM_RES))
    j0 = int(round((P.WIN_LON[0] + 180.0) / P.DEM_RES))
    j1 = int(round((P.WIN_LON[1] + 180.0) / P.DEM_RES))
    nlat, nlon = i1 - i0, j1 - j0
    dlat = P.parse_dods(P.fetch(f"{P.DEM_BASE}.dods?lat[{i0}:1:{i1-1}]",
                                os.path.join(RAW, "etopo30s_ka_lat.dods")),
                        (nlat,), ">f8")
    dlon = P.parse_dods(P.fetch(f"{P.DEM_BASE}.dods?lon[{j0}:1:{j1-1}]",
                                os.path.join(RAW, "etopo30s_ka_lon.dods")),
                        (nlon,), ">f8")
    z = P.parse_dods(P.fetch(f"{P.DEM_BASE}.dods?z[{i0}:1:{i1-1}][{j0}:1:{j1-1}]",
                             os.path.join(RAW, "etopo30s_ka_z.dods")),
                     (nlat, nlon), ">f4").astype(np.float64)
    if not (dlat[1] > dlat[0]) or z.max() < 1000:
        raise SystemExit("FAIL: DEM axis/coverage check failed")
    land = z > 0
    e = np.where(land, z, 0.0)

    # Identical gradient formulation to TERRAIN_FLOW_TEST.build_fields.
    DEG_M = 111320.0
    dy = P.DEM_RES * DEG_M
    dx = P.DEM_RES * DEG_M * np.cos(np.radians(dlat))[:, None]
    ge = np.gradient(e, axis=1) / dx           # eastward gradient, m/m
    gn = np.gradient(e, axis=0) / dy           # northward gradient, m/m
    slope_mag = np.hypot(ge, gn)
    exx = np.gradient(ge, axis=1) / dx
    eyy = np.gradient(gn, axis=0) / dy
    exy = np.gradient(ge, axis=0) / dy
    laplacian = exx + eyy
    k = 3
    pad = np.pad(e, k, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (2 * k + 1, 2 * k + 1))
    elev_std = win.std(axis=(-2, -1))
    elev_relief = win.max(axis=(-2, -1)) - win.min(axis=(-2, -1))

    si = np.clip(np.rint((lat - dlat[0]) / P.DEM_RES), 0, nlat - 1).astype(int)
    sj = np.clip(np.rint((lon - dlon[0]) / P.DEM_RES), 0, nlon - 1).astype(int)
    out = dict(code=np.array(codes), lat=lat, lon=lon,
               gp_code=np.array(gp), district=np.array(dist),
               elev_mean=e[si, sj], elev_std=elev_std[si, sj],
               elev_relief=elev_relief[si, sj], slope_mag=slope_mag[si, sj],
               laplacian=laplacian[si, sj],
               grad_e=ge[si, sj], grad_n=gn[si, sj],
               hess_xx=exx[si, sj], hess_yy=eyy[si, sj], hess_xy=exy[si, sj],
               obs_station=s_idx, obs_year=s_year, obs_doy=s_doy, obs_rain=s_rain)
    print(f"\nterrain at stations: elevation {out['elev_mean'].min():.0f}.."
          f"{out['elev_mean'].max():.0f} m   relief up to "
          f"{out['elev_relief'].max():.0f} m")
    key = (np.floor(lat / 0.25).astype(int) * 10000 + np.floor(lon / 0.25).astype(int))
    uq, cnt = np.unique(key, return_counts=True)
    print(f"0.25 deg cells occupied {len(uq)}   stations/cell median "
          f"{int(np.median(cnt))} max {cnt.max()}")

    os.makedirs(OUT_DIR, exist_ok=True)
    p = os.path.join(OUT_DIR, "ksndmc_daily_jjas.npz")
    np.savez_compressed(p, **out)
    prov = dict(version=VERSION,
                source="National Water Data Portal, Rainfall Manual Daily Karnataka",
                licence="Other (Open)", season="June-September",
                qc_rules=QC_RULES, qc_dropped=dict(qc),
                rain_ceiling_mm=RAIN_CEILING_MM, min_jjas_days=MIN_JJAS_DAYS,
                stations=int(len(codes)), station_years=int(kept_sy),
                station_days=int(len(s_rain)),
                years=[int(s_year.min()), int(s_year.max())],
                files={os.path.basename(f):
                       hashlib.sha256(open(f, "rb").read()).hexdigest()
                       for f in files},
                dem="ETOPO 2022 30 arc-second, window from prepare_ksndmc.py")
    json.dump(prov, open(os.path.join(OUT_DIR, "ksndmc_daily_provenance.json"), "w"),
              indent=2)
    print(f"\nwrote {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

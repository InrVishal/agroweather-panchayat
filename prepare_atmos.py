"""
Acquire daily atmospheric state over Karnataka for the atmospheric-state phase.

    py prepare_atmos.py [--y0 2013] [--y1 2025]

Source: NCEP/NCAR Reanalysis 1 *Dailies*, NOAA PSL THREDDS OPeNDAP.
Same provider and access route as prepare_flow.py, which used the monthly
long-term means; this pulls the DAILY fields, which is the entire point of the
phase -- the previous experiments used a 1981-2010 JJAS climatology, so every
covariate was time-invariant.

    https://psl.noaa.gov/thredds/dodsC/Datasets/ncep.reanalysis/Dailies/

WHY NCEP AND NOT ERA5
  ERA5 at 0.25 deg would be finer. Both credential-free routes to it failed on
  practical grounds, and both were checked rather than assumed:
    * Copernicus CDS and NOAA RDA require registration. No credentials are
      requested in this project.
    * ARCO-ERA5 on Google Cloud is public, but its 0.25 deg archives are chunked
      one global field per timestep, so extracting a Karnataka-sized window for
      ~1,500 days across ~10 variables would transfer tens of gigabytes to keep
      a few megabytes. Rejected on cost, not availability.
    * AWS era5-pds returned HTTP 403 to anonymous listing.
  NCEP R1 supports genuine server-side spatial subsetting, covers 2013-2025
  completely, and carries every variable class the phase calls for.

  The cost is resolution: 2.5 deg (~275 km), so roughly 20 grid points span
  Karnataka. This means the atmospheric fields supply mainly TEMPORAL regime
  information and very little spatial gradient. That is a real limitation, and
  it is also a safeguard: a fine-scale atmospheric field could act as a spatial
  lookup table, which is the leakage trap this project keeps hitting. At 2.5 deg
  the atmosphere cannot encode station identity.

NO VALUE IS FABRICATED. Missing days are carried as NaN and counted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import urllib.request

import numpy as np

ATMOS_VERSION = "ncep-r1-daily-karnataka-1.0.0"
BASE = "https://psl.noaa.gov/thredds/dodsC/Datasets/ncep.reanalysis/Dailies"
OUT_DIR = os.path.join("data", "atmos")
CACHE = os.path.join(OUT_DIR, "cache")

# 2.5 deg grid: lat DESCENDS from 90, lon ASCENDS from 0. Verified, not assumed.
LAT_I = (28, 33)        # 20.0, 17.5, 15.0, 12.5, 10.0 N
LON_J = (29, 33)        # 72.5, 75.0, 77.5, 80.0 E
LEV = {1000: 0, 925: 1, 850: 2, 700: 3, 600: 4, 500: 5}

# A compact, physically motivated set -- not every available field.
#   name            file stem                 dir             level
FIELDS = [
    ("u850",   "uwnd",           "pressure",      850),
    ("v850",   "vwnd",           "pressure",      850),
    ("w500",   "omega",          "pressure",      500),   # vertical motion
    ("q850",   "shum",           "pressure",      850),   # low-level moisture
    ("t850",   "air",            "pressure",      850),
    ("z500",   "hgt",            "pressure",      500),   # synoptic pattern
    ("pwat",   "pr_wtr.eatm",    "surface",       None),  # column water vapour
    ("slp",    "slp",            "surface",       None),
]
# Model precipitation lives on the T62 Gaussian grid, so it needs its own indices.
PRATE = ("prate", "prate.sfc.gauss", "surface_gauss")


def fetch(url: str, path: str, timeout: int = 600) -> bytes:
    if os.path.exists(path) and os.path.getsize(path) > 200:
        return open(path, "rb").read()
    with urllib.request.urlopen(url, timeout=timeout) as r:
        data = r.read()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return data


def parse_dods(raw: bytes, shape, dtype=">f4") -> np.ndarray:
    """Parse an OPeNDAP .dods Array payload (same routine as prepare_dem.py)."""
    i = raw.find(b"\nData:\n")
    if i < 0:
        raise ValueError("no Data: section")
    i += 7
    n = int(np.prod(shape))
    counts = np.frombuffer(raw[i:i + 8], dtype=">i4")
    if counts[0] != n or counts[1] != n:
        raise ValueError(f"length markers {counts} disagree with expected {n}")
    isz = np.dtype(dtype).itemsize
    arr = np.frombuffer(raw[i + 8:i + 8 + n * isz], dtype=dtype)
    if arr.size != n:
        raise ValueError(f"got {arr.size}, expected {n}")
    return arr.reshape(shape).astype(np.float64)


def axis(stem, sub, year, name, i0, i1, dt=">f4"):
    u = f"{BASE}/{sub}/{stem}.{year}.nc.dods?{name}[{i0}:1:{i1 - 1}]"
    p = os.path.join(CACHE, f"{stem}.{year}.{name}.{i0}_{i1}.dods")
    return parse_dods(fetch(u, p), (i1 - i0,), dt)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--y0", type=int, default=2013)
    ap.add_argument("--y1", type=int, default=2025)
    a = ap.parse_args()
    os.makedirs(CACHE, exist_ok=True)

    print("=" * 74)
    print(f"NCEP/NCAR R1 DAILY ATMOSPHERIC STATE   {ATMOS_VERSION}")
    print(f"years {a.y0}-{a.y1}   window lat idx {LAT_I}  lon idx {LON_J}")
    print("=" * 74)

    # ---- axis verification, once, against the first available year ----------
    y = a.y0
    lat = axis("uwnd", "pressure", y, "lat", *LAT_I)
    lon = axis("uwnd", "pressure", y, "lon", *LON_J)
    lev = axis("uwnd", "pressure", y, "level", 0, 17)
    print(f"\nlat {lat}   lon {lon}")
    if not (lat[0] > lat[-1]):
        raise SystemExit("FAIL: latitude expected to DESCEND on this grid")
    if not (lat.min() <= 12.0 and lat.max() >= 18.0):
        raise SystemExit(f"FAIL: window {lat} does not cover Karnataka")
    if not (lon.min() <= 75.0 and lon.max() >= 78.0):
        raise SystemExit(f"FAIL: window {lon} does not cover Karnataka")
    if abs(lev[LEV[850]] - 850.0) > 1e-6:
        raise SystemExit(f"FAIL: level index {LEV[850]} is {lev[LEV[850]]}, not 850")
    print(f"levels ok: index {LEV[850]} -> {lev[LEV[850]]:.0f} hPa, "
          f"index {LEV[500]} -> {lev[LEV[500]]:.0f} hPa")

    nlat, nlon = LAT_I[1] - LAT_I[0], LON_J[1] - LON_J[0]
    out = {"lat": lat, "lon": lon}
    times, years, doys = [], [], []
    data = {n: [] for n, _, _, _ in FIELDS}
    data["prate"] = []

    # Gaussian grid indices for prate, resolved by fetching its own axes.
    glat = axis(PRATE[1], PRATE[2], y, "lat", 0, 94)
    glon = axis(PRATE[1], PRATE[2], y, "lon", 0, 192)
    gi = np.where((glat >= 9.0) & (glat <= 21.0))[0]
    gj = np.where((glon >= 71.0) & (glon <= 81.0))[0]
    print(f"prate Gaussian window: lat {glat[gi][0]:.2f}..{glat[gi][-1]:.2f} "
          f"({len(gi)}), lon {glon[gj][0]:.2f}..{glon[gj][-1]:.2f} ({len(gj)})")

    for year in range(a.y0, a.y1 + 1):
        nd = 366 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 365
        try:
            t = axis("uwnd", "pressure", year, "time", 0, nd, ">f8")
        except Exception as e:
            print(f"  {year}: time axis unavailable ({type(e).__name__}) -- skipped")
            continue
        n = len(t)
        ok = True
        buf = {}
        for name, stem, sub, level in FIELDS:
            if level is None:
                sel = f"{stem.split('.')[0]}[0:1:{n-1}][{LAT_I[0]}:1:{LAT_I[1]-1}][{LON_J[0]}:1:{LON_J[1]-1}]"
                shape = (n, nlat, nlon)
            else:
                k = LEV[level]
                sel = (f"{stem}[0:1:{n-1}][{k}:1:{k}]"
                       f"[{LAT_I[0]}:1:{LAT_I[1]-1}][{LON_J[0]}:1:{LON_J[1]-1}]")
                shape = (n, 1, nlat, nlon)
            u = f"{BASE}/{sub}/{stem}.{year}.nc.dods?{sel}"
            p = os.path.join(CACHE, f"{name}.{year}.dods")
            try:
                v = parse_dods(fetch(u, p), shape).reshape(n, nlat, nlon)
            except Exception as e:
                print(f"  {year}: {name} FAILED ({type(e).__name__}: {str(e)[:50]})")
                ok = False
                break
            buf[name] = v
        if not ok:
            continue
        try:
            sel = (f"prate[0:1:{n-1}][{gi[0]}:1:{gi[-1]}][{gj[0]}:1:{gj[-1]}]")
            u = f"{BASE}/{PRATE[2]}/{PRATE[1]}.{year}.nc.dods?{sel}"
            p = os.path.join(CACHE, f"prate.{year}.dods")
            pr = parse_dods(fetch(u, p), (n, len(gi), len(gj)))
        except Exception as e:
            print(f"  {year}: prate FAILED ({type(e).__name__}) -- skipped")
            continue
        for k, v in buf.items():
            data[k].append(v)
        data["prate"].append(pr)
        times.append(t)
        years.append(np.full(n, year))
        doys.append(np.arange(1, n + 1))
        print(f"  {year}: {n} days ok", flush=True)

    if not times:
        raise SystemExit("FAIL: no year could be acquired")

    out["time"] = np.concatenate(times)
    out["year"] = np.concatenate(years)
    out["doy"] = np.concatenate(doys)
    for k, v in data.items():
        out[k] = np.concatenate(v, axis=0)
    out["prate_lat"] = glat[gi]
    out["prate_lon"] = glon[gj]

    # NCEP marks missing with very large magnitudes; convert to NaN, never zero.
    nmiss = 0
    for k in list(data.keys()):
        v = out[k]
        bad = ~np.isfinite(v) | (np.abs(v) > 1e10)
        nmiss += int(bad.sum())
        out[k] = np.where(bad, np.nan, v)
    print(f"\ntotal days: {len(out['time']):,}   missing values set to NaN: {nmiss:,}")

    # physical sanity, hard-failed
    jjas = (out["doy"] >= 152) & (out["doy"] <= 273)
    uj = np.nanmean(out["u850"][jjas])
    print(f"JJAS mean 850 hPa u : {uj:+.2f} m/s   "
          f"(monsoon westerly expected)")
    if uj <= 0:
        raise SystemExit("FAIL: JJAS 850 hPa flow is not westerly on average")
    print(f"JJAS mean q850      : {np.nanmean(out['q850'][jjas]) * 1000:.2f} g/kg")
    print(f"JJAS mean omega500  : {np.nanmean(out['w500'][jjas]):+.4f} Pa/s "
          f"(negative = ascent)")
    print(f"JJAS mean pwat      : {np.nanmean(out['pwat'][jjas]):.1f} kg/m2")
    print(f"JJAS mean prate     : {np.nanmean(out['prate'][jjas]) * 86400:.2f} mm/day")

    os.makedirs(OUT_DIR, exist_ok=True)
    p = os.path.join(OUT_DIR, "ncep_daily_karnataka.npz")
    np.savez_compressed(p, **out)
    h = {f: hashlib.sha256(open(os.path.join(CACHE, f), "rb").read()).hexdigest()[:32]
         for f in sorted(os.listdir(CACHE))[:400]}
    json.dump(dict(version=ATMOS_VERSION, base=BASE,
                   provider="NOAA PSL / NCEP-NCAR Reanalysis 1, Dailies",
                   licence="U.S. Government work, public domain",
                   years=[a.y0, a.y1], lat=list(lat), lon=list(lon),
                   fields=[f[0] for f in FIELDS] + ["prate"],
                   resolution_deg=2.5, cache_sha256=h),
              open(os.path.join(OUT_DIR, "atmos_provenance.json"), "w"), indent=2)
    print(f"\nwrote {p}")
    print(f"wrote {os.path.join(OUT_DIR, 'atmos_provenance.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

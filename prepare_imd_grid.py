"""
Reproducible acquisition + preparation of the official IMD 0.25 degree daily
gridded rainfall dataset.

    py prepare_imd_grid.py --start 1901 --end 2024

Downloads one NetCDF file per year from the official IMD Pune portal, records a
SHA-256 for each, verifies the file's structure against the published
specification, and stream-reduces it to per-cell-per-year aggregates. Daily data
for only ONE year is ever held in memory (25.5 MB), so the full 124-year record
is processed without ever building a 3 GB array.

Nothing here touches the frozen 36-subdivision pipeline. Outputs are written to
a separate directory with their own version string.

Source (official, no credentials):
    https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html
    POST RF25=<year> -> RF25.php

Citation required by IMD: Pai et al. (2014).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request

import numpy as np
from scipy.io import netcdf_file

PIPELINE_VERSION = "imd-grid-prep-1.0.0"

PORTAL = "https://www.imdpune.gov.in/cmpg/Griddata/RF25.php"
DOC_URL = "https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html"

# Published specification. Every downloaded file is checked against these; a
# mismatch is a hard error, never a silent coercion.
SPEC = dict(
    n_lon=135, n_lat=129, step=0.25,
    lon0=66.5, lon1=100.0, lat0=6.5, lat1=38.5,
    missing=-999.0, units="mm",
    time_origin=dt.date(1900, 12, 31),
)

MONSOON_MONTHS = (6, 7, 8, 9)   # JJAS, matching the frozen model's feature


# --------------------------------------------------------------------------- io
def download_year(year: int, raw_dir: str, retries: int = 3) -> str:
    """Fetch one year's NetCDF. Returns the local path. Skips if already present."""
    path = os.path.join(raw_dir, f"IMD_RF25_{year}.nc")
    if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
        return path
    body = urllib.parse.urlencode({"RF25": str(year)}).encode()
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(PORTAL, data=body, method="POST")
            with urllib.request.urlopen(req, timeout=300) as r:
                data = r.read()
            if len(data) < 1_000_000 or not data.startswith(b"CDF"):
                raise ValueError(f"year {year}: not a NetCDF payload "
                                 f"({len(data)} bytes, starts {data[:16]!r})")
            tmp = path + ".part"
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, path)
            return path
        except Exception as exc:                       # noqa: BLE001
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"download failed for {year}: {last}")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------- validation
def verify_structure(f, year: int) -> np.ndarray:
    """Check one file against SPEC. Returns the TIME array. Raises on mismatch."""
    d = f.dimensions
    if d["LONGITUDE"] != SPEC["n_lon"] or d["LATITUDE"] != SPEC["n_lat"]:
        raise ValueError(f"{year}: grid is {d['LATITUDE']}x{d['LONGITUDE']}, "
                         f"expected {SPEC['n_lat']}x{SPEC['n_lon']}")

    lon = np.asarray(f.variables["LONGITUDE"].data, dtype=np.float64)
    lat = np.asarray(f.variables["LATITUDE"].data, dtype=np.float64)
    for name, arr, lo, hi in (("lon", lon, SPEC["lon0"], SPEC["lon1"]),
                              ("lat", lat, SPEC["lat0"], SPEC["lat1"])):
        if abs(arr[0] - lo) > 1e-6 or abs(arr[-1] - hi) > 1e-6:
            raise ValueError(f"{year}: {name} spans {arr[0]}..{arr[-1]}, expected {lo}..{hi}")
        steps = np.diff(arr)
        if not np.allclose(steps, SPEC["step"], atol=1e-6):
            raise ValueError(f"{year}: {name} not evenly spaced at {SPEC['step']}")
        if not np.all(steps > 0):
            raise ValueError(f"{year}: {name} not ascending")

    rf = f.variables["RAINFALL"]
    units = rf._attributes.get("units", b"").decode()
    if units != SPEC["units"]:
        raise ValueError(f"{year}: units are {units!r}, expected {SPEC['units']!r}")
    miss = float(rf._attributes.get("missing_value", np.nan))
    if abs(miss - SPEC["missing"]) > 1e-6:
        raise ValueError(f"{year}: missing_value is {miss}, expected {SPEC['missing']}")

    tvar = f.variables["TIME"]
    torigin = tvar._attributes.get("time_origin", b"").decode()
    if torigin and "1900" not in torigin:
        raise ValueError(f"{year}: unexpected time_origin {torigin!r}")
    return np.asarray(tvar.data, dtype=np.float64)


def months_of(time_days: np.ndarray, year: int) -> np.ndarray:
    """Calendar month for each time step, from the CF time axis (not assumed)."""
    origin = SPEC["time_origin"]
    dates = [origin + dt.timedelta(days=float(t)) for t in time_days]
    yrs = {d.year for d in dates}
    if yrs != {year}:
        raise ValueError(f"{year}: time axis covers years {sorted(yrs)}")
    if len(dates) != len(set(dates)):
        raise ValueError(f"{year}: duplicate dates on the time axis")
    expected = 366 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 365
    if len(dates) != expected:
        raise ValueError(f"{year}: {len(dates)} time steps, expected {expected}")
    gaps = np.diff([d.toordinal() for d in dates])
    if not np.all(gaps == 1):
        raise ValueError(f"{year}: time axis is not day-continuous")
    return np.array([d.month for d in dates], dtype=np.int16)


# -------------------------------------------------------------------- reduction
def reduce_year(path: str, year: int) -> dict:
    """Daily grid -> per-cell annual/JJAS aggregates. One year in memory at a time."""
    with netcdf_file(path, "r", mmap=False) as f:
        tdays = verify_structure(f, year)
        month = months_of(tdays, year)
        rain = np.asarray(f.variables["RAINFALL"].data, dtype=np.float32)
        lat = np.asarray(f.variables["LATITUDE"].data, dtype=np.float64)
        lon = np.asarray(f.variables["LONGITUDE"].data, dtype=np.float64)

    valid = rain > -998.0                       # -999.0 is the documented no-data code
    jj = np.isin(month, MONSOON_MONTHS)

    # Missing days are EXCLUDED from the sum, never replaced by zero. The count of
    # missing days is carried alongside so a threshold can be applied downstream.
    filled = np.where(valid, rain, 0.0).astype(np.float64)

    out = dict(
        year=year, lat=lat, lon=lon,
        annual_sum=filled.sum(axis=0).astype(np.float32),
        jjas_sum=filled[jj].sum(axis=0).astype(np.float32),
        annual_valid=valid.sum(axis=0).astype(np.int16),
        jjas_valid=valid[jj].sum(axis=0).astype(np.int16),
        n_days=np.int16(rain.shape[0]),
        n_jjas_days=np.int16(int(jj.sum())),
        # data-quality probes, reported not silently repaired
        n_negative=int(((rain < 0) & (rain > -998.0)).sum()),
        max_daily=float(rain[valid].max()) if valid.any() else float("nan"),
    )
    return out


# ------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=1901)
    ap.add_argument("--end", type=int, default=2024)
    ap.add_argument("--raw-dir", default=os.environ.get("IMD_RAW_DIR", "raw_imd_grid"))
    ap.add_argument("--out-dir", default=os.path.join("data", "imd_grid"))
    ap.add_argument("--keep-raw", action="store_true", default=True)
    ap.add_argument("--discard-raw", dest="keep_raw", action="store_false",
                    help="delete each yearly file after reduction (checksum still recorded)")
    args = ap.parse_args()

    os.makedirs(args.raw_dir, exist_ok=True)
    os.makedirs(args.out_dir, exist_ok=True)

    years = list(range(args.start, args.end + 1))
    print(f"IMD 0.25deg acquisition | {len(years)} years {years[0]}-{years[-1]}")
    print(f"  source  : {PORTAL}  (POST RF25=<year>)")
    print(f"  raw dir : {os.path.abspath(args.raw_dir)}")
    print(f"  out dir : {os.path.abspath(args.out_dir)}")
    print()

    manifest, ann, jja, avd, jvd = [], [], [], [], []
    lat = lon = None
    t0 = time.time()

    for i, y in enumerate(years):
        path = download_year(y, args.raw_dir)
        digest = sha256(path)
        size = os.path.getsize(path)
        r = reduce_year(path, y)

        if lat is None:
            lat, lon = r["lat"], r["lon"]
        elif not (np.allclose(lat, r["lat"]) and np.allclose(lon, r["lon"])):
            raise ValueError(f"{y}: grid coordinates differ from {years[0]}")

        manifest.append(dict(year=y, file=os.path.basename(path), bytes=size,
                             sha256=digest, n_days=int(r["n_days"]),
                             n_negative=r["n_negative"], max_daily=r["max_daily"]))
        ann.append(r["annual_sum"]); jja.append(r["jjas_sum"])
        avd.append(r["annual_valid"]); jvd.append(r["jjas_valid"])

        if not args.keep_raw:
            os.remove(path)

        done = i + 1
        if done % 10 == 0 or done == len(years):
            el = time.time() - t0
            print(f"  {done:3d}/{len(years)}  {y}  {el:6.1f}s elapsed  "
                  f"({el/done:.2f}s/yr)")

    years_arr = np.array(years, dtype=np.int32)
    out = os.path.join(args.out_dir, "imd_grid_annual.npz")
    np.savez_compressed(
        out,
        lat=lat, lon=lon, years=years_arr,
        annual_sum=np.stack(ann), jjas_sum=np.stack(jja),
        annual_valid=np.stack(avd), jjas_valid=np.stack(jvd),
        days_in_year=np.array([m["n_days"] for m in manifest], dtype=np.int16),
        pipeline_version=np.array([PIPELINE_VERSION]),
        source_url=np.array([DOC_URL]),
        missing_code=np.array([SPEC["missing"]]),
    )

    with open(os.path.join(args.out_dir, "checksums.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(pipeline_version=PIPELINE_VERSION, source=PORTAL,
                       documentation=DOC_URL,
                       downloaded_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
                       python=sys.version.split()[0],
                       numpy=np.__version__, files=manifest), fh, indent=1)

    print()
    print(f"wrote {out}  ({os.path.getsize(out)/1e6:.1f} MB)")
    print(f"wrote {os.path.join(args.out_dir, 'checksums.json')}  "
          f"({len(manifest)} files)")
    tot_neg = sum(m["n_negative"] for m in manifest)
    print(f"negative non-missing daily values across all years: {tot_neg}")
    print(f"max daily rainfall observed: {max(m['max_daily'] for m in manifest):.1f} mm")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

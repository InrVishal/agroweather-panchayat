"""
Acquire real elevation for the IMD 0.25 degree grid.

    py prepare_dem.py

Source: NOAA NCEI ETOPO 2022, 60 arc-second surface elevation (bedrock+ice
surface, EGM2008 vertical datum, metres), subset over the India window via the
NOAA THREDDS OPeNDAP service so only ~16 MB is transferred rather than the full
global grid.

    https://www.ngdc.noaa.gov/thredds/dodsC/global/ETOPO2022/60s/
        60s_surface_elev_netcdf/ETOPO_2022_v1_60s_N90W180_surface.nc

At 60 arc-seconds each 0.25 degree IMD cell contains 15 x 15 = 225 elevation
samples, so within-cell terrain statistics are genuinely resolved rather than
being one arbitrary point value.

Per IMD cell this writes:
    elev_mean, elev_std, elev_min, elev_max, elev_relief (max-min), land_frac

NO elevation is fabricated. Cells with no land samples are marked, not filled.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.request

import numpy as np

DEM_VERSION = "etopo2022-60s-india-1.0.0"
BASE = ("https://www.ngdc.noaa.gov/thredds/dodsC/global/ETOPO2022/60s/"
        "60s_surface_elev_netcdf/ETOPO_2022_v1_60s_N90W180_surface.nc")

# Global ETOPO 60s indexing, 1/60 degree, area-registered (node_offset = 1).
#
# NOTE: the file is named "N90W180" but its latitude coordinate variable ASCENDS
# from -90, not descending from +90. Assuming the name was right silently pulled
# the southern Indian Ocean instead of India (max "elevation" 699 m, 26 land
# cells). The coordinate variables are therefore downloaded and CHECKED below
# rather than reconstructed from an assumed geotransform.
RES = 1.0 / 60.0
LAT0, LON0 = -90.0, -180.0
I0, I1 = 5760, 7740        # lat   6.0 N ..  39.0 N  (ascending)
J0, J1 = 14760, 16830      # lon  66.0 E .. 100.5 E  (ascending)

OUT_DIR = os.path.join("data", "imd_grid")
CACHE = os.environ.get("DEM_CACHE", "dem_cache")


def fetch(url: str, path: str) -> bytes:
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return open(path, "rb").read()
    with urllib.request.urlopen(url, timeout=600) as r:
        data = r.read()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return data


def parse_dods(raw: bytes, shape: tuple, dtype: str = ">f4") -> np.ndarray:
    """Parse an OPeNDAP .dods Array payload: DDS text, 'Data:', 2 int32 markers, XDR."""
    marker = b"\nData:\n"
    i = raw.find(marker)
    if i < 0:
        raise ValueError("no Data: section in .dods response")
    i += len(marker)
    n = int(np.prod(shape))
    counts = np.frombuffer(raw[i:i + 8], dtype=">i4")
    if counts[0] != n or counts[1] != n:
        raise ValueError(f"length markers {counts} disagree with expected {n}")
    isz = np.dtype(dtype).itemsize
    arr = np.frombuffer(raw[i + 8:i + 8 + n * isz], dtype=dtype)
    if arr.size != n:
        raise ValueError(f"got {arr.size} values, expected {n}")
    return arr.reshape(shape).astype(np.float32)


def main() -> int:
    grid = os.path.join(OUT_DIR, "imd_grid_annual.npz")
    if not os.path.exists(grid):
        raise SystemExit(f"{grid} not found -- run prepare_imd_grid.py first")
    G = np.load(grid)
    imd_lat, imd_lon = G["lat"], G["lon"]          # ascending, 0.25 deg
    nlat, nlon = len(imd_lat), len(imd_lon)

    nz_lat, nz_lon = I1 - I0 + 1, J1 - J0 + 1
    print(f"ETOPO 2022 60s -- India window {nz_lat} x {nz_lon}")

    zraw = fetch(f"{BASE}.dods?z.z%5B{I0}:{I1}%5D%5B{J0}:{J1}%5D",
                 os.path.join(CACHE, f"etopo_z_{I0}_{I1}_{J0}_{J1}.dods"))
    z = parse_dods(zraw, (nz_lat, nz_lon))
    sha = hashlib.sha256(zraw).hexdigest()
    print(f"  downloaded {len(zraw)/1e6:.1f} MB   sha256 {sha[:16]}...")

    # Download the coordinate variables for the SAME index window and verify them
    # against what we expect. This is the check that catches an axis-orientation
    # mistake instead of silently modelling the wrong part of the planet.
    latraw = fetch(f"{BASE}.dods?lat%5B{I0}:{I1}%5D",
                   os.path.join(CACHE, f"etopo_lat_{I0}_{I1}.dods"))
    lonraw = fetch(f"{BASE}.dods?lon%5B{J0}:{J1}%5D",
                   os.path.join(CACHE, f"etopo_lon_{J0}_{J1}.dods"))
    dem_lat = parse_dods(latraw, (nz_lat,), dtype=">f8")
    dem_lon = parse_dods(lonraw, (nz_lon,), dtype=">f8")

    exp_lat = LAT0 + (np.arange(I0, I1 + 1) + 0.5) * RES
    exp_lon = LON0 + (np.arange(J0, J1 + 1) + 0.5) * RES
    if not np.allclose(dem_lat, exp_lat, atol=1e-6):
        raise SystemExit(f"latitude window mismatch: server returned "
                         f"{dem_lat[0]:.4f}..{dem_lat[-1]:.4f}, expected "
                         f"{exp_lat[0]:.4f}..{exp_lat[-1]:.4f}")
    if not np.allclose(dem_lon, exp_lon, atol=1e-6):
        raise SystemExit(f"longitude window mismatch: server returned "
                         f"{dem_lon[0]:.4f}..{dem_lon[-1]:.4f}, expected "
                         f"{exp_lon[0]:.4f}..{exp_lon[-1]:.4f}")
    if not (dem_lat.min() < 10.0 < dem_lat.max() and dem_lat.max() > 30.0):
        raise SystemExit(f"latitude window {dem_lat.min():.2f}..{dem_lat.max():.2f} "
                         f"does not cover India")
    print(f"  lat {dem_lat[0]:.4f} .. {dem_lat[-1]:.4f} (verified against server)")
    print(f"  lon {dem_lon[0]:.4f} .. {dem_lon[-1]:.4f} (verified against server)")
    print(f"  elevation range {np.nanmin(z):.0f} .. {np.nanmax(z):.0f} m "
          f"(negative = below sea level / ocean)")

    # Bin every DEM sample into its IMD 0.25 deg cell.
    step = float(imd_lat[1] - imd_lat[0])
    li = np.rint((dem_lat - imd_lat[0]) / step).astype(int)
    lj = np.rint((dem_lon - imd_lon[0]) / step).astype(int)
    LI, LJ = np.meshgrid(li, lj, indexing="ij")
    inside = (LI >= 0) & (LI < nlat) & (LJ >= 0) & (LJ < nlon)

    flat_idx = (LI * nlon + LJ)[inside]
    vals = z[inside]
    land = vals > 0.0            # above sea level; ocean/below-sea excluded

    ncell = nlat * nlon
    cnt_all = np.bincount(flat_idx, minlength=ncell)
    cnt_land = np.bincount(flat_idx[land], minlength=ncell)
    s1 = np.bincount(flat_idx[land], weights=vals[land].astype(np.float64), minlength=ncell)
    s2 = np.bincount(flat_idx[land], weights=(vals[land].astype(np.float64) ** 2),
                     minlength=ncell)

    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s1 / cnt_land
        var = s2 / cnt_land - mean ** 2
    var = np.maximum(var, 0.0)
    std = np.sqrt(var)

    vmin = np.full(ncell, np.nan)
    vmax = np.full(ncell, np.nan)
    order = np.argsort(flat_idx[land], kind="stable")
    fi, fv = flat_idx[land][order], vals[land][order]
    bounds = np.searchsorted(fi, np.arange(ncell + 1))
    for c in range(ncell):
        a, b = bounds[c], bounds[c + 1]
        if b > a:
            vmin[c], vmax[c] = fv[a:b].min(), fv[a:b].max()

    have = cnt_land > 0
    mean = np.where(have, mean, np.nan).reshape(nlat, nlon)
    std = np.where(have, std, np.nan).reshape(nlat, nlon)
    relief = (vmax - vmin).reshape(nlat, nlon)
    land_frac = np.where(cnt_all > 0, cnt_land / np.maximum(cnt_all, 1), np.nan)

    print(f"\nIMD cells with land elevation: {int(have.sum()):,} of {ncell:,}")
    print(f"  samples per cell (median)   : {np.median(cnt_all[cnt_all>0]):.0f}")
    print(f"  mean elevation  : {np.nanmin(mean):.0f} .. {np.nanmax(mean):.0f} m")
    print(f"  within-cell std : {np.nanmin(std):.0f} .. {np.nanmax(std):.0f} m "
          f"(median {np.nanmedian(std):.0f})")
    print(f"  within-cell relief: median {np.nanmedian(relief):.0f} m, "
          f"max {np.nanmax(relief):.0f} m")

    out = os.path.join(OUT_DIR, "imd_grid_dem.npz")
    np.savez_compressed(out, lat=imd_lat, lon=imd_lon,
                        elev_mean=mean.astype(np.float32),
                        elev_std=std.astype(np.float32),
                        elev_min=vmin.reshape(nlat, nlon).astype(np.float32),
                        elev_max=vmax.reshape(nlat, nlon).astype(np.float32),
                        elev_relief=relief.astype(np.float32),
                        land_frac=land_frac.reshape(nlat, nlon).astype(np.float32),
                        dem_version=np.array([DEM_VERSION]))
    meta = dict(dem_version=DEM_VERSION, provider="NOAA NCEI",
                dataset="ETOPO 2022 v1, 60 arc-second surface elevation",
                access="THREDDS OPeNDAP subset", url=BASE,
                vertical_datum="EGM2008 (EPSG:3855)", units="metres",
                window=dict(lat_index=[I0, I1], lon_index=[J0, J1],
                            lat=[float(dem_lat[-1]), float(dem_lat[0])],
                            lon=[float(dem_lon[0]), float(dem_lon[-1])]),
                bytes=len(zraw), sha256=sha,
                license="U.S. Government work, NOAA NCEI -- public domain")
    with open(os.path.join(OUT_DIR, "dem_provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=1)
    print(f"\nwrote {out}")
    print(f"wrote {os.path.join(OUT_DIR, 'dem_provenance.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

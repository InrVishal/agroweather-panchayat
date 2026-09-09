"""
Acquire the JJAS monsoon flow climatology and put it on the IMD 0.25 degree grid.

    py prepare_flow.py

Source: NCEP/NCAR Reanalysis 1, monthly long-term mean 1981-2010, 850 hPa
horizontal wind (uwnd, vwnd), via NOAA PSL THREDDS OPeNDAP.

    https://psl.noaa.gov/thredds/dodsC/Datasets/ncep.reanalysis.derived/
        pressure/{uwnd,vwnd}.mon.1981-2010.ltm.nc

Why 850 hPa: it is the standard level for the low-level monsoon jet, below the
Western Ghats crest-line influence aloft but above the surface friction layer, and
it is the level at which the Somali Jet and the Bay of Bengal branch are
conventionally diagnosed.

Why a climatology and not per-year winds: the experiment tests whether TERRAIN
GEOMETRY relative to the prevailing flow explains persistent fine-scale rainfall
structure. A fixed climatological flow keeps the covariate purely geographic and
avoids introducing year-to-year meteorology that the residual could fit.

CRITICAL: this wind field is completely independent of IMD rainfall. It is a
reanalysis of atmospheric circulation, not anything derived from the target. Using
it therefore does not leak the target.

Writes data/imd_grid/imd_grid_flow.npz:
    flow_u, flow_v   JJAS mean 850 hPa wind (m/s) bilinearly interpolated to 0.25 deg
    flow_speed       |wind|
    flow_dir_deg     meteorological "toward" direction, degrees clockwise from north
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.request

import numpy as np

FLOW_VERSION = "ncep-r1-ltm-1981-2010-jjas-850hpa-1.0.0"
BASE = ("https://psl.noaa.gov/thredds/dodsC/Datasets/ncep.reanalysis.derived/"
        "pressure/{v}.mon.1981-2010.ltm.nc")

LEVEL_IDX = 2            # 850 hPa -- verified against the level axis, not assumed
LEVEL_HPA = 850
JJAS_IDX = (5, 8)        # June..September inclusive, 0-based month index
LAT_IDX = (20, 34)       # 40.0 N .. 5.0 N  (axis descends)
LON_IDX = (26, 41)       # 65.0 E .. 102.5 E

OUT_DIR = os.path.join("data", "imd_grid")
CACHE = os.environ.get("FLOW_CACHE", "flow_cache")


def fetch(url: str, path: str) -> bytes:
    if os.path.exists(path) and os.path.getsize(path) > 200:
        return open(path, "rb").read()
    with urllib.request.urlopen(url, timeout=300) as r:
        data = r.read()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return data


def parse_dods(raw: bytes, shape, dtype=">f4") -> np.ndarray:
    marker = b"\nData:\n"
    i = raw.find(marker)
    if i < 0:
        raise ValueError("no Data: section in .dods response")
    i += len(marker)
    n = int(np.prod(shape))
    isz = np.dtype(dtype).itemsize
    arr = np.frombuffer(raw[i + 8:i + 8 + n * isz], dtype=dtype)
    if arr.size != n:
        raise ValueError(f"got {arr.size} values, expected {n}")
    return arr.reshape(shape).astype(np.float64)


def bilinear(src, slat, slon, dlat, dlon):
    """Bilinear interpolation from a regular (descending-lat) grid onto target axes."""
    out = np.empty((len(dlat), len(dlon)))
    for a, la in enumerate(dlat):
        i = np.clip(np.searchsorted(-slat, -la) - 1, 0, len(slat) - 2)
        wy = (slat[i] - la) / (slat[i] - slat[i + 1])
        for b, lo in enumerate(dlon):
            j = np.clip(np.searchsorted(slon, lo) - 1, 0, len(slon) - 2)
            wx = (lo - slon[j]) / (slon[j + 1] - slon[j])
            out[a, b] = ((1 - wy) * ((1 - wx) * src[i, j] + wx * src[i, j + 1])
                         + wy * ((1 - wx) * src[i + 1, j] + wx * src[i + 1, j + 1]))
    return out


def main() -> int:
    grid = os.path.join(OUT_DIR, "imd_grid_annual.npz")
    if not os.path.exists(grid):
        raise SystemExit(f"{grid} not found -- run prepare_imd_grid.py first")
    G = np.load(grid)
    imd_lat, imd_lon = G["lat"], G["lon"]

    nlat = LAT_IDX[1] - LAT_IDX[0] + 1
    nlon = LON_IDX[1] - LON_IDX[0] + 1
    nmon = JJAS_IDX[1] - JJAS_IDX[0] + 1

    # Verify the axes rather than trusting index arithmetic. The ETOPO latitude
    # incident (prepare_dem.py) is why this check exists.
    ax = {}
    for name, n, want in (("level", 17, None), ("lat", 73, None), ("lon", 144, None)):
        raw = fetch(BASE.format(v="uwnd") + f".dods?{name}",
                    os.path.join(CACHE, f"{name}.dods"))
        ax[name] = parse_dods(raw, (n,), ">f8" if name == "time" else ">f4")
    if int(ax["level"][LEVEL_IDX]) != LEVEL_HPA:
        raise SystemExit(f"level index {LEVEL_IDX} is {ax['level'][LEVEL_IDX]} hPa, "
                         f"expected {LEVEL_HPA}")
    slat = ax["lat"][LAT_IDX[0]:LAT_IDX[1] + 1]
    slon = ax["lon"][LON_IDX[0]:LON_IDX[1] + 1]
    if not (slat[0] > slat[-1]):
        raise SystemExit("latitude axis is not descending as assumed")
    if not (slat.max() >= 38.5 and slat.min() <= 6.5):
        raise SystemExit(f"wind window {slat.min()}..{slat.max()} does not cover India")
    if not (slon.min() <= 66.5 and slon.max() >= 100.0):
        raise SystemExit(f"wind window {slon.min()}..{slon.max()} does not cover India")

    print(f"NCEP/NCAR R1 long-term mean 1981-2010, {LEVEL_HPA} hPa, JJAS")
    print(f"  level  : {ax['level'][LEVEL_IDX]:.0f} hPa (verified)")
    print(f"  lat    : {slat[0]:.1f} .. {slat[-1]:.1f} N  ({nlat} pts, 2.5 deg)")
    print(f"  lon    : {slon[0]:.1f} .. {slon[-1]:.1f} E  ({nlon} pts, 2.5 deg)")

    comp, digests = {}, {}
    for v in ("uwnd", "vwnd"):
        q = (f".dods?{v}.{v}"
             f"%5B{JJAS_IDX[0]}:{JJAS_IDX[1]}%5D"
             f"%5B{LEVEL_IDX}:{LEVEL_IDX}%5D"
             f"%5B{LAT_IDX[0]}:{LAT_IDX[1]}%5D"
             f"%5B{LON_IDX[0]}:{LON_IDX[1]}%5D")
        raw = fetch(BASE.format(v=v) + q, os.path.join(CACHE, f"{v}.dods"))
        digests[v] = hashlib.sha256(raw).hexdigest()
        arr = parse_dods(raw, (nmon, 1, nlat, nlon))
        comp[v] = arr.mean(axis=(0, 1))          # JJAS mean
        print(f"  {v}: {len(raw)} bytes  sha256 {digests[v][:16]}...  "
              f"range {comp[v].min():+.1f} .. {comp[v].max():+.1f} m/s")

    u = bilinear(comp["uwnd"], slat, slon, imd_lat, imd_lon)
    v = bilinear(comp["vwnd"], slat, slon, imd_lat, imd_lon)
    speed = np.hypot(u, v)
    # meteorological "toward" bearing: 0 = toward north, 90 = toward east
    dirn = np.degrees(np.arctan2(u, v)) % 360.0

    print(f"\ninterpolated to IMD grid {u.shape}")
    print(f"  speed  : {speed.min():.1f} .. {speed.max():.1f} m/s "
          f"(median {np.median(speed):.1f})")
    print(f"  toward : {dirn.min():.0f} .. {dirn.max():.0f} deg")
    # physical sanity: the JJAS low-level flow over India must be broadly westerly
    frac_westerly = float((u > 0).mean())
    print(f"  cells with westerly component (u>0): {100*frac_westerly:.1f}%")
    if frac_westerly < 0.75:
        raise SystemExit("JJAS 850 hPa flow is not predominantly westerly over the "
                         "India window -- acquisition is probably wrong")

    out = os.path.join(OUT_DIR, "imd_grid_flow.npz")
    np.savez_compressed(out, lat=imd_lat, lon=imd_lon,
                        flow_u=u.astype(np.float32), flow_v=v.astype(np.float32),
                        flow_speed=speed.astype(np.float32),
                        flow_dir_deg=dirn.astype(np.float32),
                        flow_version=np.array([FLOW_VERSION]))
    meta = dict(flow_version=FLOW_VERSION, provider="NOAA PSL / NCEP-NCAR Reanalysis 1",
                dataset="uwnd,vwnd monthly long-term mean 1981-2010, pressure levels",
                level_hPa=LEVEL_HPA, months="June-September (JJAS)",
                native_resolution_deg=2.5, access="THREDDS OPeNDAP subset",
                url=BASE.format(v="{uwnd,vwnd}"), units="m/s",
                interpolation="bilinear to 0.25 deg IMD grid",
                sha256=digests,
                license="NOAA PSL, U.S. Government work -- public domain",
                independent_of_target=True)
    with open(os.path.join(OUT_DIR, "flow_provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=1)
    print(f"\nwrote {out}")
    print(f"wrote {os.path.join(OUT_DIR, 'flow_provenance.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

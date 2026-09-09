"""
Build the Karnataka observed-station dataset for the observed-target experiment.

    py prepare_ksndmc.py

WHAT THIS DOES

  1. Joins KSNDMC station annual rainfall (2023) to verified gauge coordinates.
  2. Applies PREDECLARED quality control (see QC_RULES below).
  3. Acquires ETOPO 2022 30 arc-second elevation for a Karnataka window.
  4. Computes the SAME terrain-flow features as TERRAIN_FLOW_TEST.build_fields,
     at ~900 m instead of 28 km, and samples them at each station.
  5. Attaches the IMD 0.25 degree cell and its 2023 annual rainfall as the
     coarse baseline.

WHY THE FINE DEM IS NECESSARY

  The previous experiment computed terrain features ON the 0.25 degree grid.
  Sampling those at station locations would give every station inside a cell
  identical covariates, so the model could not express within-cell variation at
  all -- it would be algebraically identical to the coarse-only baseline. To ask
  whether terrain explains within-cell rainfall, terrain must be resolved below
  the cell. The formulas are unchanged; only the grid they are evaluated on is
  finer.

NO RAINFALL IS FABRICATED, INTERPOLATED OR SUBSTITUTED. Stations that fail the
join or QC are dropped and counted, never imputed.
"""
from __future__ import annotations

import collections
import csv
import hashlib
import json
import os
import re
import unicodedata
import urllib.request

import numpy as np

import TERRAIN_FLOW_TEST as T

PREP_VERSION = "ksndmc-obs-prep-1.0.0"

RAW_DIR = os.path.join("data", "ksndmc", "raw")
OUT_DIR = os.path.join("data", "ksndmc")
GRID_DIR = os.path.join("data", "imd_grid")

CSV_PATH = os.path.join(RAW_DIR, "ka_all_stations_2023.csv")
KML_PATH = os.path.join("data", "obs_audit", "karnataka_trg_locations.kml")

CSV_URL = ("https://data.opencity.in/dataset/03e23dd0-8f29-4249-a28a-67bdf8fd07b3/"
           "resource/dcedf0af-82ae-414b-b2b7-5c6adf560262/download/"
           "0dbfcd4a-75d8-4c78-8594-b2aece2e479c.csv")
KML_URL = ("https://data.opencity.in/dataset/a3226778-7543-4865-8754-846a344aa73d/"
           "resource/fcb2f2ef-1501-407f-b721-fec2b55e5641/download/"
           "70578d25-7ede-426c-8e8e-5c679274a55a.kml")

OBS_YEAR = 2023

# ETOPO 2022, 30 arc-second global surface elevation, via NOAA THREDDS OPeNDAP.
# Same source and access route as prepare_dem.py, at 30s instead of 60s.
DEM_BASE = ("https://www.ngdc.noaa.gov/thredds/dodsC/global/ETOPO2022/30s/"
            "30s_surface_elev_netcdf/ETOPO_2022_v1_30s_N90W180_surface.nc")
DEM_RES = 1.0 / 120.0
# Window: Karnataka plus a wide western margin so that land_fetch measured
# upwind along the (westerly) monsoon flow reaches the Arabian Sea rather than
# an artificial window edge.
WIN_LAT = (10.0, 20.0)
WIN_LON = (68.0, 79.5)

# --------------------------------------------------------------------------
# PREDECLARED QUALITY CONTROL. Fixed before any result was computed. Every rule
# is a physical-plausibility or data-integrity rule; none is tuned to outcome.
# --------------------------------------------------------------------------
QC_RULES = {
    "join_unique": "station name must match exactly one gauge location",
    "coord_valid": "coordinates finite and inside the Karnataka bounding box",
    "rain_finite": "annual total present and numeric",
    "rain_nonneg": "annual total >= 0",
    "rain_floor": ("annual total >= 100 mm -- no location in Karnataka receives "
                   "under 100 mm in a year; such totals indicate a gauge that "
                   "reported for only part of the year"),
    "peer_ratio": ("annual total >= 25% of the median of other gauges in the "
                   "same 0.25 deg cell -- catches partial-year reporting that "
                   "clears the absolute floor"),
}
RAIN_FLOOR_MM = 100.0
PEER_RATIO_MIN = 0.25
PEER_MIN_N = 4          # peer test needs enough neighbours to have a median


def norm_name(x: str) -> str:
    x = unicodedata.normalize("NFKD", x or "").upper()
    x = re.sub(r"\((GP|HOBLI|TALUK|H)\)", "", x)
    return re.sub(r"[^A-Z0-9]", "", x)


def fetch(url: str, path: str, timeout: int = 600) -> bytes:
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return open(path, "rb").read()
    with urllib.request.urlopen(url, timeout=timeout) as r:
        data = r.read()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return data


def parse_dods(raw: bytes, shape: tuple, dtype: str = ">f4") -> np.ndarray:
    """Parse an OPeNDAP .dods Array payload (same routine as prepare_dem.py)."""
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


def load_stations():
    """Join KSNDMC annual rainfall to verified coordinates. Returns rows + report."""
    raw_kml = fetch(KML_URL, KML_PATH)
    raw_csv = fetch(CSV_URL, CSV_PATH)
    s = raw_kml.decode("utf-8", "replace")

    kml = []
    for b in re.findall(r"<Placemark>(.*?)</Placemark>", s, re.S):
        def f(n):
            m = re.search(rf'<SimpleData name="{n}">(.*?)</SimpleData>', b, re.S)
            return m.group(1).strip() if m else None
        c = re.search(r"<coordinates>\s*([-\d.]+),([-\d.]+)", b)
        if not c:
            continue
        kml.append(dict(name=f("TM_RainGauge_LocationName"),
                        kgis=f("KGISCode"), village=f("KGISVillageID"),
                        lon=float(c.group(1)), lat=float(c.group(2))))

    byname = collections.defaultdict(list)
    for k in kml:
        byname[norm_name(k["name"])].append(k)

    rows = list(csv.DictReader(open(CSV_PATH, encoding="utf-8", errors="replace")))
    rep = collections.Counter()
    out = []
    for r in rows:
        cand = byname.get(norm_name(r["STATION"]))
        if not cand:
            rep["drop_unmatched"] += 1
            continue
        if len(cand) > 1:
            # Ambiguous names sit a median 142 km apart, so they cannot be
            # resolved without a district field in the KML. Dropped, not guessed.
            rep["drop_ambiguous"] += 1
            continue
        try:
            mm = float(r["TOTAL_RAIN (mm)"])
        except (TypeError, ValueError):
            rep["drop_rain_nonnumeric"] += 1
            continue
        k = cand[0]
        out.append(dict(district=r["DISTRICT"], taluk=r["TALUK"],
                        station=r["STATION"], kgis=k["kgis"], village=k["village"],
                        lat=k["lat"], lon=k["lon"], rain=mm))
    rep["joined"] = len(out)
    rep["csv_rows"] = len(rows)
    rep["kml_points"] = len(kml)
    return out, rep


def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    print("=" * 74)
    print(f"KSNDMC OBSERVED-STATION DATASET   {PREP_VERSION}   year {OBS_YEAR}")
    print("=" * 74)

    rows, rep = load_stations()
    print(f"\nCSV station rows            : {rep['csv_rows']:,}")
    print(f"KML gauge locations         : {rep['kml_points']:,}")
    print(f"  dropped, name unmatched   : {rep['drop_unmatched']:,}")
    print(f"  dropped, name ambiguous   : {rep['drop_ambiguous']:,}")
    print(f"  dropped, rainfall non-num : {rep['drop_rain_nonnumeric']:,}")
    print(f"joined with coordinates     : {rep['joined']:,}")

    lat = np.array([r["lat"] for r in rows])
    lon = np.array([r["lon"] for r in rows])
    rain = np.array([r["rain"] for r in rows])

    # ---- QC ----------------------------------------------------------------
    keep = np.ones(len(rows), bool)
    qc = collections.OrderedDict()

    m = np.isfinite(lat) & np.isfinite(lon) & (lat > 11.0) & (lat < 19.0) \
        & (lon > 73.5) & (lon < 79.0)
    qc["coord_valid"] = int((~m & keep).sum()); keep &= m

    m = np.isfinite(rain)
    qc["rain_finite"] = int((~m & keep).sum()); keep &= m

    m = rain >= 0
    qc["rain_nonneg"] = int((~m & keep).sum()); keep &= m

    m = rain >= RAIN_FLOOR_MM
    qc["rain_floor"] = int((~m & keep).sum()); keep &= m

    # peer test, evaluated on 0.25 deg cells using only stations still kept
    D = np.load(os.path.join(GRID_DIR, "imd_grid_annual.npz"))
    glat, glon, years = D["lat"], D["lon"], D["years"]
    yi = int(np.where(years == OBS_YEAR)[0][0])
    gi = np.clip(np.searchsorted(glat, lat - 0.125), 0, len(glat) - 1)
    gj = np.clip(np.searchsorted(glon, lon - 0.125), 0, len(glon) - 1)
    cell = gi.astype(np.int64) * len(glon) + gj

    med = {}
    for c in np.unique(cell[keep]):
        v = rain[keep & (cell == c)]
        if len(v) >= PEER_MIN_N:
            med[c] = float(np.median(v))
    ratio = np.array([rain[i] / med[cell[i]] if cell[i] in med and med[cell[i]] > 0
                      else np.inf for i in range(len(rows))])
    m = ratio >= PEER_RATIO_MIN
    qc["peer_ratio"] = int((~m & keep).sum()); keep &= m

    print("\nQUALITY CONTROL (all rules predeclared in QC_RULES)")
    for k, n in qc.items():
        print(f"  dropped by {k:<14}: {n:>5}   [{QC_RULES[k]}]")
    print(f"  stations retained         : {int(keep.sum()):,} "
          f"({100 * keep.mean():.1f}% of joined)")

    lat, lon, rain, cell = lat[keep], lon[keep], rain[keep], cell[keep]
    rows = [r for r, k in zip(rows, keep) if k]
    gi, gj = gi[keep], gj[keep]

    # ---- coarse baseline: the IMD 0.25 deg cell value for the same year -----
    coarse = D["annual_sum"][yi][gi, gj].astype(np.float64)
    valid = D["annual_valid"][yi][gi, gj]
    ok = np.isfinite(coarse) & (valid >= 360)
    print(f"\nIMD {OBS_YEAR} coarse value available: {int(ok.sum()):,} / {len(ok):,}")
    lat, lon, rain, cell, coarse = lat[ok], lon[ok], rain[ok], cell[ok], coarse[ok]
    rows = [r for r, k in zip(rows, ok) if k]

    # ---- fine DEM ----------------------------------------------------------
    i0 = int(round((WIN_LAT[0] + 90.0) / DEM_RES))
    i1 = int(round((WIN_LAT[1] + 90.0) / DEM_RES))
    j0 = int(round((WIN_LON[0] + 180.0) / DEM_RES))
    j1 = int(round((WIN_LON[1] + 180.0) / DEM_RES))
    nlat, nlon = i1 - i0, j1 - j0
    print(f"\nETOPO 2022 30s window: {nlat} x {nlon} = {nlat * nlon:,} points")

    os.makedirs(RAW_DIR, exist_ok=True)
    dl = fetch(f"{DEM_BASE}.dods?lat[{i0}:1:{i1 - 1}]",
               os.path.join(RAW_DIR, "etopo30s_ka_lat.dods"))
    dj = fetch(f"{DEM_BASE}.dods?lon[{j0}:1:{j1 - 1}]",
               os.path.join(RAW_DIR, "etopo30s_ka_lon.dods"))
    dz = fetch(f"{DEM_BASE}.dods?z[{i0}:1:{i1 - 1}][{j0}:1:{j1 - 1}]",
               os.path.join(RAW_DIR, "etopo30s_ka_z.dods"))
    dlat = parse_dods(dl, (nlat,), ">f8").astype(np.float64)
    dlon = parse_dods(dj, (nlon,), ">f8").astype(np.float64)
    z = parse_dods(dz, (nlat, nlon), ">f4").astype(np.float64)

    # Axis verification. prepare_dem.py records why this is mandatory: the file
    # is named N90W180 but its latitude axis ASCENDS from -90, and assuming
    # otherwise silently returned the southern Indian Ocean.
    if not (dlat[1] > dlat[0]):
        raise SystemExit("FAIL: latitude axis is not ascending; indices wrong")
    if not (WIN_LAT[0] - 0.1 <= dlat[0] <= WIN_LAT[0] + 0.1):
        raise SystemExit(f"FAIL: latitude starts at {dlat[0]}, expected ~{WIN_LAT[0]}")
    if not (WIN_LON[0] - 0.1 <= dlon[0] <= WIN_LON[0] + 0.1):
        raise SystemExit(f"FAIL: longitude starts at {dlon[0]}, expected ~{WIN_LON[0]}")
    land = z > 0
    print(f"  lat {dlat[0]:.3f}..{dlat[-1]:.3f}  lon {dlon[0]:.3f}..{dlon[-1]:.3f}")
    print(f"  elevation {z.min():.0f}..{z.max():.0f} m   land fraction "
          f"{100 * land.mean():.1f}%")
    if z.max() < 1000:
        raise SystemExit("FAIL: max elevation < 1000 m; window does not cover the Ghats")

    # ---- flow on the fine grid --------------------------------------------
    F = np.load(os.path.join(GRID_DIR, "imd_grid_flow.npz"))
    fi = np.clip(np.searchsorted(glat, dlat - 0.125), 0, len(glat) - 1)
    fj = np.clip(np.searchsorted(glon, dlon - 0.125), 0, len(glon) - 1)
    fu = F["flow_u"][np.ix_(fi, fj)].astype(np.float64)
    fv = F["flow_v"][np.ix_(fi, fj)].astype(np.float64)
    fu = np.where(np.isfinite(fu), fu, 0.0)
    fv = np.where(np.isfinite(fv), fv, 0.0)
    west = (fu > 0).mean()
    print(f"  flow field sampled: {100 * west:.1f}% of window cells westerly")
    if west < 0.75:
        raise SystemExit("FAIL: monsoon flow field does not look westerly")

    # ---- identical terrain-flow formulas, evaluated at ~900 m ---------------
    fields = T.build_fields(dlat, dlon, np.where(land, z, np.nan), land, fu, fv)
    fields["elev_mean"] = np.where(land, z, 0.0)

    # local roughness at station scale: std and relief in a ~5 km neighbourhood
    k = 3   # +/- 3 cells at 30s ~= +/- 2.8 km
    pad = np.pad(fields["elev_mean"], k, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (2 * k + 1, 2 * k + 1))
    fields["elev_std"] = win.std(axis=(-2, -1))
    fields["elev_relief"] = win.max(axis=(-2, -1)) - win.min(axis=(-2, -1))

    # ---- sample every field at the station coordinates ---------------------
    si = np.clip(np.rint((lat - dlat[0]) / DEM_RES), 0, nlat - 1).astype(int)
    sj = np.clip(np.rint((lon - dlon[0]) / DEM_RES), 0, nlon - 1).astype(int)
    out = dict(lat=lat, lon=lon, rain=rain, coarse=coarse, cell=cell,
               year=np.full(len(lat), OBS_YEAR))
    for name in (T.TERRAIN_COVS + T.FLOW_COVS + ["flow_u", "flow_v", "flow_speed"]):
        if name in fields:
            out[name] = np.asarray(fields[name])[si, sj].astype(np.float64)
    out["district"] = np.array([r["district"] for r in rows])
    out["taluk"] = np.array([r["taluk"] for r in rows])
    out["kgis"] = np.array([r["kgis"] for r in rows])

    missing = [n for n in (T.TERRAIN_COVS + T.FLOW_COVS) if n not in out]
    if missing:
        raise SystemExit(f"FAIL: covariates not built: {missing}")

    # ---- within-cell structure actually present ---------------------------
    uq, inv, cnt = np.unique(cell, return_inverse=True, return_counts=True)
    cmean = np.bincount(inv, weights=rain) / np.bincount(inv)
    dev = rain - cmean[inv]
    multi = cnt[inv] >= 2
    print(f"\nSTATIONS {len(rain):,} in {len(uq):,} IMD cells "
          f"(median {int(np.median(cnt))} per cell)")
    print(f"  observed rainfall  : {rain.min():.0f} .. {rain.max():.0f} mm "
          f"(median {np.median(rain):.0f})")
    print(f"  within-cell deviation std (cells with >=2 gauges): "
          f"{dev[multi].std():.1f} mm")
    print(f"  between-cell std of cell means                  : "
          f"{cmean.std():.1f} mm")
    frac = dev[multi].var() / (dev[multi].var() + cmean.std() ** 2)
    print(f"  share of variance that is WITHIN cells          : {100 * frac:.1f}%")

    np.savez_compressed(os.path.join(OUT_DIR, "ksndmc_stations_2023.npz"), **out)
    prov = dict(
        version=PREP_VERSION, year=OBS_YEAR,
        rainfall_source="KSNDMC via Open City data portal, licence Other (Public Domain)",
        rainfall_url=CSV_URL,
        rainfall_sha256=hashlib.sha256(open(CSV_PATH, "rb").read()).hexdigest(),
        locations_url=KML_URL,
        locations_sha256=hashlib.sha256(open(KML_PATH, "rb").read()).hexdigest(),
        dem_source="NOAA NCEI ETOPO 2022, 30 arc-second surface elevation",
        dem_url=DEM_BASE, dem_window=dict(lat=WIN_LAT, lon=WIN_LON),
        dem_sha256=hashlib.sha256(open(os.path.join(RAW_DIR, "etopo30s_ka_z.dods"),
                                       "rb").read()).hexdigest(),
        flow_source="reused data/imd_grid/imd_grid_flow.npz (NCEP/NCAR R1 850 hPa JJAS LTM)",
        coarse_baseline=f"IMD 0.25 deg gridded annual rainfall, year {OBS_YEAR}",
        qc_rules=QC_RULES, qc_dropped=dict(qc), join_report=dict(rep),
        stations_retained=int(len(rain)),
        note=("Annual totals only; KSNDMC publishes station-level data for 2023 "
              "alone. JJAS cannot be separated. Single year -- see "
              "KARNATAKA_OBSERVED_TARGET_PLAN.md for the consequences."),
    )
    with open(os.path.join(OUT_DIR, "ksndmc_provenance.json"), "w",
              encoding="utf-8") as fh:
        json.dump(prov, fh, indent=2)
    print(f"\nwrote {os.path.join(OUT_DIR, 'ksndmc_stations_2023.npz')}")
    print(f"wrote {os.path.join(OUT_DIR, 'ksndmc_provenance.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

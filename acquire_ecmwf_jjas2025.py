"""Matched JJAS 2025 ECMWF IFS 0.25 deg slice — tp only, steps 24..168 h, 00 UTC runs.

Run: py acquire_ecmwf_jjas2025.py [--leads 1] [--leads 1,2,3]

This is the MINIMUM slice that supports the same error decomposition already performed for
GFS: one variable (tp), one cycle (00 UTC), seven daily steps, the same India domain, the
same 122 JJAS 2025 run dates.  Nothing else from the ECMWF archive is fetched.

Structural facts verified before writing this (docs/ECMWF_SEMANTIC_PROBE.md):
  * tp at step N is CUMULATIVE 0->N hours from the run time (accum_len = N, stat proc = 1)
    -- the same structure as the GFS `0-N day acc` records, so daily rainfall is built the
    same way: daily(N) = cum(24N) - cum(24(N-1)).
  * units are METRES; the ONLY conversion applied is x1000 to mm, read from the record.
  * the longitude axis starts at 180 deg and WRAPS, unlike GFS.  Index selection is done
    on the wrapped axis with an exactness assertion -- never by interpolation.

Raw GRIB bytes are not retained for all 854 records (~800 MB, mostly ocean).  The bucket
key, byte range and sha256 of every retrieved record are recorded, which is sufficient to
re-fetch and re-verify any of them exactly.  The 12 probe records are kept as fixtures.
"""
import csv
import datetime as dt
import hashlib
import json
import os
import sys
import time

import numpy as np
import requests

import eccodes_setup as E
import grib2_min as G

BUCKET = "https://ecmwf-forecasts.s3.amazonaws.com"
START, END = dt.date(2025, 6, 1), dt.date(2025, 9, 30)
LEADS = [1, 2, 3, 4, 5, 6, 7]
OUT = "data/sih26074/ecmwf"
VERSION = "ecmwf-ifs-jjas2025-matched-1.0.0"
RETRIEVED = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# The identical India analysis domain used for GFS.
IMD_LAT = np.round(np.arange(6.5, 38.5 + 1e-9, 0.25), 4)      # 129, ascending
IMD_LON = np.round(np.arange(66.5, 100.0 + 1e-9, 0.25), 4)    # 135, ascending

SESSION = requests.Session()
SESSION.headers["User-Agent"] = "SIH26074 matched ECMWF slice (research)"


class DataError(RuntimeError):
    """A genuine problem with the archive contents. Never retried, never filled."""


def get(url, **kw):
    """Sequential fetch with backoff. HTTP 503 SlowDown is a rate limit, not missing data;
    a retry re-requests the same bytes and re-verifies them."""
    for attempt in range(8):
        try:
            r = SESSION.get(url, timeout=240, **kw)
        except requests.RequestException:
            time.sleep(min(4 * 2 ** attempt, 120))
            continue
        if r.status_code in (200, 206):
            return r
        if r.status_code in (429, 503):
            time.sleep(min(4 * 2 ** attempt, 120))
            continue
        raise DataError(f"HTTP {r.status_code} for {url}")
    raise RuntimeError(f"gave up after backoff: {url}")


def run_dates():
    d, out = START, []
    while d <= END:
        out.append(d)
        d += dt.timedelta(days=1)
    return out


def _lon_index():
    """Index of each IMD longitude on the ECMWF wrapped axis, with an exactness check."""
    return None            # resolved per-record against the record's own section 3


def crop_india(raw):
    """Crop to the IMD axes by index selection on the record's OWN axes. No interpolation.

    ECMWF longitudes run 180 .. 359.75, 0 .. 179.75 after wrapping, so the array is not
    monotonic and searchsorted cannot be used; the index is found by exact match.
    """
    m = G.metadata(raw)
    vals, me = E.decode(raw)
    if me["units"] != "m":
        raise DataError(f"unexpected units {me['units']!r} — expected metres")
    v = vals.reshape(m["nj"], m["ni"])
    lat, lon = G.grid(m)
    ii = np.array([int(np.abs(lat - x).argmin()) for x in IMD_LAT])
    jj = np.array([int(np.abs(lon - x).argmin()) for x in IMD_LON])
    if not np.allclose(lat[ii], IMD_LAT, atol=1e-9) or \
       not np.allclose(lon[jj], IMD_LON, atol=1e-9):
        raise DataError("ECMWF axes do not coincide with the IMD grid — refusing to resample")
    # metres -> millimetres. The ONLY unit conversion in this pipeline.
    return (v[np.ix_(ii, jj)] * 1000.0).astype(np.float32), m, me


def fetch_tp(run, lead):
    step = lead * 24
    base = f"{BUCKET}/{run:%Y%m%d}/00z/ifs/0p25/oper/{run:%Y%m%d}000000-{step}h-oper-fc"
    txt = get(base + ".index").text
    if not txt.lstrip().startswith("{"):
        raise DataError(f"index is not JSON for {base}")
    idx = [json.loads(l) for l in txt.splitlines() if l.strip()]
    tp = [x for x in idx if x.get("param") == "tp"]
    if len(tp) != 1:
        raise DataError(f"{len(tp)} tp entries for {run} step {step}")
    e = tp[0]
    a, b = e["_offset"], e["_offset"] + e["_length"] - 1
    raw = get(base + ".grib2", headers={"Range": f"bytes={a}-{b}"}).content
    if len(raw) != e["_length"]:
        raise DataError(f"short read {len(raw)} of {e['_length']}")
    return raw, dict(key=f"{run:%Y%m%d}/00z/ifs/0p25/oper/"
                         f"{run:%Y%m%d}000000-{step}h-oper-fc.grib2",
                     url=base + ".grib2", byte_start=a, byte_end=b,
                     index_entry=json.dumps(e), record_bytes=len(raw),
                     sha256=hashlib.sha256(raw).hexdigest())


def acquire_lead(lead, dates):
    """One npz per lead, so partial progress is always complete for the leads it covers."""
    path = f"{OUT}/jjas2025_cum_lead{lead}.npz"
    if os.path.exists(path):
        print(f"  lead {lead}: already present, skipping")
        return json.load(open(f"{OUT}/manifest_lead{lead}.json"))
    cube = np.full((len(dates), len(IMD_LAT), len(IMD_LON)), np.nan, np.float32)
    rows, transferred, t0 = [], 0, time.time()
    for k, d in enumerate(dates):
        raw, prov = fetch_tp(d, lead)
        transferred += len(raw)
        field, m, me = crop_india(raw)
        cube[k] = field
        end = dt.datetime.strptime(m["interval_end"], "%Y-%m-%dT%H:%M:%SZ")
        ref = dt.datetime.strptime(m["reference_time"], "%Y-%m-%dT%H:%M:%SZ")
        if m["significance_of_reference_time"] != 1 or m["type_of_data"] != 1:
            raise DataError(f"not a forecast product: {prov['key']}")
        if not (ref < end):
            raise DataError(f"valid_time not after run_time: {prov['key']}")
        if m["length_of_time_range"] != lead * 24:
            raise DataError(f"accumulation {m['length_of_time_range']}h != {lead*24}h")
        if ref.strftime("%Y%m%d") != f"{d:%Y%m%d}":
            raise DataError(f"GRIB reference date disagrees with the path: {prov['key']}")
        rows.append(dict(**prov, run_time=m["reference_time"],
                         valid_time=m["interval_end"],
                         valid_date=(end - dt.timedelta(days=1)).strftime("%Y-%m-%d"),
                         lead_days=lead, lead_hours=lead * 24,
                         accum_start=m["reference_time"],
                         accum_hours=m["length_of_time_range"],
                         statistical_process=m["statistical_process"],
                         significance_of_reference_time=m["significance_of_reference_time"],
                         type_of_data=m["type_of_data"],
                         param_category=m["param_category"],
                         param_number=m["param_number"],
                         native_units=me["units"], stored_units="mm",
                         unit_conversion="x1000 (m -> mm)",
                         packing=me["packingType"], centre=me["centre"],
                         data_type=me["dataType"],
                         ni=m["ni"], nj=m["nj"], di=m["di"], dj=m["dj"],
                         lon1=m["lon1"], lon_convention="180..359.75, 0..179.75 (wrapped)",
                         domain=f"{IMD_LAT[0]}..{IMD_LAT[-1]}N {IMD_LON[0]}..{IMD_LON[-1]}E "
                                f"0.25deg {len(IMD_LAT)}x{len(IMD_LON)}",
                         cum_min=float(np.nanmin(field)), cum_max=float(np.nanmax(field)),
                         cum_mean=float(np.nanmean(field)),
                         retrieval_date=RETRIEVED, version=VERSION))
        if (k + 1) % 20 == 0 or k + 1 == len(dates):
            el = time.time() - t0
            sys.stderr.write(f"  lead {lead}: {k+1}/{len(dates)} runs, "
                             f"{transferred/1e6:.0f} MB, {el/60:.1f} min "
                             f"({el/(k+1):.1f} s/record)\n")
            sys.stderr.flush()
    if not np.isfinite(cube).all():
        raise DataError(f"non-finite values in lead {lead} cube")
    np.savez_compressed(path, cum_precip_mm=cube,
                        run_date=np.array([d.isoformat() for d in dates]),
                        lead_days=np.array([lead], np.int16),
                        lat=IMD_LAT, lon=IMD_LON,
                        cycle_utc=np.array([0], np.int16),
                        version=np.array([VERSION]),
                        note=np.array(["ECMWF IFS tp, cumulative from run time, converted "
                                       "m -> mm; daily = cum[N] - cum[N-1]"]))
    json.dump(rows, open(f"{OUT}/manifest_lead{lead}.json", "w"), indent=1)
    print(f"  lead {lead}: DONE — {len(rows)} records, {transferred/1e6:.1f} MB "
          f"transferred, cube {os.path.getsize(path)/1e6:.1f} MB")
    return rows


def main():
    os.makedirs(OUT, exist_ok=True)
    leads = LEADS
    if "--leads" in sys.argv:
        leads = [int(x) for x in sys.argv[sys.argv.index("--leads") + 1].split(",")]
    dates = run_dates()
    print(f"ECMWF IFS matched slice: {len(dates)} runs x leads {leads}")
    allrows = []
    for lead in leads:
        allrows += acquire_lead(lead, dates)
    cols = list(allrows[0])
    with open("ECMWF_JJAS2025_MANIFEST.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(sorted(allrows, key=lambda r: (r["run_time"], r["lead_days"])))
    print(f"manifest: {len(allrows)} records -> ECMWF_JJAS2025_MANIFEST.csv")


if __name__ == "__main__":
    main()

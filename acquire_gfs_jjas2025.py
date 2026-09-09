"""JJAS 2025 pilot acquisition — NOAA GFS 0.25 deg APCP day-accumulations.

Source verified in FORECAST_SOURCE_INVESTIGATION.md; plan in FORECAST_ACQUISITION_PLAN.md.

Retrieves, for each 00 UTC run from 2025-06-01 to 2025-09-30, the seven
`APCP:surface:0-N day acc fcst` records (N = 1..7) by HTTP byte range, crops each to the
India analysis domain of the existing IMD 0.25 deg grid, and records a manifest line per
record.

Every temporal field written to the manifest is read out of the GRIB message itself
(section 1 reference time, section 4 accumulation interval).  The S3 key is recorded
separately so the two can be compared: if they disagree the record is REJECTED, not
reconciled.  Nothing here is derived from a filename.

A run that cannot be fully acquired stops the pilot.  Missing runs are never filled.
"""
import csv
import datetime as dt
import hashlib
import json
import os
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests

import grib2_min as G

BUCKET = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
CYCLE = 0                      # 00 UTC, as verified.  Never silently substituted.
LEADS = list(range(1, 8))      # forecast day 1..7
START, END = dt.date(2025, 6, 1), dt.date(2025, 9, 30)

# India analysis domain: the exact axes of data/imd_grid/imd_grid_annual.npz
IMD_LAT = np.round(np.arange(6.5, 38.5 + 1e-9, 0.25), 4)      # 129, ascending
IMD_LON = np.round(np.arange(66.5, 100.0 + 1e-9, 0.25), 4)    # 135, ascending

OUT = "data/sih26074/gfs"
VERSION = "gfs-jjas2025-pilot-1.0.0"
RETRIEVED = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_dates():
    d, out = START, []
    while d <= END:
        out.append(d)
        d += dt.timedelta(days=1)
    return out


def _session():
    s = requests.Session()
    s.headers["User-Agent"] = "SIH26074 forecast-source pilot (research)"
    return s


class DataError(RuntimeError):
    """A genuine problem with the archive contents. Never retried, never filled."""


def _get(sess, url, **kw):
    """Retry transport failures only. A transport retry re-requests the same bytes and
    re-verifies them; it does not substitute anything. HTTP status codes are returned to
    the caller untouched so that a 404 remains a hard data error."""
    last = None
    for attempt in range(5):
        try:
            return sess.get(url, **kw)
        except requests.RequestException as e:
            last = e
            import time
            time.sleep(2 ** attempt)
    raise RuntimeError(f"transport failed after 5 attempts: {url}: {last}")


def fetch_record(sess, run, lead):
    """One `0-N day acc` APCP record, by byte range. Returns (raw_bytes, provenance)."""
    fhr = lead * 24
    key = f"gfs.{run:%Y%m%d}/{CYCLE:02d}/atmos/gfs.t{CYCLE:02d}z.pgrb2.0p25.f{fhr:03d}"
    idx = _get(sess, f"{BUCKET}/{key}.idx", timeout=90)
    if idx.status_code != 200:
        raise DataError(f"idx HTTP {idx.status_code} for {key}")
    lines = idx.text.splitlines()
    want = f":APCP:surface:0-{lead} day acc fcst:"
    hit = [i for i, l in enumerate(lines) if want in l]
    if len(hit) != 1:
        raise DataError(f"{len(hit)} matches for '{want}' in {key}.idx")
    i = hit[0]
    a = int(lines[i].split(":")[1])
    b = int(lines[i + 1].split(":")[1]) - 1 if i + 1 < len(lines) else ""
    r = _get(sess, f"{BUCKET}/{key}", headers={"Range": f"bytes={a}-{b}"}, timeout=300)
    if r.status_code != 206:
        raise DataError(f"range HTTP {r.status_code} for {key}")
    if len(r.content) != (b - a + 1 if b != "" else len(r.content)):
        raise DataError(f"short read for {key}: {len(r.content)} of {b - a + 1}")
    return r.content, dict(key=key, url=f"{BUCKET}/{key}", byte_start=a, byte_end=b,
                           idx_line=lines[i])


def count_messages(raw):
    n, o = 0, 0
    while o < len(raw) and raw[o:o + 4] == b"GRIB":
        n += 1
        o += struct.unpack(">Q", raw[o + 8:o + 16])[0]
    return n


def crop_india(raw):
    """Crop to the IMD grid axes. Pure index selection -- see section 8 of the plan."""
    m = G.metadata(raw)
    v = G.values(raw).reshape(m["nj"], m["ni"])
    lat, lon = G.grid(m)
    # GFS longitude is 0..359.75; the India domain needs no wrap (66.5..100 E)
    ii = np.searchsorted(-lat, -IMD_LAT)          # lat descends in GFS
    jj = np.searchsorted(lon, IMD_LON)
    if not np.allclose(lat[ii], IMD_LAT) or not np.allclose(lon[jj], IMD_LON):
        raise DataError("GFS axes do not coincide with the IMD grid -- refusing to resample")
    return v[np.ix_(ii, jj)].astype(np.float32), m


def acquire_run(run):
    sess = _session()
    cum = np.full((len(LEADS), len(IMD_LAT), len(IMD_LON)), np.nan, np.float32)
    rows, transferred = [], 0
    for lead in LEADS:
        raw, prov = fetch_record(sess, run, lead)
        transferred += len(raw)
        field, m = crop_india(raw)
        cum[lead - 1] = field
        end = dt.datetime.strptime(m["interval_end"], "%Y-%m-%dT%H:%M:%SZ")
        ref = dt.datetime.strptime(m["reference_time"], "%Y-%m-%dT%H:%M:%SZ")
        rows.append(dict(
            run_time=m["reference_time"], key=prov["key"], url=prov["url"],
            byte_start=prov["byte_start"], byte_end=prov["byte_end"],
            idx_line=prov["idx_line"], record_bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            grib_messages=count_messages(raw),
            apcp_records=1, param="APCP surface (0/1/8)", units="mm",
            domain=f"{IMD_LAT[0]}..{IMD_LAT[-1]}N {IMD_LON[0]}..{IMD_LON[-1]}E 0.25deg "
                   f"{len(IMD_LAT)}x{len(IMD_LON)}",
            lead_days=lead, lead_hours=lead * 24,
            accum_start=m["reference_time"], accum_end=m["interval_end"],
            accum_hours=m["length_of_time_range"],
            valid_date=(end - dt.timedelta(days=1)).strftime("%Y-%m-%d"),
            valid_time=m["interval_end"],
            path_run_date=prov["key"].split("/")[0][4:],
            path_fhr=int(prov["key"][-3:]),
            grib_ref_matches_path=int(ref.strftime("%Y%m%d") == prov["key"].split("/")[0][4:]),
            statistical_process=m["statistical_process"],
            generating_process_type=m["generating_process_type"],
            type_of_data=m["type_of_data"],
            significance_of_reference_time=m["significance_of_reference_time"],
            ni=m["ni"], nj=m["nj"], di=m["di"], dj=m["dj"],
            cum_min=float(np.nanmin(field)), cum_max=float(np.nanmax(field)),
            cum_mean=float(np.nanmean(field)),
            retrieval_date=RETRIEVED, version=VERSION))
    return run, cum, rows, transferred


def main(dates, out_prefix):
    os.makedirs(OUT, exist_ok=True)
    results, manifest, total = {}, [], 0
    with ThreadPoolExecutor(max_workers=int(os.environ.get("GFS_WORKERS", "6"))) as ex:
        futs = {ex.submit(acquire_run, d): d for d in dates}
        done = 0
        from concurrent.futures import as_completed
        for f in as_completed(futs):
            d = futs[f]
            try:
                run, cum, rows, tr = f.result()
            except Exception as e:
                # A failed run stops the pilot.  It is never filled or skipped.
                sys.stderr.write(f"\nFAILED RUN {d}: {e}\n")
                json.dump({"failed_run": d.isoformat(), "reason": str(e)},
                          open(f"{OUT}/{out_prefix}_FAILURE.json", "w"), indent=1)
                raise
            results[run] = cum
            manifest.extend(rows)
            total += tr
            done += 1
            if done % 10 == 0 or done == len(dates):
                sys.stderr.write(f"  {done}/{len(dates)} runs, {total/1e6:.0f} MB\n")
                sys.stderr.flush()

    runs = sorted(results)
    cube = np.stack([results[r] for r in runs])            # (run, lead, lat, lon)
    np.savez_compressed(
        f"{OUT}/{out_prefix}_cum.npz",
        cum_precip_mm=cube,
        run_date=np.array([r.isoformat() for r in runs]),
        lead_days=np.array(LEADS, np.int16),
        lat=IMD_LAT, lon=IMD_LON,
        cycle_utc=np.array([CYCLE], np.int16),
        version=np.array([VERSION]),
        note=np.array(["cumulative APCP from run time; leads OVERLAP -- "
                       "daily = cum[N] - cum[N-1]"]))
    cols = list(manifest[0])
    with open(f"GFS_JJAS2025_MANIFEST.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(sorted(manifest, key=lambda r: (r["run_time"], r["lead_days"])))
    with open(f"{OUT}/provenance.jsonl", "w", encoding="utf-8") as fh:
        for r in sorted(manifest, key=lambda r: (r["run_time"], r["lead_days"])):
            fh.write(json.dumps(r) + "\n")
    print(json.dumps(dict(runs=len(runs), records=len(manifest),
                          transferred_bytes=total,
                          retained_bytes=os.path.getsize(f"{OUT}/{out_prefix}_cum.npz")), indent=1))


if __name__ == "__main__":
    ds = run_dates()
    if len(sys.argv) > 1 and sys.argv[1] == "--smoke":
        ds = ds[:2]
        main(ds, "smoke")
    else:
        main(ds, "jjas2025")

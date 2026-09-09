"""Fetch the LATEST operational ECMWF IFS 0.25 deg run — genuine future forecasts.

Run: py acquire_ecmwf_live.py [--leads 10] [--force]

WHY THIS EXISTS
---------------
The JJAS 2025 cube is a fixed verified archive: it answers "how good is this forecast?"
because 1,054 gauges can be checked against it.  It cannot answer "will it rain on my
field on Thursday?", which is the question an agro-advisory service actually exists to
answer.  This script supplies that, from the SAME bucket, the SAME parser and the SAME
semantic gates that the archive passed.

WHAT IS AND IS NOT CLAIMED
--------------------------
This is a real, current, operational 0.25 deg forecast.  It is NOT a Panchayat-level
prediction, and nothing here changes that: the information-value gate failed at 0.25 deg,
so the product still labels every value "0.25 deg forecast cell. NOT a Panchayat
prediction."  What changes is only the DATE — the same honest quantity, for the future
instead of for last season.

SEMANTIC GATES (identical to the archive; any failure aborts rather than fills)
  * run time read from GRIB section 1, never from the filename or the S3 key
  * significance_of_reference_time == 1  (start of forecast) and type_of_data == 1
  * valid_time strictly after run_time
  * accumulation length == lead * 24 h
  * GRIB reference date must equal the date in the object key
  * units read from the record; the ONLY conversion is metres -> millimetres
  * daily rainfall = cum(24N) - cum(24(N-1)), never a sum of overlapping accumulations
  * axes must coincide exactly with the IMD grid or the run is refused, never resampled
"""
from __future__ import annotations

import argparse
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
OUT = "data/sih26074/ecmwf"
LIVE_NPZ = f"{OUT}/live_latest.npz"
LIVE_MANIFEST = f"{OUT}/live_manifest.json"
VERSION = "ecmwf-ifs-live-1.0.0"
MAX_LEADS = 10                      # ECMWF open data serves daily steps to 240 h

IMD_LAT = np.round(np.arange(6.5, 38.5 + 1e-9, 0.25), 4)
IMD_LON = np.round(np.arange(66.5, 100.0 + 1e-9, 0.25), 4)

SESSION = requests.Session()
SESSION.headers["User-Agent"] = "SIH26074 live ECMWF slice (research prototype)"


class DataError(RuntimeError):
    """A genuine problem with the archive contents. Never retried, never filled."""


def get(url, **kw):
    for attempt in range(6):
        try:
            r = SESSION.get(url, timeout=180, **kw)
        except requests.RequestException:
            time.sleep(min(3 * 2 ** attempt, 60))
            continue
        if r.status_code in (200, 206):
            return r
        if r.status_code == 404:
            raise FileNotFoundError(url)
        if r.status_code in (429, 503):
            time.sleep(min(3 * 2 ** attempt, 60))
            continue
        raise DataError(f"HTTP {r.status_code} for {url}")
    raise RuntimeError(f"gave up after backoff: {url}")


def latest_run(now=None, search_days=3):
    """Newest published run, newest first. ECMWF publishes 00z and 12z on this feed."""
    now = now or dt.datetime.now(dt.timezone.utc)
    for back in range(search_days * 2 + 1):
        t = now - dt.timedelta(hours=12 * back)
        d = t.date()
        cyc = "12" if t.hour >= 12 else "00"
        url = (f"{BUCKET}/{d:%Y%m%d}/{cyc}z/ifs/0p25/oper/"
               f"{d:%Y%m%d}{cyc}0000-24h-oper-fc.index")
        try:
            get(url)
            return d, cyc
        except FileNotFoundError:
            continue
    raise DataError("no published ECMWF run found in the search window")


def fetch_tp(run_date, cyc, lead):
    step = lead * 24
    base = (f"{BUCKET}/{run_date:%Y%m%d}/{cyc}z/ifs/0p25/oper/"
            f"{run_date:%Y%m%d}{cyc}0000-{step}h-oper-fc")
    txt = get(base + ".index").text
    idx = [json.loads(l) for l in txt.splitlines() if l.strip()]
    tp = [x for x in idx if x.get("param") == "tp"]
    if len(tp) != 1:
        raise DataError(f"{len(tp)} tp entries for {run_date} {cyc}z step {step}")
    e = tp[0]
    a, b = e["_offset"], e["_offset"] + e["_length"] - 1
    raw = get(base + ".grib2", headers={"Range": f"bytes={a}-{b}"}).content
    if len(raw) != e["_length"]:
        raise DataError(f"short read {len(raw)} of {e['_length']}")
    return raw, dict(key=f"{run_date:%Y%m%d}/{cyc}z/.../{step}h-oper-fc.grib2",
                     byte_start=a, byte_end=b, record_bytes=len(raw),
                     sha256=hashlib.sha256(raw).hexdigest())


def crop_india(raw):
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
    return (v[np.ix_(ii, jj)] * 1000.0).astype(np.float32), m, me


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--leads", type=int, default=MAX_LEADS)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    run_date, cyc = latest_run()
    run_iso = f"{run_date:%Y-%m-%d}T{cyc}:00:00Z"
    print(f"latest published run: {run_date} {cyc}z")

    if os.path.exists(LIVE_MANIFEST) and not args.force:
        old = json.load(open(LIVE_MANIFEST))
        if old.get("run_time") == run_iso:
            print("already have this run; nothing to do (use --force to refetch)")
            return 0

    leads = list(range(1, args.leads + 1))
    cum = np.full((len(leads), len(IMD_LAT), len(IMD_LON)), np.nan, np.float32)
    rows, moved = [], 0
    for k, lead in enumerate(leads):
        raw, prov = fetch_tp(run_date, cyc, lead)
        moved += len(raw)
        field, m, me = crop_india(raw)
        ref = dt.datetime.strptime(m["reference_time"], "%Y-%m-%dT%H:%M:%SZ")
        end = dt.datetime.strptime(m["interval_end"], "%Y-%m-%dT%H:%M:%SZ")
        if m["significance_of_reference_time"] != 1 or m["type_of_data"] != 1:
            raise DataError(f"not a forecast product at lead {lead}")
        if not (ref < end):
            raise DataError(f"valid_time not after run_time at lead {lead}")
        if m["length_of_time_range"] != lead * 24:
            raise DataError(f"accumulation {m['length_of_time_range']}h != {lead*24}h")
        if ref.strftime("%Y%m%d") != f"{run_date:%Y%m%d}":
            raise DataError("GRIB reference date disagrees with the object key")
        cum[k] = field
        rows.append(dict(**prov, lead_days=lead, run_time=m["reference_time"],
                         valid_time=m["interval_end"],
                         valid_date=(end - dt.timedelta(days=1)).strftime("%Y-%m-%d"),
                         accum_hours=m["length_of_time_range"],
                         native_units=me["units"], stored_units="mm",
                         packing=me["packingType"], centre=me["centre"]))
        sys.stderr.write(f"  lead {lead:2d}/{len(leads)}  {moved/1e6:5.1f} MB\n")
        sys.stderr.flush()

    if not np.isfinite(cum).all():
        raise DataError("non-finite values in the live cube")

    # daily = cum[N] - cum[N-1]; never a sum of overlapping accumulations
    daily = np.diff(cum, axis=0, prepend=np.zeros_like(cum[:1]))
    valid_dates = [r["valid_date"] for r in rows]

    np.savez_compressed(LIVE_NPZ, daily_precip_mm=daily, cum_precip_mm=cum,
                        lead_days=np.array(leads, np.int16),
                        valid_date=np.array(valid_dates),
                        run_time=np.array([run_iso]),
                        lat=IMD_LAT, lon=IMD_LON,
                        version=np.array([VERSION]))
    json.dump(dict(version=VERSION, run_time=run_iso, cycle=cyc,
                   retrieved=dt.datetime.now(dt.timezone.utc)
                   .strftime("%Y-%m-%dT%H:%M:%SZ"),
                   n_leads=len(leads), valid_dates=valid_dates,
                   bytes_transferred=moved, records=rows),
              open(LIVE_MANIFEST, "w"), indent=1)
    print(f"OK  run {run_iso}  leads 1-{len(leads)}  valid {valid_dates[0]} .. "
          f"{valid_dates[-1]}  {moved/1e6:.1f} MB moved  "
          f"cube {os.path.getsize(LIVE_NPZ)/1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())

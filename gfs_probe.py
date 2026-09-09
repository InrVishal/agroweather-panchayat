"""Fetch single GFS APCP records from the NOAA Open Data S3 mirror by byte range."""
import hashlib, requests, numpy as np
import grib2_min as G

BUCKET = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
KARN = dict(lat=(11.5, 18.5), lon=(74.0, 78.75))


def key(run_date, cycle, fhr):
    return (f"gfs.{run_date}/{cycle:02d}/atmos/"
            f"gfs.t{cycle:02d}z.pgrb2.0p25.f{fhr:03d}")


def fetch_record(run_date, cycle, fhr, match):
    """Byte-range fetch of the one record whose .idx line contains `match`."""
    k = key(run_date, cycle, fhr)
    idx = requests.get(f"{BUCKET}/{k}.idx", timeout=60)
    if idx.status_code != 200:
        return None, None
    lines = idx.text.splitlines()
    hit = [i for i, l in enumerate(lines) if match in l]
    if not hit:
        return None, None
    i = hit[0]
    a = int(lines[i].split(":")[1])
    b = int(lines[i + 1].split(":")[1]) - 1 if i + 1 < len(lines) else ""
    r = requests.get(f"{BUCKET}/{k}", headers={"Range": f"bytes={a}-{b}"}, timeout=180)
    return r.content, dict(key=k, idx_line=lines[i], byte_start=a, byte_end=b,
                           sha256=hashlib.sha256(r.content).hexdigest(),
                           bytes=len(r.content))


def karnataka(raw):
    m = G.metadata(raw)
    v = G.values(raw).reshape(m["nj"], m["ni"])
    lat, lon = G.grid(m)
    ila = (lat >= KARN["lat"][0]) & (lat <= KARN["lat"][1])
    ilo = (lon >= KARN["lon"][0]) & (lon <= KARN["lon"][1])
    return v[np.ix_(ila, ilo)], lat[ila], lon[ilo], m


def cum_acc(run_date, cycle, day):
    """The `0-N day acc fcst` record: cumulative precipitation over N days."""
    return fetch_record(run_date, cycle, day * 24, f":APCP:surface:0-{day} day acc fcst:")

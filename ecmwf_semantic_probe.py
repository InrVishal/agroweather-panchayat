"""Tiny semantic pilot for ECMWF IFS open data (candidate higher-resolution forecast).

Run: py ecmwf_semantic_probe.py

NOT a bulk download. 3 run dates x 4 steps = 12 records (~10 MB), enough to answer only
one question: does this source expose genuine forecast-run semantics, in the same way the
GFS archive was made to prove it?

Acceptance test (identical in spirit to the GFS one):
  * run time must come from the GRIB record, not the filename or the index
  * leads within one run must be different fields
  * the same valid day seen from two different runs must differ
  * units, grid and accumulation semantics must be read from the record

The bucket rate-limits aggressively (HTTP 503 SlowDown), so requests are sequential with
exponential backoff. Nothing is parallelised.
"""
import datetime as dt
import hashlib
import json
import os
import time

import numpy as np
import requests

import grib2_min as G
import eccodes_setup as E

BUCKET = "https://ecmwf-forecasts.s3.amazonaws.com"
RUNS = ["20250705", "20250706", "20250707"]
STEPS = [24, 48, 72, 96]
OUT = "data/forecast_probe/ecmwf"

# Three real Karnataka gauge locations, spanning the rainfall gradient.
POINTS = [("Alur (H), Hassan", 12.9758, 76.0047),
          ("Western Ghats crest", 13.5000, 75.0000),
          ("Interior plateau", 15.0000, 77.5000)]

SESSION = requests.Session()
SESSION.headers["User-Agent"] = "SIH26074 forecast-source semantic probe (research)"


def get(url, **kw):
    """Sequential fetch with backoff. 503 SlowDown is a rate limit, not missing data."""
    for attempt in range(7):
        try:
            r = SESSION.get(url, timeout=180, **kw)
        except requests.RequestException as e:
            print(f"    transport error ({e.__class__.__name__}), retry {attempt}")
            time.sleep(min(5 * 2 ** attempt, 90))
            continue
        if r.status_code in (200, 206):
            return r
        if r.status_code in (429, 503):
            wait = min(5 * 2 ** attempt, 90)
            print(f"    HTTP {r.status_code} (rate limit), waiting {wait}s")
            time.sleep(wait)
            continue
        raise RuntimeError(f"HTTP {r.status_code} for {url}")
    raise RuntimeError(f"gave up after backoff: {url}")


def fetch_tp(run, step):
    base = f"{BUCKET}/{run}/00z/ifs/0p25/oper/{run}000000-{step}h-oper-fc"
    txt = get(base + ".index").text
    idx = [json.loads(l) for l in txt.splitlines() if l.strip()]
    tp = [x for x in idx if x.get("param") == "tp"]
    if len(tp) != 1:
        raise RuntimeError(f"{len(tp)} tp entries for {run} step {step}")
    e = tp[0]
    a, b = e["_offset"], e["_offset"] + e["_length"] - 1
    raw = get(base + ".grib2", headers={"Range": f"bytes={a}-{b}"}).content
    return raw, dict(index_entry=e, url=base + ".grib2", byte_start=a, byte_end=b,
                     sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))


def sample(raw, m=None):
    """Values via ecCodes (ECMWF uses CCSDS/AEC, template 5.42, which the hand-written
    reader does not implement). Metadata is parsed BOTH ways and compared, so the run
    time is confirmed by two independent parsers."""
    m = m or G.metadata(raw)
    vals, me = E.decode(raw)
    assert me["reference_time"][:8] == m["reference_time"][:10].replace("-", ""),         f"parser disagreement on run time: {me['reference_time']} vs {m['reference_time']}"
    m["ec_units"] = me["units"]
    m["ec_packing"] = me["packingType"]
    m["ec_shortName"] = me["shortName"]
    m["ec_stepType"] = me["stepType"]
    m["ec_step"] = me["step"]
    m["ec_centre"] = me["centre"]
    m["ec_dataType"] = me["dataType"]
    v = vals.reshape(m["nj"], m["ni"])
    lat, lon = G.grid(m)
    out = {}
    for name, la, lo in POINTS:
        i = int(np.abs(lat - la).argmin())
        j = int(np.abs(lon - (lo % 360)).argmin())
        out[name] = float(v[i, j])
    return out, v, lat, lon


def main():
    os.makedirs(OUT, exist_ok=True)
    store, prov = {}, []
    print("=" * 78)
    print("ECMWF IFS 0.25 deg open data — semantic probe")
    print("=" * 78)
    for run in RUNS:
        for step in STEPS:
            raw, p = fetch_tp(run, step)
            m = G.metadata(raw)
            open(f"{OUT}/tp_{run}_{step}h.grib2", "wb").write(raw)
            pts, v, lat, lon = sample(raw, m)
            store[(run, step)] = dict(meta=m, points=pts, field=v, lat=lat, lon=lon)
            prov.append(dict(source="ECMWF open data (AWS s3://ecmwf-forecasts)",
                             model="ECMWF IFS oper, 0.25 deg",
                             **p,
                             run_time=m["reference_time"],
                             forecast_time_hours=m["forecast_time"],
                             interval_end=m.get("interval_end"),
                             accum_hours=m.get("length_of_time_range"),
                             param_category=m["param_category"],
                             param_number=m["param_number"],
                             ni=m["ni"], nj=m["nj"], di=m["di"], dj=m["dj"],
                             drt=f"5.{m['drt_template']}",
                             units=m.get("ec_units"),
                             packing=m.get("ec_packing"),
                             step_type=m.get("ec_stepType"),
                             centre=m.get("ec_centre"),
                             data_type=m.get("ec_dataType"),
                             retrieval_date=dt.datetime.now(dt.timezone.utc)
                             .strftime("%Y-%m-%dT%H:%M:%SZ")))
            print(f"  run {run} step {step:3d}h  ref={m['reference_time']}  "
                  f"ecCodes ref={m['ec_units'] and m['ec_shortName']}"
                  f"[{m['ec_units']}] step={m['ec_step']} {m['ec_stepType']}  "
                  f"centre={m['ec_centre']} type={m['ec_dataType']}  "
                  f"pack={m['ec_packing']}  {p['bytes']/1e3:.0f} kB")
    json.dump(prov, open(f"{OUT}/probe_provenance.json", "w"), indent=1)

    m0 = store[(RUNS[0], STEPS[0])]["meta"]
    print(f"\nGRID (from GRIB section 3): {m0['ni']} x {m0['nj']}, "
          f"{m0['di']} x {m0['dj']} deg, lat {m0['lat1']}..{m0['lat2']}, "
          f"lon {m0['lon1']}..{m0['lon2']}")
    print(f"ACCUMULATION: template 4.{m0['pdt_template']}, "
          f"stat process {m0.get('statistical_process')}, "
          f"length {m0.get('length_of_time_range')} h from {m0['reference_time']}")

    print("\n--- cumulative tp at three real locations (native units) ---")
    print(f"{'run':>10} {'step':>5} " + "".join(f"{n[:18]:>20}" for n, _, _ in POINTS))
    for run in RUNS:
        for step in STEPS:
            p = store[(run, step)]["points"]
            print(f"{run:>10} {step:>5} " + "".join(f"{p[n]:>20.6f}" for n, _, _ in POINTS))

    print("\n--- ACCEPTANCE 1: leads within one run differ ---")
    ok1 = True
    for run in RUNS:
        f = [store[(run, s)]["field"] for s in STEPS]
        d = [float(np.abs(f[i + 1] - f[i]).mean()) for i in range(len(f) - 1)]
        ident = [np.array_equal(f[i + 1], f[i]) for i in range(len(f) - 1)]
        print(f"  run {run}: mean |step(k+1)-step(k)| = "
              f"{['%.6f' % x for x in d]}   any identical: {any(ident)}")
        ok1 &= not any(ident) and all(x > 0 for x in d)

    print("\n--- ACCEPTANCE 2: same valid time, different runs ---")
    ok2, rows = True, []
    for i, ra in enumerate(RUNS):
        for sa in STEPS:
            va = dt.datetime.strptime(ra, "%Y%m%d") + dt.timedelta(hours=sa)
            for rb in RUNS[i + 1:]:
                sb = int((va - dt.datetime.strptime(rb, "%Y%m%d")).total_seconds() // 3600)
                if sb not in STEPS:
                    continue
                A = store[(ra, sa)]["field"]
                B = store[(rb, sb)]["field"]
                dif = A - B
                pct = float(100 * (dif != 0).mean())
                rows.append((va, ra, sa, rb, sb, float(np.abs(dif).mean()), pct))
                ok2 &= pct > 0
    print(f"  {'valid time':>18} {'run A':>10} {'sA':>4} {'run B':>10} {'sB':>4} "
          f"{'mean|A-B|':>12} {'cells differ':>13}")
    for va, ra, sa, rb, sb, mae, pct in rows:
        print(f"  {va:%Y-%m-%d %H:%M}   {ra:>10} {sa:>4} {rb:>10} {sb:>4} "
              f"{mae:>12.6f} {pct:>12.2f}%")

    print("\n--- ACCEPTANCE 3: run time is in the record, not the path ---")
    ok3 = all(store[(r, s)]["meta"]["reference_time"][:10].replace("-", "") == r
              for r in RUNS for s in STEPS)
    print(f"  GRIB reference date equals path date on all {len(RUNS)*len(STEPS)} "
          f"records: {ok3}")
    ok4 = all(store[(r, s)]["meta"]["significance_of_reference_time"] == 1
              and store[(r, s)]["meta"]["type_of_data"] == 1
              for r in RUNS for s in STEPS)
    print(f"  significance=1 (start of forecast) and type_of_data=1 (forecast): {ok4}")

    verdict = ok1 and ok2 and ok3 and ok4
    print("\n" + "=" * 78)
    print("SOURCE STATUS: " + ("VERIFIED — READY FOR ERROR DECOMPOSITION" if verdict
                               else "REJECTED — FORECAST SEMANTICS NOT VERIFIED"))
    json.dump(dict(leads_differ=bool(ok1), vintages_differ=bool(ok2),
                   run_time_from_record=bool(ok3), forecast_flags=bool(ok4),
                   verdict=bool(verdict)),
              open(f"{OUT}/probe_verdict.json", "w"), indent=1)


if __name__ == "__main__":
    main()

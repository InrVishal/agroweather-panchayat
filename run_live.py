"""
End-to-end live pipeline.

    python run_live.py probe        # test the configured endpoint paths
    python run_live.py forecast     # live forecast -> GAT+MDN -> advisory
    python run_live.py validate     # score against AWS/ARG station observations
    python run_live.py selftest     # exercise everything offline, no key needed

Every run prints a DATA PROVENANCE LEDGER at the end showing exactly which
inputs were LIVE-API, CACHED-API, HISTORICAL, DERIVED or SYNTHETIC-FIXTURE.

Auth:
    export IMD_API_KEY=...      (or pass --api-key)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import os
import sys

import numpy as np

import fixtures
import imd_endpoints as EP
from advisory import AgrometAdvisoryMapper, HEAVY_RAIN_THRESHOLD_MM
from imd_gateway import IMDGatewayClient, IMDGatewayError
from model_live import load_artifacts
from pipeline import (LiveDownscaler, clean_forecast_records,
                      clean_station_records, print_validation,
                      validate_against_stations)
from provenance import Origin, Provenance, RunLedger


BANNER = "=" * 78


def header(title):
    print(f"\n{BANNER}\n{title}\n{BANNER}")


def make_client(args, ledger):
    return IMDGatewayClient(
        api_key=args.api_key or os.environ.get("IMD_API_KEY"),
        cache_dir=args.cache_dir, ttl_seconds=args.cache_ttl,
        offline=args.offline, ledger=ledger)


def _fetch(client, ledger, key, args, fixture_kw=None):
    """
    Fetch one endpoint, falling back to a labelled fixture only when the user
    explicitly allowed it. Returns (records, provenance).
    """
    try:
        recs, prov = client.fetch(key, force_refresh=args.refresh)
        ledger.record(prov, f"{key}: {len(recs)} record(s)")
        return recs, prov
    except IMDGatewayError as e:
        if not args.allow_fixtures:
            print(f"\n[FATAL] could not fetch {key}:\n{e}\n")
            print("Options:")
            print("  * fix the endpoint path/auth in imd_endpoints.py "
                  "(`python run_live.py probe` helps)")
            print("  * re-run with --allow-fixtures to exercise the pipeline "
                  "offline on clearly-labelled synthetic data")
            sys.exit(2)
        ledger.warn(f"{key}: live fetch failed ({type(e).__name__}); "
                    f"falling back to SYNTHETIC FIXTURE")
        recs = fixtures.load_fixture(key, **(fixture_kw or {}))
        prov = Provenance(Origin.FIXTURE, key, detail=f"{len(recs)} fixture records")
        ledger.record(prov, f"{key}: {len(recs)} SYNTHETIC record(s)")
        return recs, prov


# ---------------------------------------------------------------------------
def cmd_probe(args):
    ledger = RunLedger("probe")
    header("PROBING IMD API GATEWAY")
    client = make_client(args, ledger)
    ip = client.detect_public_ip()
    print(f"Base URL           : {client.base_url}")
    print(f"Auth style         : {EP.AUTH_STYLE}")
    print(f"API key present    : {'yes' if client.api_key else 'NO'}")
    print(f"This machine's IP  : {ip or 'lookup failed'}"
          f"   <- this is the IP that must be whitelisted")
    print(f"Paths verified?    : {EP.VERIFIED_AGAINST_OFFICIAL_DOCS}")
    print(f"Cache              : {client.cache.describe()}")

    if not client.api_key:
        print("\nNo API key set -- probing anyway to show what the gateway "
              "returns unauthenticated.")

    print("\nResults:")
    for r in client.probe():
        print(f"\n  {r['endpoint']}")
        print(f"    {r['url']}")
        print(f"    status: {r['status']}")
        if r["status"] == "OK":
            print(f"    records: {r['n_records']}")
            print(f"    envelope keys: {r['envelope']}")
            print(f"    record keys: {r['sample_keys']}")
            print("    -> copy these key names into field_map in imd_endpoints.py")
        else:
            for line in str(r.get("message", "")).splitlines():
                print(f"      {line}")
    ledger.report()


# ---------------------------------------------------------------------------
def run_core(args, ledger, need_stations):
    """Shared: load artifacts, fetch forecast (+stations), downscale."""
    header("1. HISTORICAL MODEL ARTIFACTS")
    try:
        z = load_artifacts(args.artifacts,
                           allow_untrained=args.assume_untrained_gat,
                           assumed_spread=args.assumed_spread)
    except (FileNotFoundError, ValueError) as e:
        print("\n[FATAL] " + str(e) + "\n")
        print("You have three ways forward:")
        print("  1. Retrain to produce a full-weight artifacts file:")
        print("       python train_model.py       "
              "(needs data/rainfall_1901_2017.csv)")
        print("  2. Demo now with a labelled bridge that keeps your REAL")
        print("     subdivision geography but substitutes train_model.py's GAT")
        print("     INITIALISATION values for the missing fitted ones:")
        print("       python run_live.py forecast --assume-untrained-gat")
        print("     Every affected number is tagged ASSUMED-PLACEHOLDER.")
        print("  3. Check the plumbing with no artifacts at all:")
        print("       python run_live.py selftest")
        sys.exit(2)

    untrained = "_untrained" in (z.files if hasattr(z, "files") else z)
    if untrained:
        print("  !! BRIDGE MODE: artifacts have no fitted weights "
              f"(missing {[str(x) for x in z['_missing_keys']]}).")
        print("  !! Real subdivision geography is used; GAT parameters are "
              "train_model.py's")
        print("  !! INITIALISATION values, and MDN spread is a placeholder. "
              "Both are")
        print("  !! tagged ASSUMED-PLACEHOLDER in every output line.")
        ledger.historical(
            "model_artifacts",
            f"real IMD geography: {len(z['subdivisions'])} subdivisions, "
            f"held-out MAE {float(z['test_mae']):.1f} mm vs baseline "
            f"{float(z['baseline_mae']):.1f} mm",
            detail="metrics and coordinates are genuine; fitted weights absent")
        print(f"  loaded {args.artifacts}")
        return _after_artifacts(args, ledger, need_stations, z)

    ledger.historical(
        "model_artifacts",
        f"trained model: {len(z['subdivisions'])} subdivisions, "
        f"held-out MAE {float(z['test_mae']):.1f} mm vs baseline "
        f"{float(z['baseline_mae']):.1f} mm",
        detail=f"feature={str(z['feature_name'][0])}, "
               f"target={str(z['target_name'][0])}, "
               f"train years {z['train_years'].min()}-{z['train_years'].max()}")
    print(f"  loaded {args.artifacts}")
    return _after_artifacts(args, ledger, need_stations, z)


def _after_artifacts(args, ledger, need_stations, z):
    header("2. FETCHING FROM IMD API GATEWAY")
    client = make_client(args, ledger)
    print(f"  cache: {client.cache.describe()}")

    fc_raw, fc_prov = _fetch(client, ledger, "district_rainfall_forecast", args)
    forecasts = clean_forecast_records(fc_raw, ledger)
    if not forecasts:
        print("\n[FATAL] no usable forecast records after normalisation.")
        print("        The response parsed but no record had "
              "district+lat+lon+rainfall.")
        print("        Fix field_map for district_rainfall_forecast in "
              "imd_endpoints.py")
        ledger.report()
        sys.exit(2)
    print(f"  usable district forecasts: {len(forecasts)}")

    stations = None
    st_prov = None
    if need_stations:
        st_raw, st_prov = _fetch(
            client, ledger, "aws_arg_stations", args,
            fixture_kw={"forecast_records": fc_raw})
        stations = clean_station_records(st_raw, ledger)
        if not stations:
            print("\n[FATAL] no usable AWS/ARG station records after "
                  "normalisation. Fix field_map for aws_arg_stations.")
            ledger.report()
            sys.exit(2)
        types = {}
        for s in stations:
            types[s["station_type"]] = types.get(s["station_type"], 0) + 1
        print(f"  usable station observations: {len(stations)}  {types}")

    header("3. DOWNSCALING  (GAT attention + MDN uncertainty)")
    ds = LiveDownscaler(z, ledger=ledger, k_neighbours=args.k)

    if stations is None:
        # predict at district centroids themselves
        coords = np.array([[f["lat"], f["lon"]] for f in forecasts])
        totals = np.array([f["total_mm"] for f in forecasts])
        ds.build_graph(coords, [f["district"] for f in forecasts])
        pred, attn = ds.attend(totals)
        pred = np.maximum(pred, 0.0)
        baseline = totals
        meta = {"nearest_district": [f["district"] for f in forecasts],
                "nearest_km": np.zeros(len(forecasts)),
                "daily_mm": [f["daily_mm"] for f in forecasts]}
        nodes = [{"name": f["district"], "district": f["district"]} for f in forecasts]
    else:
        pred, baseline, attn, meta = ds.predict_stations(forecasts, stations)
        nodes = [{"name": s["station_name"], "district": s["district"],
                  "obs": s["rainfall_mm"], "type": s["station_type"]}
                 for s in stations]

    ledger.derived("downscaled_rainfall",
                   f"point estimates at {len(pred)} node(s), "
                   f"mean {pred.mean():.1f} mm",
                   detail="GAT attention applied to the live forecast field")
    return z, client, forecasts, stations, ds, pred, baseline, attn, meta, nodes, \
        fc_prov, st_prov


# ---------------------------------------------------------------------------
def cmd_forecast(args):
    ledger = RunLedger("live forecast -> advisory")
    (z, client, forecasts, stations, ds, pred, baseline, attn, meta, nodes,
     fc_prov, st_prov) = run_core(args, ledger, need_stations=args.at_stations)

    mode = ds.attach_uncertainty(pred)

    # -- advisory style ----------------------------------------------------
    header("4. AGROMET ADVISORY STYLE")
    mapper = AgrometAdvisoryMapper()
    ag_raw, ag_prov = _fetch(client, ledger, "agromet_advisory", args)
    info = mapper.learn_style(ag_raw,
                              from_real_imd=ag_prov.origin.is_real_observation)
    print(f"  bulletins ingested : {info['bulletins_ingested']}")
    print(f"  style              : {info['style']}")
    print(f"  sections IMD uses  : {info['sections_found'] or '(none parsed)'}")
    print(f"  vocabulary         : {info['vocabulary_size']} words")
    if info["style"] == "IMD-CALIBRATED" and ag_prov.origin is not Origin.FIXTURE:
        ledger.record(ag_prov, "advisory style calibrated on REAL IMD bulletins",
                      echo=False)

    # -- output ------------------------------------------------------------
    header("5. PROBABILISTIC PREDICTION + ADVISORY")
    today = _dt.date.today()
    window = f"{today.isoformat()} to {(today + _dt.timedelta(days=5)).isoformat()} (5-day)"

    order = np.argsort(-pred)
    limit = min(args.top, len(pred))
    src = ("LIVE IMD forecast" if fc_prov.origin.is_live
           else "SYNTHETIC FIXTURE (not real)")
    attn_src = ("ASSUMED PLACEHOLDER (train_model.py init values, NOT fitted)"
                if ds.untrained else "HISTORICAL (1901-2017 fit)")
    unc_src = ("ASSUMED PLACEHOLDER" if ds.untrained and mode == "transferred"
               else mode.upper())
    prov_note = (f"rainfall input = {src}; "
                 f"attention weights = {attn_src}; "
                 f"uncertainty = {unc_src}")

    for rank, i in enumerate(order[:limit], 1):
        i = int(i)
        s = ds.mdn.summary(i, float(pred[i]))
        p_any = ds.mdn.exceedance(i, float(pred[i]), 0.1)
        p_heavy = ds.mdn.exceedance(i, float(pred[i]), HEAVY_RAIN_THRESHOLD_MM)

        print(f"\n### {rank}. {nodes[i]['name']}"
              + (f"   (district: {nodes[i]['district']})" if nodes[i].get("district") else ""))
        print(f"  raw district forecast (5-day total) : {baseline[i]:7.1f} mm   "
              f"[{'LIVE' if fc_prov.origin.is_live else 'FIXTURE'}]")
        print(f"  downscaled point estimate           : {pred[i]:7.1f} mm   [DERIVED]")
        print(f"  MDN mixture ({mode}):")
        for w, m, sd in s["components"]:
            print(f"      {w * 100:4.0f}% chance of ~{m:6.1f} mm  (+/- {sd:.1f} mm)")
        print(f"  p10 / p50 / p90                     : "
              f"{s['p10']:.1f} / {s['p50']:.1f} / {s['p90']:.1f} mm")
        print(f"  P(any rain) {p_any * 100:.0f}%   "
              f"P(>{HEAVY_RAIN_THRESHOLD_MM}mm heavy) {p_heavy * 100:.0f}%")
        if "obs" in nodes[i]:
            print(f"  ACTUAL station observation          : "
                  f"{nodes[i]['obs']:7.1f} mm   "
                  f"[{'LIVE' if st_prov and st_prov.origin.is_live else 'FIXTURE'}]")
        infl = ds.gat.top_influences(attn, i, top=3)
        if infl:
            print("  attention leaned on: "
                  + ", ".join(f"{n} ({w * 100:.0f}%)" for n, w in infl))

        adv = mapper.build(
            district=nodes[i].get("district") or nodes[i]["name"],
            station=(nodes[i]["name"] if stations is not None else None),
            expected_mm=s["p50"], low_mm=s["p10"], high_mm=s["p90"],
            p_any_rain=p_any, p_heavy=p_heavy, valid_window=window,
            provenance_note=prov_note, daily_mm=meta["daily_mm"][i])
        print()
        print(adv.render())
        if mapper.real_vocab:
            print(f"  [style check] {mapper.style_coverage(adv) * 100:.0f}% of "
                  f"advisory content words also appear in the real IMD bulletins")

    ledger.report()


# ---------------------------------------------------------------------------
def cmd_validate(args):
    ledger = RunLedger("station-level validation")
    (z, client, forecasts, stations, ds, pred, baseline, attn, meta, nodes,
     fc_prov, st_prov) = run_core(args, ledger, need_stations=True)

    obs = np.array([s["rainfall_mm"] for s in stations])
    is_fixture = (fc_prov.origin is Origin.FIXTURE
                  or (st_prov and st_prov.origin is Origin.FIXTURE))

    header("4. UNCERTAINTY CALIBRATION")
    mode = ds.attach_uncertainty(pred)
    print(f"  pass 1 uncertainty: {mode}")

    res = validate_against_stations(
        pred, baseline, obs, mdn=ds.mdn,
        station_names=[s["station_name"] for s in stations], is_fixture=is_fixture)
    print_validation(res)

    # -- refit uncertainty on the real residuals we just measured ----------
    if args.refit_uncertainty:
        header("5. REFITTING MDN ON OBSERVED STATION RESIDUALS")
        resid = pred - obs
        # Group residuals so each station's mixture is fit on a population of
        # comparable points rather than on its single value. Finer grouping is
        # more local but needs more stations per group; --group-by lets you
        # trade one against the other.
        keyfn = {"district": lambda s: s["district"],
                 "state": lambda s: (s.get("state") or s["district"]),
                 "all": lambda s: "_ALL_"}[args.group_by]
        groups = {}
        for i, s in enumerate(stations):
            groups.setdefault(keyfn(s), []).append(resid[i])
        grouped = [np.array(groups.get(keyfn(s), [])) for s in stations]
        print(f"  residual grouping: by {args.group_by} -> {len(groups)} group(s), "
              f"sizes {sorted((len(v) for v in groups.values()), reverse=True)}")
        n_before = len(ds.mdn.fitted)
        mode2 = ds.attach_uncertainty(pred, station_residuals=grouped)
        rep = ds.uncertainty_fit_report or {}
        print(f"  stations with a station-fitted mixture: "
              f"{len(ds.mdn.fitted) - n_before}")
        if rep.get("too_few"):
            print(f"  stations skipped (fewer than {rep['min_points']} residuals "
                  f"in their district group): {rep['too_few']}")
        print(f"  calibration now: {mode2}")
        if mode2 == "transferred":
            print("  -> refit did not happen; the numbers below are unchanged "
                  "from the pass above.")
        res2 = validate_against_stations(
            pred, baseline, obs, mdn=ds.mdn,
            station_names=[s["station_name"] for s in stations],
            is_fixture=is_fixture)
        print_validation(res2)
        print("\nNOTE: the refit above is IN-SAMPLE (fit and scored on the same")
        print("      residuals). It shows the mixture can represent the observed")
        print("      spread; it is NOT an out-of-sample uncertainty score. For")
        print("      that, refit on one date's stations and score on another's.")

    header("PER-STATION DETAIL")
    order = np.argsort(-np.abs(pred - obs))
    print(f"{'station':<28} {'district':<18} {'pred':>8} {'obs':>8} {'err':>8}")
    for i in order[:min(args.top, len(order))]:
        i = int(i)
        print(f"{stations[i]['station_name'][:27]:<28} "
              f"{str(stations[i]['district'])[:17]:<18} "
              f"{pred[i]:8.1f} {obs[i]:8.1f} {pred[i] - obs[i]:+8.1f}")

    ledger.report()


# ---------------------------------------------------------------------------
def cmd_selftest(args):
    """Exercise the whole chain offline. No key, no network, no artifacts needed."""
    header("SELF TEST  (offline, synthetic -- proves the plumbing only)")
    ok = True

    print("\n[1] normaliser vs messy government-style JSON")
    recs = fixtures.load_fixture("district_rainfall_forecast")
    fc = clean_forecast_records(recs)
    print(f"    parsed {len(fc)}/{len(recs)} district records "
          f"(strings, 'NIL' sentinels, mixed key case)")
    ok &= len(fc) == len(recs)

    print("\n[2] GeoGraphAttention: vectorised == inherited forward()")
    from model_live import GeoGraphAttention
    coords = np.array([[f["lat"], f["lon"]] for f in fc])
    g = GeoGraphAttention.build_from_coords(coords, k=3)
    g.set_params(np.array([1.0, 0.4, -0.2, 6.0]))
    g.self_check()
    print(f"    identical to 1e-9 on a {len(coords)}-node graph "
          f"({int(g.adj.sum() // 2)} edges)")

    print("\n[3] StationMDNHead: mixture, quantiles, exceedance")
    from model_live import StationMDNHead
    m = StationMDNHead(k=2)
    m.set_transferred_spread(0, sigma_mm=[8.0, 20.0], weights=[0.7, 0.3],
                             offsets=[0.0, 15.0])
    p50 = m.quantile(0, 40.0, 0.5)
    pe = m.exceedance(0, 40.0, 64.5)
    print(f"    p50={p50:.1f} mm, P(>64.5mm)={pe * 100:.0f}%, "
          f"p10={m.quantile(0, 40.0, 0.1):.1f}, p90={m.quantile(0, 40.0, 0.9):.1f}")
    ok &= m.quantile(0, 40.0, 0.1) < p50 < m.quantile(0, 40.0, 0.9)

    print("\n[4] advisory rules across the IMD rainfall categories")
    mapper = AgrometAdvisoryMapper()
    for mm, ph in [(0.0, 0.02), (8.0, 0.2), (30.0, 0.5), (95.0, 0.7)]:
        a = mapper.build("Testpur", mm, mm * 0.5, mm * 1.8, min(0.95, mm / 30), ph,
                         "test window", daily_mm=[mm / 5] * 5)
        print(f"    {mm:6.1f} mm -> {a.category:<20} conf={a.confidence:<9} "
              f"irrigation: {a.lines['Irrigation'][:44]}...")

    print("\n[5] advisory style learning from bulletin text")
    ag = fixtures.load_fixture("agromet_advisory")
    info = mapper.learn_style(ag)
    print(f"    sections parsed: {info['sections_found']}")
    ok &= len(info["sections_found"]) > 0

    print("\n[6] station validation metrics")
    st = clean_station_records(
        fixtures.load_fixture("aws_arg_stations", forecast_records=recs))
    z_fake = {
        "gat_params": np.array([1.0, 0.4, -0.2, 6.0]),
        "subdivisions": np.array(["x"]), "coords": np.zeros((1, 2)),
        "mdn_k": np.array([2]),
        "mdn_stds": np.array([[80.0, 200.0]]),
        "mdn_weights": np.array([[0.7, 0.3]]),
        "ridge_coef": np.array([300.0]), "ridge_intercept": np.array([1200.0]),
    }
    ds = LiveDownscaler(z_fake, k_neighbours=4)
    pred, base, attn, meta = ds.predict_stations(fc, st)
    ds.attach_uncertainty(pred)
    obs = np.array([s["rainfall_mm"] for s in st])
    res = validate_against_stations(pred, base, obs, mdn=ds.mdn, is_fixture=True)
    print_validation(res)

    print("\n[7] caching, offline replay and rate limiting")
    import io as _io, json as _json, shutil, tempfile, time as _time
    import urllib.request as _urlreq
    import imd_gateway as _gw
    tmp = tempfile.mkdtemp(prefix="imdcache_")
    real_urlopen = _urlreq.urlopen
    calls = {"n": 0}

    def fake_urlopen(req, timeout=None, context=None):
        # Stub the HTTP layer, NOT _raw_get, so throttling, JSON decoding,
        # auth-header assembly and cache writes all run for real.
        calls["n"] += 1
        payload = _json.dumps(fixtures.district_forecast_fixture()).encode()
        resp = _io.BytesIO(payload)
        resp.__enter__ = lambda: resp
        resp.__exit__ = lambda *a: False
        return resp

    try:
        _urlreq.urlopen = fake_urlopen

        c = IMDGatewayClient(api_key="STUB", cache_dir=tmp, ttl_seconds=60,
                             min_interval=0.0)
        r1, p1 = c.fetch("district_rainfall_forecast")
        n1 = calls["n"]
        r2, p2 = c.fetch("district_rainfall_forecast")          # should hit cache
        n2 = calls["n"]
        r3, p3 = c.fetch("district_rainfall_forecast", force_refresh=True)
        n3 = calls["n"]
        print(f"    call 1 (cold)     : {p1.origin.value:<12} HTTP requests = {n1}")
        print(f"    call 2 (warm)     : {p2.origin.value:<12} HTTP requests = {n2}"
              f"   <- cache spared a fetch")
        print(f"    call 3 (--refresh): {p3.origin.value:<12} HTTP requests = {n3}")
        ok &= (p1.origin is Origin.LIVE_API and p2.origin is Origin.CACHED_API
               and p3.origin is Origin.LIVE_API
               and (n1, n2, n3) == (1, 1, 2)
               and len(r1) == len(r2) == len(r3) == 10)

        # offline client reads the same cache dir with no key and no network
        c_off = IMDGatewayClient(api_key=None, cache_dir=tmp, ttl_seconds=60,
                                 offline=True)
        r4, p4 = c_off.fetch("district_rainfall_forecast")
        print(f"    offline replay    : {p4.origin.value} ({len(r4)} records, "
              f"no key, no network)")
        ok &= p4.origin is Origin.CACHED_API and len(r4) == len(r1)

        # expired TTL -> refetch rather than silently serving stale data
        c2 = IMDGatewayClient(api_key="STUB", cache_dir=tmp, ttl_seconds=0,
                              min_interval=0.0)
        _, p5 = c2.fetch("district_rainfall_forecast")
        print(f"    TTL expired       : {p5.origin.value} (HTTP requests = "
              f"{calls['n']})")
        ok &= p5.origin is Origin.LIVE_API

        # the rate limiter really does space out live calls
        c3 = IMDGatewayClient(api_key="STUB", cache_dir=tmp, ttl_seconds=0,
                              min_interval=0.4)
        t0 = _time.time()
        c3.fetch("district_rainfall_forecast")
        c3.fetch("district_rainfall_forecast")
        dt = _time.time() - t0
        print(f"    rate limiting     : 2 live calls took {dt:.2f}s "
              f"(min_interval=0.4s)")
        ok &= dt >= 0.35

        # a missing key must be refused before any HTTP request is made
        before = calls["n"]
        c4 = IMDGatewayClient(api_key=None, cache_dir=tempfile.mkdtemp(),
                              ttl_seconds=60)
        try:
            c4.fetch("district_rainfall_forecast")
            refused = False
        except _gw.AuthError:
            refused = True
        print(f"    no-key request    : refused={refused}, "
              f"HTTP requests made = {calls['n'] - before}")
        ok &= refused and calls["n"] == before
    finally:
        _urlreq.urlopen = real_urlopen
        shutil.rmtree(tmp, ignore_errors=True)


    print(f"\nSELF TEST {'PASSED' if ok else 'FAILED'} -- "
          f"all numbers above are synthetic.")
    return 0 if ok else 1


# ---------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(
        description="IMD live rainfall downscaling: GAT + MDN -> agromet advisory",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("mode", choices=["probe", "forecast", "validate", "selftest"])
    p.add_argument("--api-key", default=None, help="IMD gateway key (or $IMD_API_KEY)")
    p.add_argument("--artifacts", default="model_artifacts.npz")
    p.add_argument("--cache-dir", default="cache/imd")
    p.add_argument("--cache-ttl", type=int, default=6 * 3600,
                   help="seconds before a cached response is refetched")
    p.add_argument("--refresh", action="store_true", help="bypass cache this run")
    p.add_argument("--offline", action="store_true",
                   help="cache only, never touch the network")
    p.add_argument("--allow-fixtures", action="store_true",
                   help="fall back to SYNTHETIC data if the gateway is "
                        "unreachable (clearly labelled in all output)")
    p.add_argument("--at-stations", action="store_true",
                   help="forecast mode: predict at AWS/ARG station points "
                        "instead of district centroids")
    p.add_argument("--refit-uncertainty", action="store_true",
                   help="validate mode: refit the MDN on observed residuals")
    p.add_argument("--group-by", choices=["district", "state", "all"],
                   default="district",
                   help="validate mode: how to pool residuals for the MDN refit. "
                        "Finer is more local but needs more stations per group.")
    p.add_argument("--assume-untrained-gat", action="store_true",
                   help="run with an old-format model_artifacts.npz by "
                        "substituting train_model.py's GAT INITIALISATION "
                        "values for the missing fitted ones. Everything "
                        "affected is tagged ASSUMED-PLACEHOLDER.")
    p.add_argument("--assumed-spread", type=float, default=0.35,
                   help="bridge mode only: placeholder relative uncertainty "
                        "(default 0.35). Not derived from data.")
    p.add_argument("--k", type=int, default=5, help="graph neighbours per node")
    p.add_argument("--top", type=int, default=5, help="rows to print")
    args = p.parse_args()

    if not EP.VERIFIED_AGAINST_OFFICIAL_DOCS and args.mode != "selftest":
        print("\n" + "!" * 78)
        print("! imd_endpoints.py is still marked UNVERIFIED. The endpoint paths and")
        print("! field names in it are GUESSES and have not been checked against")
        print("! IMD's official API reference. Run `python run_live.py probe`, then")
        print("! correct imd_endpoints.py and set VERIFIED_AGAINST_OFFICIAL_DOCS.")
        print("!" * 78)

    return {"probe": cmd_probe, "forecast": cmd_forecast,
            "validate": cmd_validate, "selftest": cmd_selftest}[args.mode](args)


if __name__ == "__main__":
    sys.exit(main() or 0)

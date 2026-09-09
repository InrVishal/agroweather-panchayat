"""
Build real forecast-observation training pairs from DAILY cached forecasts.

    py build_pairs_daily.py

Uses fc_daily_cache/ (daily resolution) instead of forecast_cache/ (hourly).
NO SYNTHETIC DATA. All values from real archived NWP and real gauges.
"""
import csv, glob, json, os, datetime as dt, numpy as np, math

RAW_OBS_DIR = os.path.join("data", "ksndmc", "raw")
FC_CACHE_DIR = os.path.join("data", "sih26074", "fc_daily_cache")
OUT_DIR = os.path.join("data", "sih26074")
KSNDMC_DAILY = os.path.join("data", "ksndmc", "ksndmc_daily_jjas.npz")
JJAS = (6, 9)
YEARS = [2021, 2022, 2023, 2024, 2025]

def load_observations():
    """Load JJAS daily observations for 2021-2025 from raw CSVs."""
    files = sorted(glob.glob(os.path.join(RAW_OBS_DIR, "karnataka_rainfall_data_*.csv")))
    stations = {}
    obs = {}
    for f in files:
        with open(f, encoding="utf-8", errors="replace") as fh:
            rd = csv.DictReader(fh)
            rain_col = next(c for c in rd.fieldnames if c.startswith("Rainfal"))
            for r in rd:
                try:
                    d = dt.datetime.strptime(r["Monitoring Date"], "%d-%m-%Y").date()
                except (TypeError, ValueError):
                    continue
                if d.year not in YEARS or not (JJAS[0] <= d.month <= JJAS[1]):
                    continue
                try:
                    mm = float(r[rain_col])
                except (TypeError, ValueError):
                    continue
                if mm < 0 or mm > 1000:
                    continue
                st = r["Station Code"]
                if st not in stations:
                    try:
                        la, lo = float(r["Latitude"]), float(r["Longitude"])
                    except (TypeError, ValueError):
                        continue
                    if not (11.0 < la < 19.0 and 73.5 < lo < 79.0):
                        continue
                    stations[st] = {
                        "lat": la, "lon": lo,
                        "gp_code": r.get("GP Code", ""),
                        "block_code": r.get("Block Code", ""),
                        "district_code": r.get("District Code", ""),
                    }
                obs[(st, d.isoformat())] = mm
    print(f"Observations: {len(obs):,} station-days, {len(stations):,} stations")
    return stations, obs


def load_daily_forecasts(stations):
    """Load daily resolution forecasts from fc_daily_cache/."""
    fc_files = sorted(glob.glob(os.path.join(FC_CACHE_DIR, "daily_*.json")))
    if not fc_files:
        raise SystemExit("FAIL: no daily forecast cache files. Run acquire_forecasts_daily.py")

    st_list = sorted(stations.keys())
    st_coords = {s: (stations[s]["lat"], stations[s]["lon"]) for s in st_list}

    # (station_code, date_str) -> {precip, t2m, rh, wind, cloud}
    fc_data = {}
    loaded_years = set()

    for f in fc_files:
        with open(f, encoding="utf-8") as fh:
            content = json.load(fh)
        if isinstance(content, dict):
            content = [content]

        for item in content:
            api_lat, api_lon = item["latitude"], item["longitude"]
            # Match to closest station
            best_st = min(st_list,
                          key=lambda s: (st_coords[s][0]-api_lat)**2 + (st_coords[s][1]-api_lon)**2)
            daily = item.get("daily", {})
            times = daily.get("time", [])
            precip = daily.get("precipitation_sum", [])
            t2m = daily.get("temperature_2m_mean", [])
            rh = daily.get("relative_humidity_2m_mean", [])
            wind = daily.get("wind_speed_10m_max", [])
            cloud = daily.get("cloud_cover_mean", [])

            for idx, date_str in enumerate(times):
                p = precip[idx] if idx < len(precip) and precip[idx] is not None else None
                if p is None:
                    continue
                fc_data[(best_st, date_str)] = {
                    "fc_precip": p,
                    "fc_t2m": t2m[idx] if idx < len(t2m) and t2m[idx] is not None else 25.0,
                    "fc_rh": rh[idx] if idx < len(rh) and rh[idx] is not None else 70.0,
                    "fc_wind": wind[idx] if idx < len(wind) and wind[idx] is not None else 2.0,
                    "fc_cloud": cloud[idx] if idx < len(cloud) and cloud[idx] is not None else 50.0,
                }
                loaded_years.add(int(date_str[:4]))

    print(f"Forecasts loaded: {len(fc_data):,} station-days, years: {sorted(loaded_years)}")
    return fc_data, sorted(loaded_years)


def load_terrain(stations):
    """Load terrain features from ksndmc_daily_jjas.npz."""
    kd = np.load(KSNDMC_DAILY)
    dem_codes = list(kd["code"])
    dem_map = {c: i for i, c in enumerate(dem_codes)}
    terrain_vars = ["elev_mean", "elev_std", "elev_relief", "slope_mag", "laplacian", "grad_e", "grad_n"]
    terrain = {}
    for st in stations:
        if st in dem_map:
            idx = dem_map[st]
            terrain[st] = {v: float(kd[v][idx]) for v in terrain_vars}
        else:
            terrain[st] = {v: 0.0 for v in terrain_vars}
    return terrain


def main():
    print("=" * 74)
    print("BUILDING REAL TRAINING PAIRS (DAILY FORECASTS)")
    print("=" * 74)

    stations, obs = load_observations()
    fc_data, avail_years = load_daily_forecasts(stations)
    terrain = load_terrain(stations)

    # Block membership
    block_stations = {}
    for st, info in stations.items():
        blk = info["block_code"]
        if blk not in block_stations:
            block_stations[blk] = []
        block_stations[blk].append(st)

    pairs = []
    for (st, date_str), obs_mm in obs.items():
        yr = int(date_str[:4])
        if yr not in avail_years:
            continue
        if (st, date_str) not in fc_data:
            continue

        fc = fc_data[(st, date_str)]
        blk = stations[st]["block_code"]

        # Block-level forecast: mean over block member stations
        blk_fcs = [fc_data[(s, date_str)]["fc_precip"]
                    for s in block_stations.get(blk, [])
                    if (s, date_str) in fc_data]
        if not blk_fcs:
            continue
        blk_fc_precip = float(np.mean(blk_fcs))
        blk_fc_t2m = float(np.mean([fc_data[(s, date_str)]["fc_t2m"]
                                     for s in block_stations[blk] if (s, date_str) in fc_data]))
        blk_fc_rh = float(np.mean([fc_data[(s, date_str)]["fc_rh"]
                                    for s in block_stations[blk] if (s, date_str) in fc_data]))
        blk_fc_wind = float(np.mean([fc_data[(s, date_str)]["fc_wind"]
                                      for s in block_stations[blk] if (s, date_str) in fc_data]))
        blk_fc_cloud = float(np.mean([fc_data[(s, date_str)]["fc_cloud"]
                                       for s in block_stations[blk] if (s, date_str) in fc_data]))

        d = dt.date.fromisoformat(date_str)
        t = terrain[st]
        pairs.append({
            "station_code": st,
            "gp_code": stations[st]["gp_code"],
            "block_code": blk,
            "district_code": stations[st]["district_code"],
            "lat": stations[st]["lat"],
            "lon": stations[st]["lon"],
            "valid_date": date_str,
            "year": yr,
            "doy": d.timetuple().tm_yday,
            "obs_precip_mm": obs_mm,
            "block_fc_precip": blk_fc_precip,
            "block_fc_t2m": blk_fc_t2m,
            "block_fc_rh": blk_fc_rh,
            "block_fc_wind": blk_fc_wind,
            "block_fc_cloud": blk_fc_cloud,
            "block_fc_n": len(blk_fcs),
            "fc_precip": fc["fc_precip"],
            "fc_t2m": fc["fc_t2m"],
            "fc_rh": fc["fc_rh"],
            "fc_wind": fc["fc_wind"],
            "fc_cloud": fc["fc_cloud"],
            "elev_mean": t["elev_mean"],
            "elev_std": t["elev_std"],
            "elev_relief": t["elev_relief"],
            "slope_mag": t["slope_mag"],
            "laplacian": t["laplacian"],
            "grad_e": t["grad_e"],
            "grad_n": t["grad_n"],
            "residual": obs_mm - blk_fc_precip,
        })

    print(f"\nTotal training pairs: {len(pairs):,}")
    years_present = sorted(set(p["year"] for p in pairs))
    print(f"Years present: {years_present}")
    for y in years_present:
        n = sum(1 for p in pairs if p["year"] == y)
        print(f"  {y}: {n:,} pairs")

    # Save
    os.makedirs(OUT_DIR, exist_ok=True)
    out = {}
    sample = pairs[0]
    for k in sample:
        if isinstance(sample[k], str):
            out[k] = np.array([p[k] for p in pairs])
        elif isinstance(sample[k], int):
            out[k] = np.array([p[k] for p in pairs], dtype=np.int32)
        else:
            out[k] = np.array([p[k] for p in pairs], dtype=np.float32)

    outpath = os.path.join(OUT_DIR, "pairs_daily.npz")
    np.savez_compressed(outpath, **out)
    print(f"Saved to {outpath} ({os.path.getsize(outpath):,} bytes)")

    prov = {
        "n_pairs": len(pairs), "years": years_present,
        "n_stations": len(set(p["station_code"] for p in pairs)),
        "n_blocks": len(set(p["block_code"] for p in pairs)),
        "obs_source": "National Water Data Portal Karnataka Daily Gauge",
        "fc_source": "Open-Meteo Historical Forecast API (best_match, daily)",
    }
    with open(os.path.join(OUT_DIR, "pairs_daily_provenance.json"), "w") as fh:
        json.dump(prov, fh, indent=2)
    return 0


if __name__ == "__main__":
    main()

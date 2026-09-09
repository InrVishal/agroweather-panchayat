"""
Acquire real archived NWP forecast data from Open-Meteo Historical Forecast API
for Karnataka gauge stations across 2021-2025 JJAS seasons.

    py acquire_real_forecasts.py

Source: Open-Meteo Historical Forecast API (historical-forecast-api.open-meteo.com)
Model: best_match (archived GFS/IFS/ICON operational runs as issued)

NO SYNTHETIC OR SIMULATED FORECAST DATA IS CREATED.
All requests are batched and cached locally in data/sih26074/forecast_cache/.
"""
from __future__ import annotations

import csv
import glob
import json
import os
import time
import datetime as dt
import urllib.request
import urllib.parse
import numpy as np

CACHE_DIR = os.path.join("data", "sih26074", "forecast_cache")
OUT_DIR = os.path.join("data", "sih26074")
RAW_OBS_DIR = os.path.join("data", "ksndmc", "raw")

YEARS = [2021, 2022, 2023, 2024, 2025]
BATCH_SIZE = 50  # 50 locations per request
API_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"


def get_active_stations():
    """Find all unique stations with valid coordinates, GP and Block metadata."""
    files = sorted(glob.glob(os.path.join(RAW_OBS_DIR, "karnataka_rainfall_data_*.csv")))
    if not files:
        raise SystemExit("FAIL: no observation files found in " + RAW_OBS_DIR)
    
    stations = {}
    for f in files:
        with open(f, encoding="utf-8", errors="replace") as fh:
            rd = csv.DictReader(fh)
            for r in rd:
                st = r["Station Code"]
                if st in stations:
                    continue
                try:
                    la, lo = float(r["Latitude"]), float(r["Longitude"])
                except (TypeError, ValueError):
                    continue
                if not (11.0 < la < 19.0 and 73.5 < lo < 79.0):
                    continue
                stations[st] = {
                    "station_code": st,
                    "location_name": r.get("Location Name", ""),
                    "lat": la,
                    "lon": lo,
                    "gp_code": r.get("GP Code", ""),
                    "gp_name": r.get("GP Name", ""),
                    "block_code": r.get("Block Code", ""),
                    "block_name": r.get("Block", ""),
                    "district_code": r.get("District Code", ""),
                    "district_name": r.get("District", "")
                }
    print(f"Loaded {len(stations):,} valid gauge stations across Karnataka.")
    return stations


def fetch_batch_forecast(batch_stations, year, retries=3):
    """Fetch 1 JJAS season of hourly forecast data for a batch of stations."""
    start_date = f"{year}-06-01"
    end_date = f"{year}-09-30"
    
    lats = ",".join(f"{s['lat']:.5f}" for s in batch_stations)
    lons = ",".join(f"{s['lon']:.5f}" for s in batch_stations)
    
    params = {
        "latitude": lats,
        "longitude": lons,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "precipitation,temperature_2m,relative_humidity_2m,wind_speed_10m,cloud_cover",
        "models": "best_match"
    }
    
    query_str = urllib.parse.urlencode(params)
    full_url = f"{API_URL}?{query_str}"
    
    for attempt in range(retries):
        try:
            req = urllib.request.Request(full_url, headers={"User-Agent": "SIH26074-Research/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data
        except Exception as e:
            print(f"    Warning: fetch failed attempt {attempt+1}/{retries} for year {year}: {e}")
            time.sleep(2)
    raise RuntimeError(f"Failed to fetch forecast batch for year {year} after {retries} attempts.")


def main():
    os.makedirs(CACHE_DIR, exist_ok=True)
    os.makedirs(OUT_DIR, exist_ok=True)
    
    stations = get_active_stations()
    st_list = list(stations.values())
    st_codes = [s["station_code"] for s in st_list]
    
    # Save station metadata table
    with open(os.path.join(OUT_DIR, "stations_meta.json"), "w", encoding="utf-8") as fh:
        json.dump(stations, fh, indent=2)
    
    print("=" * 74)
    print("REAL ARCHIVED NWP FORECAST ACQUISITION (Open-Meteo Historical Forecast)")
    print("=" * 74)
    print(f"Stations: {len(st_list):,} | Years: {YEARS} | Season: JJAS (Jun 1 - Sep 30)")
    
    n_batches = (len(st_list) + BATCH_SIZE - 1) // BATCH_SIZE
    
    forecast_db = {}  # (station_code, year) -> hourly dict
    
    for y in YEARS:
        print(f"\nProcessing Year {y}...")
        for b_idx in range(n_batches):
            b_start = b_idx * BATCH_SIZE
            b_end = min(len(st_list), (b_idx + 1) * BATCH_SIZE)
            batch = st_list[b_start:b_end]
            
            cache_file = os.path.join(CACHE_DIR, f"batch_{y}_b{b_idx:03d}.json")
            if os.path.exists(cache_file):
                with open(cache_file, "r", encoding="utf-8") as fh:
                    batch_resp = json.load(fh)
            else:
                batch_resp = fetch_batch_forecast(batch, y)
                with open(cache_file, "w", encoding="utf-8") as fh:
                    json.dump(batch_resp, fh)
                time.sleep(0.2)  # courteous API spacing
            
            # Open-Meteo returns a list of dicts when multi-location is queried
            if isinstance(batch_resp, dict):
                batch_resp = [batch_resp]
            
            for st, res in zip(batch, batch_resp):
                forecast_db[(st["station_code"], y)] = res["hourly"]
            
            print(f"  Year {y} Batch {b_idx+1}/{n_batches} ({len(batch)} stations) complete.", end="\r")
        print()
    
    print(f"\nAcquisition complete! Total station-years fetched: {len(forecast_db):,}")
    
    # Verify dataset structure and coverage
    print("Verifying forecast dataset integrity...")
    sample_key = list(forecast_db.keys())[0]
    sample_hourly = forecast_db[sample_key]
    print(f"Sample station {sample_key[0]} year {sample_key[1]}:")
    print(f"  Hourly timesteps: {len(sample_hourly['time'])}")
    print(f"  Variables present: {list(sample_hourly.keys())}")
    
    # Save processed forecast dataset index
    prov = {
        "source": "Open-Meteo Historical Forecast API",
        "url": API_URL,
        "model": "best_match",
        "years": YEARS,
        "n_stations": len(st_list),
        "n_station_years": len(forecast_db),
        "variables": ["precipitation", "temperature_2m", "relative_humidity_2m", "wind_speed_10m", "cloud_cover"],
        "cache_dir": CACHE_DIR
    }
    with open(os.path.join(OUT_DIR, "forecast_provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(prov, fh, indent=2)
    
    print(f"Saved forecast provenance to {os.path.join(OUT_DIR, 'forecast_provenance.json')}")
    return 0


if __name__ == "__main__":
    main()

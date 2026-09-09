"""
Acquire DAILY archived NWP forecast from Open-Meteo Historical Forecast API.
Uses daily resolution (not hourly) to reduce API load by ~24x.

    py acquire_forecasts_daily.py

Resumable: skips already-cached batches. Handles 429 rate limits with backoff.
NO SYNTHETIC DATA IS GENERATED.
"""
import csv, glob, json, os, time, urllib.request, urllib.parse

CACHE_DIR = os.path.join("data", "sih26074", "fc_daily_cache")
RAW_OBS_DIR = os.path.join("data", "ksndmc", "raw")
API_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
YEARS = [2021, 2022, 2023, 2024, 2025]
BATCH_SIZE = 80  # larger batches ok at daily resolution


def get_stations():
    files = sorted(glob.glob(os.path.join(RAW_OBS_DIR, "karnataka_rainfall_data_*.csv")))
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
                    "station_code": st, "lat": la, "lon": lo,
                    "gp_code": r.get("GP Code", ""), "gp_name": r.get("GP Name", ""),
                    "block_code": r.get("Block Code", ""), "block_name": r.get("Block", ""),
                    "district_code": r.get("District Code", ""), "district_name": r.get("District", ""),
                }
    return stations


def fetch_batch(batch_stations, year, retries=5):
    start_date = f"{year}-06-01"
    end_date = f"{year}-09-30"
    lats = ",".join(f"{s['lat']:.4f}" for s in batch_stations)
    lons = ",".join(f"{s['lon']:.4f}" for s in batch_stations)
    params = {
        "latitude": lats, "longitude": lons,
        "start_date": start_date, "end_date": end_date,
        "daily": "precipitation_sum,temperature_2m_mean,relative_humidity_2m_mean,"
                 "wind_speed_10m_max,cloud_cover_mean",
        "models": "best_match", "timezone": "auto",
    }
    url = f"{API_URL}?{urllib.parse.urlencode(params)}"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SIH26074/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = min(2 ** (attempt + 2), 120)
                print(f"    Rate-limited (429). Waiting {wait}s...")
                time.sleep(wait)
            else:
                print(f"    HTTP {e.code} on attempt {attempt+1}")
                time.sleep(2)
        except Exception as e:
            print(f"    Error attempt {attempt+1}: {e}")
            time.sleep(2)
    raise RuntimeError(f"Failed batch for {year} after {retries} attempts")


def main():
    os.makedirs(CACHE_DIR, exist_ok=True)
    stations = get_stations()
    st_list = list(stations.values())
    n_batches = (len(st_list) + BATCH_SIZE - 1) // BATCH_SIZE

    print("=" * 74)
    print("DAILY FORECAST ACQUISITION (Open-Meteo Historical Forecast API)")
    print("=" * 74)
    print(f"Stations: {len(st_list)} | Years: {YEARS} | Batches/year: {n_batches}")

    total_fetched = 0
    total_cached = 0

    for y in YEARS:
        print(f"\n--- Year {y} ---")
        for b_idx in range(n_batches):
            cache_file = os.path.join(CACHE_DIR, f"daily_{y}_b{b_idx:03d}.json")
            if os.path.exists(cache_file) and os.path.getsize(cache_file) > 100:
                total_cached += 1
                continue
            b_start = b_idx * BATCH_SIZE
            b_end = min(len(st_list), (b_idx + 1) * BATCH_SIZE)
            batch = st_list[b_start:b_end]
            try:
                resp = fetch_batch(batch, y)
                with open(cache_file, "w", encoding="utf-8") as fh:
                    json.dump(resp, fh)
                total_fetched += 1
                print(f"  {y} batch {b_idx+1}/{n_batches} ({len(batch)} stations) OK")
                time.sleep(0.3)
            except RuntimeError as e:
                print(f"  FAILED: {e}")
                print(f"  Stopping year {y} to respect rate limits. Resumable.")
                break

    print(f"\nDone. Fetched: {total_fetched}, Already cached: {total_cached}")
    print(f"Total batches needed: {n_batches * len(YEARS)}")
    return 0


if __name__ == "__main__":
    main()

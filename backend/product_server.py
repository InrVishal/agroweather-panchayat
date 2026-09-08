"""AgroWeather Panchayat — hackathon product API.

Serves verified metadata and 0.25° ECMWF cell samples. Never invents
Panchayat-level rainfall. Unvalidated model outputs return pending_validation.

    py backend/product_server.py
    py backend/product_server.py --port 8765
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
STATIONS_PATH = ROOT / "data" / "sih26074" / "stations_meta.json"
ECMWF_LEAD1 = ROOT / "data" / "sih26074" / "ecmwf" / "jjas2025_cum_lead1.npz"
HETERO_PATH = ROOT / "analysis" / "heteroscedastic_baseline.json"
ECMWF_DEC_PATH = ROOT / "analysis" / "ECMWF_ERROR_DECOMPOSITION_2025.json"
NEXT_PATH = ROOT / "analysis" / "NEXT_RESEARCH_DIRECTION.json"
LIVE_NPZ = ROOT / "data" / "sih26074" / "ecmwf" / "live_latest.npz"
LIVE_MANIFEST = ROOT / "data" / "sih26074" / "ecmwf" / "live_manifest.json"

SAFE_CODE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SAFE_DATE = re.compile(r"^20\d{2}-\d{2}-\d{2}$")
SAFE_QUERY = re.compile(r"^[\w\s.'()-]{1,80}$", re.UNICODE)

_LOCK = threading.Lock()
_CATALOG = None
_CUBE = None
_LIVE = None


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_text(value, fallback=""):
    if value is None:
        return fallback
    text = str(value).strip()
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return text[:120]


def load_json(path, default=None):
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def build_catalog():
    raw = load_json(STATIONS_PATH, {})
    stations = []
    districts = {}
    for sid, rec in raw.items():
        if not isinstance(rec, dict):
            continue
        dist_code = clean_text(rec.get("district_code"))
        dist_name = clean_text(rec.get("district_name"))
        block_code = clean_text(rec.get("block_code"))
        block_name = clean_text(rec.get("block_name"))
        gp_code = clean_text(rec.get("gp_code"))
        gp_name = clean_text(rec.get("gp_name"))
        try:
            lat = float(rec.get("lat"))
            lon = float(rec.get("lon"))
        except (TypeError, ValueError):
            continue
        if not (11.0 <= lat <= 19.0 and 73.5 <= lon <= 79.0):
            continue
        station = {
            "station_code": clean_text(rec.get("station_code") or sid),
            "location_name": clean_text(rec.get("location_name")),
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "district_code": dist_code,
            "district_name": dist_name,
            "block_code": block_code,
            "block_name": block_name,
            "gp_code": gp_code,
            "gp_name": gp_name,
        }
        stations.append(station)
        d = districts.setdefault(dist_code, {
            "code": dist_code,
            "name": dist_name,
            "blocks": {},
        })
        b = d["blocks"].setdefault(block_code, {
            "code": block_code,
            "name": block_name,
            "panchayats": {},
        })
        p = b["panchayats"].setdefault(gp_code or gp_name, {
            "code": gp_code,
            "name": gp_name,
            "stations": [],
            "lat": lat,
            "lon": lon,
        })
        p["stations"].append(station["station_code"])
        n = len(p["stations"])
        p["lat"] = round(((p["lat"] * (n - 1)) + lat) / n, 4)
        p["lon"] = round(((p["lon"] * (n - 1)) + lon) / n, 4)

    dist_list = []
    for d in sorted(districts.values(), key=lambda x: x["name"]):
        blocks = []
        for b in sorted(d["blocks"].values(), key=lambda x: x["name"]):
            pans = []
            for p in sorted(b["panchayats"].values(), key=lambda x: x["name"]):
                pans.append({
                    "code": p["code"],
                    "name": p["name"],
                    "lat": p["lat"],
                    "lon": p["lon"],
                    "n_stations": len(p["stations"]),
                    "station_codes": p["stations"][:12],
                    "boundary": "pending_verified_gis",
                    "note": "Name attached to verified gauge topology. Not a polygon.",
                })
            blocks.append({
                "code": b["code"],
                "name": b["name"],
                "n_panchayats": len(pans),
                "panchayats": pans,
            })
        dist_list.append({
            "code": d["code"],
            "name": d["name"],
            "n_blocks": len(blocks),
            "blocks": blocks,
        })

    gauges = [{
        "station_code": s["station_code"],
        "name": s["location_name"],
        "lat": s["lat"],
        "lon": s["lon"],
        "district_code": s["district_code"],
        "district_name": s["district_name"],
        "block_code": s["block_code"],
        "block_name": s["block_name"],
        "gp_code": s["gp_code"],
        "gp_name": s["gp_name"],
    } for s in stations]

    return {
        "state": {
            "code": "KA",
            "name": "Karnataka",
            "source": "NWDP / KSNDMC station topology (stations_meta.json)",
            "n_districts": len(dist_list),
            "n_stations": len(stations),
        },
        "districts": dist_list,
        "gauges": gauges,
        "panchayat_gis": {
            "status": "pending_verified_gis",
            "held": False,
            "message": "No verified national Panchayat polygon dataset is held. Selectors use gauge-attached names only.",
        },
    }


def catalog():
    global _CATALOG
    with _LOCK:
        if _CATALOG is None:
            _CATALOG = build_catalog()
        return _CATALOG


def load_cube(lead=1):
    global _CUBE
    path = ROOT / "data" / "sih26074" / "ecmwf" / f"jjas2025_cum_lead{int(lead)}.npz"
    if lead == 1:
        with _LOCK:
            if _CUBE is None:
                import numpy as np
                if not ECMWF_LEAD1.exists():
                    return None
                z = np.load(ECMWF_LEAD1, allow_pickle=True)
                _CUBE = {
                    "precip": z["cum_precip_mm"],
                    "run_date": [str(x) for x in z["run_date"]],
                    "lat": z["lat"],
                    "lon": z["lon"],
                    "version": str(z["version"][0]) if getattr(z["version"], "shape", None) else str(z["version"]),
                    "note": str(z["note"][0]) if getattr(z["note"], "shape", None) else str(z["note"]),
                }
            return _CUBE
    if not path.exists():
        return None
    import numpy as np
    z = np.load(path, allow_pickle=True)
    return {
        "precip": z["cum_precip_mm"],
        "run_date": [str(x) for x in z["run_date"]],
        "lat": z["lat"],
        "lon": z["lon"],
        "version": str(z["version"][0]) if getattr(z["version"], "shape", None) else str(z["version"]),
        "note": str(z["note"][0]) if getattr(z["note"], "shape", None) else str(z["note"]),
    }


def load_live():
    """Latest operational ECMWF run, if acquire_ecmwf_live.py has fetched one.

    Returns None when absent — the product then serves the archive only and says so.
    A missing live cube is never filled with anything.
    """
    global _LIVE
    with _LOCK:
        if _LIVE is None:
            if not LIVE_NPZ.exists():
                return None
            import numpy as np
            z = np.load(LIVE_NPZ, allow_pickle=True)
            _LIVE = {
                "daily": z["daily_precip_mm"],
                "valid_date": [str(x) for x in z["valid_date"]],
                "lead_days": [int(x) for x in z["lead_days"]],
                "run_time": str(z["run_time"][0]),
                "lat": z["lat"],
                "lon": z["lon"],
            }
        return _LIVE


def sample_live(lat, lon, date):
    """Serve the latest run for a FUTURE valid date.

    Here `date` is the day the forecast is FOR, not the run date: with a live run the
    issue time is fixed and the lead follows from the target date. The lead actually used
    is reported back so the horizon is never hidden.
    """
    live = load_live()
    if live is None or date not in live["valid_date"]:
        return None
    k = live["valid_date"].index(date)
    yi, lat0 = nearest_index(live["lat"], lat)
    xi, lon0 = nearest_index(live["lon"], lon)
    import numpy as np
    val = live["daily"][k, yi, xi]
    if not np.isfinite(val):
        return {"status": "missing_grid_value", "lat": lat0, "lon": lon0}
    return {
        "status": "ok",
        "data_class": "verified_forecast_cell_live",
        "source": "ECMWF IFS 0.25° oper tp (latest operational run)",
        "forecast_run": live["run_time"],
        "valid_date": date,
        "lead_days": live["lead_days"][k],
        "lead_note": "Lead is determined by the target date against the latest run.",
        "resolution_deg": 0.25,
        "grid_lat": lat0,
        "grid_lon": lon0,
        "cell_bounds": {"south": lat0 - 0.125, "north": lat0 + 0.125,
                        "west": lon0 - 0.125, "east": lon0 + 0.125},
        "cell_precip_mm": round(float(val), 3),
        "units": "mm/day (daily difference of cumulative tp, m×1000)",
        "interpolation": "none — nearest verified grid point",
        "label": "0.25° forecast cell. NOT a Panchayat prediction.",
    }


def nearest_index(arr, value):
    import numpy as np
    i = int(np.abs(arr - float(value)).argmin())
    return i, float(arr[i])


def scientific_status():
    dec = load_json(ECMWF_DEC_PATH, {})
    het = load_json(HETERO_PATH, {})
    nxt = load_json(NEXT_PATH, {})
    decision = dec.get("decision", {})
    primary = dec.get("alignments", {}).get("shift_1_imd_convention", {}).get("leads", {}).get("1", {})
    b = het.get("results", {}).get("B_intensity", {})
    a = het.get("results", {}).get("A_constant", {})
    nll_gain = None
    if a and b and "nll" in a and "nll" in b:
        nll_gain = round(float(a["nll"]) - float(b["nll"]), 3)
    dist = nxt.get("distributional_result") or nxt.get("headline") or {}
    return {
        "forecast_semantics": {"status": "PASS", "detail": "ECMWF IFS and NOAA GFS GRIB semantics verified."},
        "information_value_0p25": {
            "status": "FAIL",
            "metric": "R_oos",
            "value_pct": decision.get("R_oos_pct"),
            "threshold_pct": decision.get("threshold_pct", 10.0),
            "detail": "Static 0.25° downscaling did not pass the information-value gate.",
        },
        "panchayat_model": {
            "status": "RESEARCH_NOT_VALIDATED",
            "detail": "No validated Panchayat-level predictive model is deployed.",
        },
        "distributional_pathway": {
            "status": "PROMISING_UNDER_VALIDATION",
            "held_out_nll_gain_nats": nll_gain or dist.get("nll_improvement_nats_per_obs"),
            "r2_point_pattern": dist.get("r2_of_sigma2_against_individual_w2", 0.0225),
            "spread_range_mm": [2.39, 21.64],
            "detail": "Within-cell spread scales with forecast intensity; point pattern remains poor.",
        },
        "panchayat_boundaries": {
            "status": "PENDING_VERIFIED_GIS",
            "held": False,
        },
        "ecmwf_lead1_skill": {
            "mae_mm_day": round(float(primary.get("mae", 8.045)), 3) if primary else 8.045,
            "rmse_mm_day": round(float(primary.get("rmse", 16.396)), 3) if primary else 16.396,
            "corr": round(float(primary.get("corr", 0.644)), 3) if primary else 0.644,
            "note": "Cell/gauge comparison. Not Panchayat skill.",
        },
        "mdn": {"status": "PLANNED_RESEARCH_COMPONENT", "deployed": False},
    }


def provenance():
    cube = load_cube(1)
    cat = catalog()
    dates = cube["run_date"] if cube else []
    live = load_live()
    # The selector offers archive run dates PLUS the live run's valid dates, so the UI can
    # ask for a future day. Live dates come last and are listed separately as well, so a
    # caller can always tell which is a verified back-archive and which is today's run.
    live_dates = live["valid_date"] if live else []
    all_dates = list(dates) + [d for d in live_dates if d not in dates]
    return {
        "live_forecast": ({
            "status": "available",
            "run_time": live["run_time"],
            "valid_first": live_dates[0],
            "valid_last": live_dates[-1],
            "n_lead_days": len(live_dates),
            "source": "ECMWF IFS 0.25° oper, latest published run",
            "semantics": "verified (same gates as the JJAS 2025 archive)",
            "label": "0.25° forecast cell. NOT a Panchayat prediction.",
        } if live else {
            "status": "not_fetched",
            "message": "No live run on disk. Run `py acquire_ecmwf_live.py`.",
        }),
        "forecast_source": {
            "name": "ECMWF IFS",
            "stream": "oper",
            "resolution": "0.25°",
            "cycle": "00 UTC",
            "variable": "tp (total precipitation)",
            "semantics": "verified",
            "archive": "s3://ecmwf-forecasts",
            "coverage": "JJAS 2025",
            "n_runs": len(dates),
            "run_dates": {"first": dates[0] if dates else None, "last": dates[-1] if dates else None},
            "run_date_list": all_dates,
            "archive_run_dates": dates,
            "live_valid_dates": live_dates,
            "version": cube["version"] if cube else None,
            "information_value": "FAIL (R_oos −2.94%)",
            "not_claimed": "Validated Panchayat-level forecast",
        },
        "gfs": {
            "name": "NOAA GFS 0.25°",
            "status": "verified_forecast_source",
            "information_value": "FAIL",
            "lead1_mae_mm_day": 8.379,
        },
        "observations": {
            "name": "Karnataka NWDP / KSNDMC rainfall gauges",
            "n_topology_stations": cat["state"]["n_stations"],
            "n_districts": cat["state"]["n_districts"],
            "suitability": "Point observations at gauge locations only. Not Panchayat ground truth.",
        },
        "terrain": {
            "name": "ETOPO 2022",
            "resolution": "30 arc-second",
            "source": "NOAA NCEI",
        },
        "historical_validation": {
            "name": "IMD 0.25° historical rainfall",
            "type": "gauge-derived / interpolated",
            "not": "Panchayat ground truth",
            "method": "Shepard IDW from gauges; many cells contain no gauge in a given year.",
        },
        "panchayat_gis": cat["panchayat_gis"],
    }


def sample_forecast(lat, lon, date, lead):
    cube = load_cube(lead)
    if cube is None:
        return {
            "status": "unavailable",
            "reason": f"ECMWF cube for lead {lead} is not present on disk.",
        }
    if date not in cube["run_date"]:
        live_hit = sample_live(lat, lon, date)
        if live_hit is not None:
            return live_hit
        live = load_live()
        out = {
            "status": "not_in_archive",
            "requested_date": date,
            "available_first": cube["run_date"][0],
            "available_last": cube["run_date"][-1],
            "n_runs": len(cube["run_date"]),
        }
        if live:
            out["live_forecast_available"] = {
                "run_time": live["run_time"],
                "first": live["valid_date"][0],
                "last": live["valid_date"][-1],
            }
        else:
            out["live_forecast_available"] = None
            out["hint"] = "Run `py acquire_ecmwf_live.py` to fetch the latest ECMWF run."
        return out
    ti = cube["run_date"].index(date)
    yi, lat0 = nearest_index(cube["lat"], lat)
    xi, lon0 = nearest_index(cube["lon"], lon)
    import numpy as np
    val = cube["precip"][ti, yi, xi]
    if not np.isfinite(val):
        return {"status": "missing_grid_value", "lat": lat0, "lon": lon0}
    mm = float(val)
    # Lead-1 cube is 24 h accumulation from run time; daily ≈ cumulative.
    return {
        "status": "ok",
        "data_class": "verified_forecast_cell",
        "source": "ECMWF IFS 0.25° oper tp",
        "forecast_run": f"{date}T00:00:00Z",
        "valid_time": f"{date}T00:00:00Z",
        "lead_days": int(lead),
        "resolution_deg": 0.25,
        "grid_lat": lat0,
        "grid_lon": lon0,
        "cell_bounds": {
            "south": lat0 - 0.125,
            "north": lat0 + 0.125,
            "west": lon0 - 0.125,
            "east": lon0 + 0.125,
        },
        "cell_precip_mm": round(mm, 3),
        "units": "mm cumulative tp from run time to this lead (m×1000)",
        "interpolation": "none — nearest verified grid point",
        "label": "0.25° forecast cell. NOT a Panchayat prediction.",
        "panchayat_prediction": {
            "status": "pending_validation",
            "message": "Panchayat-level forecast pending validated model deployment.",
        },
    }


def advisory_pending(reason="No validated Panchayat forecast is available."):
    cats = ["IRRIGATION", "SPRAYING", "SOWING", "FERTILIZER", "HARVEST", "HEAVY RAIN RISK"]
    return {
        "status": "pending_validation",
        "data_class": "not_issued",
        "message": "Advisory unavailable until validated forecast is available.",
        "reason": reason,
        "engine": {
            "structure": "forecast probability + rainfall threshold + crop rule → advisory",
            "connected": False,
        },
        "categories": [{
            "id": c,
            "status": "pending_validation",
            "text": "Advisory unavailable until validated forecast is available.",
        } for c in cats],
    }


def demo_scenario():
    cat = catalog()
    hassan = next((d for d in cat["districts"] if d["name"].upper() == "HASSAN"), cat["districts"][0])
    belur = next((b for b in hassan["blocks"] if b["name"].upper() == "BELUR"), hassan["blocks"][0])
    pan = next((p for p in belur["panchayats"] if "AREHALLI" in p["name"].upper()), belur["panchayats"][0])
    return {
        "data_class": "demonstration",
        "banner": "DEMONSTRATION SCENARIO — NOT A LIVE FORECAST",
        "disclaimer": "Numbers below illustrate the product workflow. They are not measurements and not operational forecasts.",
        "location": {
            "state": "Karnataka",
            "district": hassan["name"],
            "district_code": hassan["code"],
            "block": belur["name"],
            "block_code": belur["code"],
            "panchayat": pan["name"],
            "panchayat_code": pan["code"],
            "lat": pan["lat"],
            "lon": pan["lon"],
            "names_source": "verified gauge topology",
            "boundary": "pending_verified_gis",
        },
        "forecast": {
            "data_class": "demonstration",
            "expected_rainfall_mm": 18.4,
            "horizon": "Day +1 (illustration)",
            "label": "Illustration only — not a live forecast",
        },
        "uncertainty": {
            "data_class": "demonstration",
            "sigma_mm": 7.9,
            "interval_50_mm": [12.1, 24.7],
            "label": "Illustration of a predictive interval, not a validated distribution.",
        },
        "thresholds": {
            "data_class": "demonstration",
            "values": [
                {"label": "Rain > 10 mm", "probability": 0.72},
                {"label": "Rain > 25 mm", "probability": 0.31},
                {"label": "Rain > 50 mm", "probability": 0.06},
            ],
            "label": "Illustration only. Probability engine is not validated.",
        },
        "advisory": {
            "data_class": "demonstration",
            "banner": "DEMONSTRATION ADVISORY — NOT AN OPERATIONAL RECOMMENDATION",
            "categories": [
                {"id": "IRRIGATION", "text": "Hold irrigation if soils are already wet (illustration)."},
                {"id": "SPRAYING", "text": "Avoid spraying during the illustrated wet window."},
                {"id": "SOWING", "text": "Sowing window shown as watch — not a recommendation."},
                {"id": "FERTILIZER", "text": "Delay broadcast fertilizer until dry hours (illustration)."},
                {"id": "HARVEST", "text": "Protect harvested produce from illustrated rain risk."},
                {"id": "HEAVY RAIN RISK", "text": "Heavy-rain probability remains unvalidated — treat as UI demo."},
            ],
        },
    }


def find_location(district_code=None, block_code=None, panchayat_code=None):
    cat = catalog()
    out = {"state": cat["state"]}
    if district_code:
        d = next((x for x in cat["districts"] if x["code"] == district_code), None)
        if not d:
            return None
        out["district"] = {"code": d["code"], "name": d["name"]}
        if block_code:
            b = next((x for x in d["blocks"] if x["code"] == block_code), None)
            if not b:
                return None
            out["block"] = {"code": b["code"], "name": b["name"]}
            if panchayat_code:
                p = next((x for x in b["panchayats"] if x["code"] == panchayat_code or x["name"] == panchayat_code), None)
                if not p:
                    return None
                out["panchayat"] = p
    return out


def search_panchayats(q):
    qn = re.sub(r"\s+", " ", q).strip().lower()
    if len(qn) < 2:
        return []
    hits = []
    for d in catalog()["districts"]:
        for b in d["blocks"]:
            for p in b["panchayats"]:
                blob = f"{p['name']} {b['name']} {d['name']}".lower()
                if qn in blob:
                    hits.append({
                        "panchayat": p["name"],
                        "panchayat_code": p["code"],
                        "block": b["name"],
                        "block_code": b["code"],
                        "district": d["name"],
                        "district_code": d["code"],
                        "lat": p["lat"],
                        "lon": p["lon"],
                        "boundary": "pending_verified_gis",
                    })
                if len(hits) >= 25:
                    return hits
    return hits


def json_ok(handler, payload, code=200):
    body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def json_err(handler, message, code=400):
    json_ok(handler, {"status": "error", "message": message}, code)


class Handler(BaseHTTPRequestHandler):
    server_version = "AgroWeather/1.0"

    def log_message(self, fmt, *args):
        print(f"[{utc_now()}] {self.address_string()} {fmt % args}")

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        def q(name, default=None):
            vals = qs.get(name)
            return vals[0] if vals else default

        if path in ("/", "/product", "/product/"):
            return self._file(ROOT / "product" / "index.html")
        if path.startswith("/product/"):
            rel = path[len("/product/"):]
            if ".." in rel or rel.startswith("/"):
                return json_err(self, "invalid path", 400)
            return self._file(ROOT / "product" / rel)
        if path in ("/instrument", "/instrument/", "/legacy"):
            return self._file(ROOT / "index.html")
        if path.startswith("/docs/"):
            rel = path[len("/docs/"):]
            if ".." in rel:
                return json_err(self, "invalid path", 400)
            return self._file(ROOT / "docs" / rel)
        if path.startswith("/shots/"):
            rel = path[len("/shots/"):]
            if ".." in rel:
                return json_err(self, "invalid path", 400)
            return self._file(ROOT / "shots" / rel)

        # Platform health probe. Deliberately answered before the /api/ gate and before
        # anything touches the catalog, the cube or numpy: a health check that depends on
        # a 4 MB npz would report the service unhealthy during a slow cold start.
        if path in ("/health", "/healthz"):
            return json_ok(self, {"status": "ok", "service": "AgroWeather Panchayat",
                                  "time": utc_now()})

        if not path.startswith("/api/"):
            return json_err(self, "not found", 404)

        try:
            self._api(path, q)
        except Exception as exc:
            json_err(self, "internal error", 500)
            print("API error:", exc)

    def _api(self, path, q):
        if path == "/api/health":
            return json_ok(self, {
                "status": "ok",
                "service": "AgroWeather Panchayat",
                "mode": "research_prototype",
                "time": utc_now(),
            })
        if path == "/api/states":
            cat = catalog()
            return json_ok(self, {
                "status": "ok",
                "states": [{
                    "code": "IN",
                    "name": "India",
                    "children_available": ["KA"],
                    "note": "Verified administrative topology currently loaded for Karnataka only.",
                }, {
                    "code": cat["state"]["code"],
                    "name": cat["state"]["name"],
                    "n_districts": cat["state"]["n_districts"],
                    "n_stations": cat["state"]["n_stations"],
                    "source": cat["state"]["source"],
                }],
            })
        if path in ("/api/locations", "/api/districts"):
            cat = catalog()
            state = q("state", "KA")
            if state not in ("KA", "Karnataka", "karnataka"):
                return json_ok(self, {
                    "status": "pending_validation",
                    "message": "Verified district topology is currently available for Karnataka only.",
                })
            slim = [{
                "code": d["code"],
                "name": d["name"],
                "n_blocks": d["n_blocks"],
            } for d in cat["districts"]]
            return json_ok(self, {
                "status": "ok",
                "state": cat["state"],
                "districts": slim,
                "panchayat_gis": cat["panchayat_gis"],
            })
        if path == "/api/blocks":
            code = q("district") or q("district_code")
            if not code or not SAFE_CODE.match(code):
                return json_err(self, "district_code required")
            d = next((x for x in catalog()["districts"] if x["code"] == code), None)
            if not d:
                return json_err(self, "district not found", 404)
            return json_ok(self, {
                "status": "ok",
                "district": {"code": d["code"], "name": d["name"]},
                "blocks": [{"code": b["code"], "name": b["name"], "n_panchayats": b["n_panchayats"]} for b in d["blocks"]],
            })
        if path == "/api/panchayats":
            dcode = q("district") or q("district_code")
            bcode = q("block") or q("block_code")
            if not dcode or not bcode or not SAFE_CODE.match(dcode) or not SAFE_CODE.match(bcode):
                return json_err(self, "district_code and block_code required")
            d = next((x for x in catalog()["districts"] if x["code"] == dcode), None)
            if not d:
                return json_err(self, "district not found", 404)
            b = next((x for x in d["blocks"] if x["code"] == bcode), None)
            if not b:
                return json_err(self, "block not found", 404)
            return json_ok(self, {
                "status": "ok",
                "district": {"code": d["code"], "name": d["name"]},
                "block": {"code": b["code"], "name": b["name"]},
                "panchayats": b["panchayats"],
                "gis": catalog()["panchayat_gis"],
            })
        if path == "/api/gauges":
            dcode = q("district") or q("district_code")
            gauges = catalog()["gauges"]
            if dcode:
                if not SAFE_CODE.match(dcode):
                    return json_err(self, "invalid district_code")
                gauges = [g for g in gauges if g["district_code"] == dcode]
            return json_ok(self, {
                "status": "ok",
                "n": len(gauges),
                "source": "Verified NWDP/KSNDMC station coordinates",
                "gauges": gauges,
            })
        if path == "/api/search":
            query = q("q", "")
            if not SAFE_QUERY.match(query or ""):
                return json_err(self, "invalid search query")
            return json_ok(self, {
                "status": "ok",
                "q": query,
                "results": search_panchayats(query),
                "gis_note": "Matches gauge-attached Panchayat names. Polygons are not held.",
            })
        if path == "/api/forecast":
            mode = (q("mode") or "real").lower()
            if mode == "demo":
                return json_ok(self, {
                    "status": "ok",
                    **demo_scenario(),
                    "note": "Use /api/demo/scenario for the full demonstration payload.",
                })
            try:
                lat = float(q("lat"))
                lon = float(q("lon"))
            except (TypeError, ValueError):
                return json_err(self, "lat and lon required as numbers")
            if not (6.0 <= lat <= 38.0 and 66.0 <= lon <= 100.0):
                return json_err(self, "coordinates outside the verified India domain")
            date = q("date")
            cube = load_cube(1)
            if not date:
                live = load_live()
                if live:
                    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                    date = today if today in live["valid_date"] else live["valid_date"][0]
                elif cube:
                    date = cube["run_date"][-1]
            if not date or not SAFE_DATE.match(date):
                return json_err(self, "date required as YYYY-MM-DD")
            try:
                lead = int(q("lead") or "1")
            except ValueError:
                return json_err(self, "invalid lead")
            if lead < 1 or lead > 7:
                return json_err(self, "lead must be 1–7")
            cell = sample_forecast(lat, lon, date, lead)
            loc = find_location(q("district_code"), q("block_code"), q("panchayat_code"))
            return json_ok(self, {
                "status": cell.get("status", "ok"),
                "data_class": "verified_forecast_cell" if cell.get("status") == "ok" else cell.get("status"),
                "location": loc,
                "cell_forecast": cell,
                "panchayat_prediction": {
                    "status": "pending_validation",
                    "message": "Panchayat-level forecast pending validated model deployment.",
                },
                "uncertainty": {
                    "status": "pending_validation",
                    "message": "Predictive uncertainty pending validated distributional model.",
                },
                "thresholds": {
                    "status": "pending_validation",
                    "labels": ["Rain > 10 mm", "Rain > 25 mm", "Rain > 50 mm"],
                    "message": "Probability calculation pending validated distributional model.",
                },
            })
        if path == "/api/advisory":
            mode = (q("mode") or "real").lower()
            if mode == "demo":
                sc = demo_scenario()
                return json_ok(self, {"status": "ok", **sc["advisory"], "location": sc["location"]})
            return json_ok(self, advisory_pending())
        if path == "/api/provenance":
            return json_ok(self, {"status": "ok", "generated": utc_now(), **provenance()})
        if path in ("/api/status", "/api/validation"):
            return json_ok(self, {"status": "ok", "generated": utc_now(), "validation": scientific_status()})
        if path == "/api/demo/scenario":
            return json_ok(self, {"status": "ok", **demo_scenario()})
        if path == "/api/architecture":
            return json_ok(self, {
                "status": "ok",
                "deployed": [
                    "REAL OBSERVATIONS", "OPERATIONAL FORECAST", "TERRAIN",
                    "DATA QC", "TEMPORAL ALIGNMENT", "SPATIAL ALIGNMENT",
                    "FORECAST BASELINE",
                ],
                "research_connected_ui": [
                    "DISTRIBUTIONAL MODEL", "PREDICTIVE DISTRIBUTION",
                    "THRESHOLD PROBABILITIES", "AGRO-METEOROLOGICAL ADVISORY",
                    "PANCHAYAT GIS APPLICATION",
                ],
                "research_roadmap": [
                    "Higher-resolution NWP", "Information-value validation",
                    "Difference-aware GAT", "MDN",
                    "Panchayat-level predictive distribution",
                ],
                "roadmap_label": "RESEARCH ROADMAP — NOT YET DEPLOYED",
            })
        return json_err(self, "not found", 404)

    def _file(self, path: Path):
        if not path.exists() or not path.is_file():
            return json_err(self, "not found", 404)
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".svg":
            ctype = "image/svg+xml"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    parser = argparse.ArgumentParser()
    # Deployment defaults come from the environment; an explicit flag still wins, so
    # `py backend/product_server.py` locally behaves exactly as before unless HOST/PORT
    # are set. Render supplies PORT and requires binding 0.0.0.0.
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    args = parser.parse_args()
    if os.environ.get("PORT") and not os.environ.get("HOST"):
        args.host = "0.0.0.0"        # a platform-assigned port implies a public bind
    os.chdir(ROOT)
    catalog()
    load_cube(1)
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"AgroWeather Panchayat  http://{args.host}:{args.port}/")
    print("Scientific instrument   http://{0}:{1}/instrument".format(args.host, args.port))
    print("API health              http://{0}:{1}/api/health".format(args.host, args.port))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()

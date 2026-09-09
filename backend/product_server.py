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
GIS_DIR = ROOT / "data" / "gis"
INDIA_INDEX = GIS_DIR / "india_index.json"
STATES_GEO = GIS_DIR / "states_simplified.geojson"
DISTRICT_GEO_DIR = GIS_DIR / "districts"
BLOCK_GEO_DIR = GIS_DIR / "blocks"

SAFE_CODE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SAFE_DATE = re.compile(r"^20\d{2}-\d{2}-\d{2}$")
SAFE_QUERY = re.compile(r"^[\w\s.'()-]{1,80}$", re.UNICODE)

_LOCK = threading.Lock()
_CATALOG = None
_CUBE = None
_LIVE = None
_INDIA = None


def load_dotenv(path=None):
    """Load KEY=VALUE lines from a local .env into os.environ.

    Stdlib only, and the real environment always wins, so a deployment that sets
    GOOGLE_MAPS_API_KEY properly is never overridden by a stray local file. The file is
    gitignored; nothing here ever logs a value.
    """
    path = path or (ROOT / ".env")
    try:
        if not path.exists():
            return 0
        n = 0
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v
                n += 1
        return n
    except OSError:
        return 0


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


def india_gis():
    """National ADM1/ADM2 index (names, codes, bboxes, centroids — no geometry).

    ~106 KB, so it is cheap to hold. Polygons live in separate per-state files that are
    only read when a client actually asks for them, which is what keeps the initial page
    load small. Returns a present=False shell when the index has not been prepared; every
    caller must then degrade to Karnataka-only behaviour rather than invent a topology.
    """
    global _INDIA
    with _LOCK:
        if _INDIA is None:
            raw = load_json(INDIA_INDEX)
            if not raw:
                _INDIA = {"present": False, "states": [], "by_code": {}}
            else:
                states = raw.get("states", [])
                _INDIA = {
                    "present": True,
                    "source": raw.get("source", {}),
                    "derived": raw.get("derived", {}),
                    "states": states,
                    "by_code": {s["code"]: s for s in states},
                }
        return _INDIA


# Karnataka is the one state whose gauge topology is verified down to block and
# Panchayat-name level, so its ADM1 code is mapped onto the existing "KA" catalogue
# rather than being served from the GIS index.
KA_GIS_CODE = "KARNATAKA"
KA_ALIASES = ("KA", "KARNATAKA", "Karnataka", "karnataka")


# Karnataka renamed 11 districts with effect from 1 November 2014 (and created
# Vijayanagara out of Ballari in 2021). The KSNDMC gauge catalogue uses the current
# names; the geoBoundaries ADM2/ADM4 vintage still carries the pre-2014 anglicised ones.
# This is a documented historical rename, not a guess, so the mapping is written out
# explicitly rather than inferred by fuzzy string matching -- an approximate matcher
# would silently mis-join districts that merely look similar.
#   current gauge name -> name as it appears in the boundary dataset
DISTRICT_ALIASES = {
    "ballari": "Bellary",
    "belagavi": "Belgaum",
    "bengaluru urban": "Bangalore",
    "bengaluru rural": "Bangalore Rural",
    "chamrajnagar": "Chamarajanagar",
    "chikkamagaluru": "Chikmagalur",
    "davangere": "Davanagere",
    "kalaburagi": "Gulbarga",
    "mysuru": "Mysore",
    "shivamogga": "Shimoga",
    "tumakuru": "Tumkur",
    "vijayapura": "Bijapur",
    # Vijayanagara (created 2021 from Ballari) has NO counterpart in this boundary
    # vintage. It is deliberately absent: there is no polygon to join it to.
}


def gis_district_name(name):
    """The boundary-dataset spelling for a gauge-catalogue district name, or None."""
    if not name:
        return None
    return DISTRICT_ALIASES.get(str(name).strip().lower())


def is_karnataka(code):
    return bool(code) and str(code).strip().upper() in {a.upper() for a in KA_ALIASES}


def maps_config():
    """Google Maps availability, read from the environment at request time.

    HONEST NOTE ON SECRECY: a Google Maps *JavaScript* API key is not a secret that can be
    kept server-side — the browser must send it to Google, so any working key is visible
    to any user of the page. What this code guarantees is the part that is actually in our
    control: the key is never written into source, never committed, and never logged. It
    is supplied only as the GOOGLE_MAPS_API_KEY environment variable and must be locked
    down at Google's end with an HTTP-referrer restriction plus a Maps-JS-only API
    restriction. With no key set the endpoint reports unavailable and the UI stays on
    Leaflet, which needs no credential at all.
    """
    key = (os.environ.get("GOOGLE_MAPS_API_KEY") or "").strip()
    return {
        "provider": "google" if key else "leaflet",
        "google_maps": {
            "available": bool(key),
            # The key is deliberately NOT returned here. The browser still needs it to
            # load the Maps JS API, but it is injected into the page's loader <script>
            # at serve time instead, so it never travels through a JSON API response.
            "delivery": "server-injected script tag in index.html",
            "env_var": "GOOGLE_MAPS_API_KEY",
            "restriction_required": "HTTP referrer + Maps JavaScript API only",
            "role": "base map only - roads, labels, imagery, terrain",
            "not_authoritative_for": [
                "administrative boundaries", "Panchayat boundaries", "block boundaries",
                "district boundaries", "jurisdiction", "rainfall observations",
                "weather station locations",
            ],
        },
        "fallback": {
            "provider": "leaflet",
            "basemap": "Esri World Topographic / Esri World Imagery (keyless)",
            "always_available": True,
        },
    }


def state_capability(state_code=None):
    """What this product can actually do for a given State/UT.

    FOUR COVERAGES, DELIBERATELY NOT COLLAPSED. Conflating them is the single easiest
    way to overclaim in this project, so they are separate fields everywhere:

      geographic   -- do we hold a verified administrative boundary?      36/36 states
      forecast     -- does the ECMWF 0.25 deg grid reach here?            all of India
      observation  -- do we hold a real gauge network here?               Karnataka only
      model        -- is a Panchayat-level model VALIDATED here?          nowhere

    A state having a boundary and a forecast says nothing about whether a model has been
    validated for it. The Karnataka GAT+MDN experiment was trained and evaluated on
    Karnataka stations alone; it is not transferable evidence for any other state, and it
    did not pass the pre-registered information-value gate even in Karnataka.
    """
    gis = india_gis()
    cat = catalog()

    def one(code, name):
        ka = is_karnataka(code) or code == KA_GIS_CODE
        rec = gis["by_code"].get(code, {})
        n_blocks = rec.get("n_blocks") or 0
        has_blocks = bool(n_blocks and (BLOCK_GEO_DIR / (code + ".geojson")).exists())
        return {
            "state": name,
            "state_code": "KA" if ka else code,
            "geographic": {
                "available": True,
                "levels": {
                    "state": "verified_open_gis",
                    "district": "verified_open_gis",
                    # Block polygons now exist nationally (ADM4). Karnataka additionally
                    # has verified block NAMES from the gauge topology. Panchayat has
                    # neither polygon nor national name source anywhere.
                    "block": ("verified_open_gis" if has_blocks else "pending_verified_gis"),
                    "panchayat": ("verified_names_no_polygon" if ka else "pending_verified_data"),
                },
                "n_districts": rec.get("n_districts") or 0,
                "n_blocks": n_blocks,
                "source": "geoBoundaries gbOpen 9469f09 "
                          "(ADM1 CC BY 2.5 IN, ADM2/ADM4 ODbL 1.0)",
                "note": "Openly licensed third-party data. NOT Survey of India.",
            },
            "forecast": {
                "available": True,
                "source": "ECMWF IFS 0.25 deg oper tp",
                "resolution_deg": 0.25,
                "coverage": "national (6.5-38.5N, 66.5-100E)",
                "status": "verified_semantics",
            },
            "observation": {
                "available": bool(ka),
                "source": (cat["state"]["source"] if ka else None),
                "n_stations": (cat["state"]["n_stations"] if ka else 0),
                "values_served": False,
                "status": ("verified_network_locations_only" if ka
                           else "no_verified_network_held"),
                "note": ("Station locations and topology verified; no observation values "
                         "are served by this prototype."
                         if ka else
                         "No verified observation network is held for this state."),
            },
            "model": {
                "available": bool(ka),
                "status": ("RESEARCH_NOT_VALIDATED_FOR_OPERATIONAL_PANCHAYAT_USE" if ka
                           else "DATA_AND_MODEL_VALIDATION_REQUIRED"),
                "trained_on": ("Karnataka NWDP/KSNDMC stations, JJAS 2025" if ka else None),
                "transferable": False,
                "note": ("A research GAT+MDN experiment exists for Karnataka. It did not "
                         "pass the pre-registered information-value gate (R_oos +0.62% "
                         "against a 10% threshold) and is not deployed."
                         if ka else
                         "No model has been trained or validated for this state. The "
                         "Karnataka experiment is not transferable evidence here."),
            },
            "distribution": {
                "available": False,
                "status": "pending_validation",
                "note": "No validated Panchayat-level distributional model anywhere.",
            },
        }

    if state_code:
        code = KA_GIS_CODE if is_karnataka(state_code) else state_code.upper()
        s = gis["by_code"].get(code)
        if not s:
            return {"status": "unknown_state",
                    "message": f"No verified geography held for state code {state_code!r}."}
        return {"capability": one(s["code"], s["name"])}

    return {
        "summary": {
            "geographic_coverage": {"states": len(gis["states"]),
                                    "districts": sum(x.get("n_districts") or 0
                                                     for x in gis["states"]),
                                    "blocks": sum(x.get("n_blocks") or 0
                                                  for x in gis["states"]),
                                    "panchayats": 0},
            "forecast_coverage": "all states (ECMWF 0.25 deg)",
            "observation_coverage": {"states": ["Karnataka"],
                                     "n_stations": cat["state"]["n_stations"]},
            "model_validation_coverage": {"states": [],
                                          "note": "No state has a validated "
                                                  "Panchayat-level model."},
        },
        "states": [one(s["code"], s["name"]) for s in gis["states"]],
    }


def distribution_state():
    """The Panchayat-level predictive DISTRIBUTION, as a structured contract.

    This is the one place in the product that would carry a probabilistic Panchayat
    forecast, and no such forecast exists: the 0.25 deg information-value gate failed
    (R_oos negative), and the GAT+MDN work is a research experiment whose NLL/CRPS/PIT
    numbers are model-EVALUATION statistics, not forecasts for a place and a date.

    So every field is None and the status is pending_validation. The schema is fixed now
    so that a validated model can later fill it in without the UI being redesigned:
    switching `status` to "validated" and supplying the numbers is the whole change.

    An ECMWF 0.25 deg deterministic cell value is NOT a substitute for any of these. It
    is a cell mean over ~745 km^2; reading a Panchayat expectation or a threshold
    probability off it -- via a Gaussian assumption or any other closed form -- would be
    inventing the very quantity this project has not yet been able to validate.
    """
    return {
        "status": "pending_validation",
        "model_status": "research_not_deployed",
        "expected_rainfall_mm": None,
        "predictive_uncertainty_mm": None,
        "probability_rain_gt_10": None,
        "probability_rain_gt_25": None,
        "probability_rain_gt_50": None,
        "thresholds_mm": [10, 25, 50],
        "units": {"expected_rainfall_mm": "mm/day",
                  "predictive_uncertainty_mm": "mm/day (predictive standard deviation)",
                  "probability_rain_gt_*": "probability in [0, 1]"},
        "message": "Probability calculation pending validated distributional model.",
        "pending_reason": (
            "No validated Panchayat-level distributional model is deployed. The available "
            "ECMWF 0.25° forecast is deterministic and cell-scale, and is not "
            "reinterpreted as a Panchayat predictive distribution."
        ),
        "not_derived_from": "ECMWF 0.25° deterministic cell value",
    }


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


def search_places(q):
    """States and districts by name, nationally, from the verified GIS index.

    Kept separate from search_panchayats() because the two answer different questions: a
    place hit gives a boundary to zoom to, a Panchayat hit gives a gauge-attached point.
    Conflating them would let a district match masquerade as a Panchayat.
    """
    qn = re.sub(r"\s+", " ", q or "").strip().lower()
    if len(qn) < 2:
        return []
    gis = india_gis()
    hits = []
    for s in gis["states"]:
        ka = s["code"] == KA_GIS_CODE
        if qn in s["name"].lower():
            hits.append({
                "level": "state", "name": s["name"],
                "state_code": "KA" if ka else s["code"], "state_name": s["name"],
                "bbox": s.get("bbox"), "centroid": s.get("centroid"),
                "boundary": "verified_open_gis",
                "gauges": "verified" if ka else "none_held",
            })
        for d in s.get("districts", []):
            if qn in d["name"].lower():
                hits.append({
                    "level": "district", "name": d["name"],
                    "state_code": "KA" if ka else s["code"], "state_name": s["name"],
                    "district_code": d["code"],
                    "bbox": d.get("bbox"), "centroid": d.get("centroid"),
                    "boundary": "verified_open_gis",
                    "block_topology": "verified_gauge_topology" if ka else "pending_verified_gis",
                })
            if len(hits) >= 30:
                return hits
    # Exact prefix matches first; a search for "Hassan" should not rank "Hassan" below a
    # district that merely contains the string.
    hits.sort(key=lambda h: (not h["name"].lower().startswith(qn),
                             h["level"] != "state", h["name"]))
    return hits[:30]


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

        if path in ("/", "/product", "/product/", "/product/index.html"):
            return self._index()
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
        if path == "/api/config":
            return json_ok(self, {"status": "ok", **maps_config()})
        if path == "/api/distribution":
            # Standalone read of the distributional contract. Same object that
            # /api/forecast embeds, so a client can poll the model status alone.
            return json_ok(self, {"status": "ok", "generated": utc_now(),
                                  "distribution": distribution_state()})
        if path == "/api/states":
            cat = catalog()
            gis = india_gis()
            states = [{
                "code": "IN",
                "name": "India",
                "level": "country",
                "note": "Select a State or Union Territory.",
            }]
            for s in gis["states"]:
                ka = s["code"] == KA_GIS_CODE
                states.append({
                    "code": "KA" if ka else s["code"],
                    "name": s["name"],
                    "name_source": s.get("name_source"),
                    "iso": s.get("iso"),
                    "bbox": s.get("bbox"),
                    "centroid": s.get("centroid"),
                    "n_districts": (cat["state"]["n_districts"] if ka
                                    else s.get("n_districts")),
                    "boundary": "verified_open_gis",
                    # The distinction the whole product turns on: a boundary being
                    # available says nothing about a gauge network existing behind it.
                    "block_topology": "verified_gauge_topology" if ka else "pending_verified_gis",
                    "gauges": "verified" if ka else "none_held",
                    "n_stations": cat["state"]["n_stations"] if ka else 0,
                })
            if not gis["present"]:
                states.append({
                    "code": cat["state"]["code"], "name": cat["state"]["name"],
                    "n_districts": cat["state"]["n_districts"],
                    "n_stations": cat["state"]["n_stations"],
                    "source": cat["state"]["source"],
                    "boundary": "pending_verified_gis",
                })
            return json_ok(self, {
                "status": "ok",
                "n_states": len(gis["states"]),
                "states": states,
                "boundary_source": gis.get("source", {}),
                "note": "Administrative boundaries are openly licensed third-party data, "
                        "not Survey of India. Gauge topology exists for Karnataka only.",
            })
        if path in ("/api/locations", "/api/districts"):
            cat = catalog()
            state = q("state") or q("state_code") or "KA"
            if state and not SAFE_CODE.match(state):
                return json_err(self, "invalid state code")
            if is_karnataka(state):
                # UNCHANGED Karnataka payload — the regression path depends on these codes.
                slim = [{
                    "code": d["code"],
                    "name": d["name"],
                    "n_blocks": d["n_blocks"],
                    "block_topology": "verified_gauge_topology",
                    # The name this district carries in the boundary dataset, when it
                    # differs. Null means "same name", and for Vijayanagara it means the
                    # boundary vintage genuinely has no matching unit.
                    "gis_name": gis_district_name(d["name"]),
                } for d in cat["districts"]]
                return json_ok(self, {
                    "status": "ok",
                    "state": cat["state"],
                    "districts": slim,
                    "panchayat_gis": cat["panchayat_gis"],
                })
            gis = india_gis()
            s = gis["by_code"].get(state.upper())
            if not s:
                return json_ok(self, {
                    "status": "pending_validation",
                    "message": f"No verified district topology held for state code {state!r}.",
                })
            return json_ok(self, {
                "status": "ok",
                "state": {
                    "code": s["code"], "name": s["name"],
                    "name_source": s.get("name_source"),
                    "bbox": s.get("bbox"), "centroid": s.get("centroid"),
                    "n_districts": s.get("n_districts"),
                    "source": gis.get("source", {}).get("adm2"),
                    "gauges": "none_held",
                },
                "districts": [{
                    "code": d["code"], "name": d["name"],
                    "name_source": d.get("name_source"),
                    "bbox": d.get("bbox"), "centroid": d.get("centroid"),
                    "boundary": "verified_open_gis",
                    "n_blocks": None,
                    "block_topology": "pending_verified_gis",
                } for d in s.get("districts", [])],
                "panchayat_gis": cat["panchayat_gis"],
                "note": "District boundaries are available. Block and Panchayat topology "
                        "is not held for this state.",
            })
        if path == "/api/blocks":
            code = q("district") or q("district_code")
            state = q("state") or q("state_code") or "KA"
            if not code or not SAFE_CODE.match(code):
                return json_err(self, "district_code required")
            if state and not SAFE_CODE.match(state):
                return json_err(self, "invalid state code")
            d = next((x for x in catalog()["districts"] if x["code"] == code), None)
            if d and is_karnataka(state):
                return json_ok(self, {
                    "status": "ok",
                    "district": {"code": d["code"], "name": d["name"]},
                    "blocks": [{"code": b["code"], "name": b["name"], "n_panchayats": b["n_panchayats"]} for b in d["blocks"]],
                })
            gis = india_gis()
            s = gis["by_code"].get(str(state).upper())
            gd = next((x for x in s.get("districts", [])
                       if x["code"] == code), None) if s else None
            if not gd:
                return json_err(self, "district not found", 404)
            return json_ok(self, {
                "status": "pending_verified_gis",
                "district": {"code": gd["code"], "name": gd["name"],
                             "bbox": gd.get("bbox"), "centroid": gd.get("centroid")},
                "blocks": [],
                "message": "GIS boundary verification pending: no verified block "
                           "(taluk/tehsil/mandal) dataset is held for this state.",
            })
        if path == "/api/geo/states":
            if not STATES_GEO.exists():
                return json_ok(self, {"status": "pending_verified_gis",
                                      "message": "State boundary file not prepared. "
                                                 "Run prepare_india_gis.py."})
            return self._file(STATES_GEO, cache="public, max-age=86400")
        if path == "/api/geo/districts":
            state = q("state") or q("state_code") or ""
            if not SAFE_CODE.match(state or ""):
                return json_err(self, "state code required")
            gis = india_gis()
            code = KA_GIS_CODE if is_karnataka(state) else state.upper()
            if code not in gis["by_code"]:
                return json_err(self, "state not found", 404)
            # Name comes from the index, never from the query string, so the query can
            # never be used to reach a path of the caller's choosing.
            fp = DISTRICT_GEO_DIR / (code + ".geojson")
            if not fp.exists():
                return json_ok(self, {"status": "pending_verified_gis",
                                      "message": "District boundaries not prepared for "
                                                 "this state."})
            return self._file(fp, cache="public, max-age=86400")
        if path == "/api/geo/blocks":
            state = q("state") or q("state_code") or ""
            if not SAFE_CODE.match(state or ""):
                return json_err(self, "state code required")
            gis = india_gis()
            code = KA_GIS_CODE if is_karnataka(state) else state.upper()
            if code not in gis["by_code"]:
                return json_err(self, "state not found", 404)
            fp = BLOCK_GEO_DIR / (code + ".geojson")
            if not fp.exists():
                return json_ok(self, {"status": "pending_verified_gis",
                                      "message": "Block boundaries not prepared for this "
                                                 "state. Run prepare_india_gis.py."})
            dist = q("district") or q("district_name")
            if not dist:
                return self._file(fp, cache="public, max-age=86400")
            # Filtered to one district. The filter matches the district NAME carried on
            # each block by the preparation step, never a code from the query string.
            if not SAFE_QUERY.match(dist):
                return json_err(self, "invalid district")
            fc = load_json(fp, {"type": "FeatureCollection", "features": []})
            alias = gis_district_name(dist)
            want = (alias or dist).strip().lower()
            feats = [f for f in fc.get("features", [])
                     if (f.get("properties", {}).get("district") or "").lower() == want]
            return json_ok(self, {"type": "FeatureCollection", "features": feats,
                                  "n": len(feats), "district": dist})
        if path == "/api/layers":
            gis = india_gis()
            cat = catalog()
            return json_ok(self, {
                "status": "ok",
                "layers": [
                    {"id": "base", "label": "Base map (roads, labels, imagery)",
                     "available": True, "source": "Google Maps or Esri - base map only"},
                    {"id": "states", "label": "State / UT boundaries",
                     "available": bool(gis["present"] and STATES_GEO.exists()),
                     "n": len(gis["states"]),
                     "source": gis.get("source", {}).get("adm1")},
                    {"id": "districts", "label": "District boundaries",
                     "available": bool(gis["present"] and DISTRICT_GEO_DIR.exists()),
                     "n": sum(s.get("n_districts", 0) for s in gis["states"]),
                     "source": gis.get("source", {}).get("adm2"),
                     "note": "Loaded per state on demand."},
                    {"id": "blocks", "label": "Block boundaries",
                     "available": bool(gis["present"] and BLOCK_GEO_DIR.exists()),
                     "n": sum(s.get("n_blocks") or 0 for s in gis["states"]),
                     "source": gis.get("source", {}).get("adm4"),
                     "note": "CD Block / sub-district polygons, loaded per state on "
                             "demand. Parentage is derived by centroid, not carried by "
                             "the source."},
                    {"id": "panchayats", "label": "Panchayat boundaries",
                     "available": False, "status": "pending_verified_gis",
                     "note": "GIS boundary verification pending. No verified national "
                             "Panchayat polygon dataset is held."},
                    {"id": "gauges", "label": "Weather stations (gauges)",
                     "available": True, "n": len(cat["gauges"]),
                     "source": cat["state"]["source"],
                     "note": "Karnataka only. No gauges are held for other states."},
                    {"id": "grid", "label": "ECMWF 0.25 deg forecast grid",
                     "available": load_cube(1) is not None,
                     "source": "ECMWF IFS 0.25 deg oper tp",
                     "note": "Forecast cells. NOT Panchayat predictions."},
                    {"id": "selection", "label": "Selected location",
                     "available": True, "source": "user selection"},
                ],
            })
        if path == "/api/panchayats":
            dcode = q("district") or q("district_code")
            bcode = q("block") or q("block_code")
            state = q("state") or q("state_code") or "KA"
            if not dcode or not SAFE_CODE.match(dcode):
                return json_err(self, "district_code required")
            if not is_karnataka(state):
                return json_ok(self, {
                    "status": "pending_verified_data",
                    "panchayats": [],
                    "message": "No verified Panchayat topology is held for this state. "
                               "Panchayat names in this product come from the Karnataka "
                               "gauge network only.",
                    "gis": catalog()["panchayat_gis"],
                })
            if not bcode or not SAFE_CODE.match(bcode):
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
            bcode = q("block") or q("block_code")
            scode = q("state") or q("state_code")
            # Observation coverage is NOT geographic coverage. Stations exist for
            # Karnataka only; asking for any other state returns an empty list with a
            # reason, never Karnataka's stations relabelled.
            if scode and not is_karnataka(scode):
                return json_ok(self, {
                    "status": "no_observation_network",
                    "n": 0, "gauges": [],
                    "state": scode,
                    "message": "No verified observation network is held for this state. "
                               "Station data in this product is Karnataka NWDP/KSNDMC only.",
                })
            gauges = catalog()["gauges"]
            if dcode:
                if not SAFE_CODE.match(dcode):
                    return json_err(self, "invalid district_code")
                gauges = [g for g in gauges if g["district_code"] == dcode]
            if bcode:
                if not SAFE_CODE.match(bcode):
                    return json_err(self, "invalid block_code")
                gauges = [g for g in gauges if g["block_code"] == bcode]
            return json_ok(self, {
                "status": "ok",
                "n": len(gauges),
                "source": "Verified NWDP/KSNDMC station coordinates",
                "observation_values": {
                    "served": False,
                    "message": "Station locations and topology are verified. This "
                               "prototype serves no observation values; per-date "
                               "readings are not available.",
                },
                "gauges": gauges,
            })
        if path == "/api/capability":
            scode = q("state") or q("state_code") or ""
            if scode and not SAFE_CODE.match(scode):
                return json_err(self, "invalid state code")
            return json_ok(self, {"status": "ok", "generated": utc_now(),
                                  **state_capability(scode or None)})
        if path == "/api/search":
            query = q("q", "")
            if not SAFE_QUERY.match(query or ""):
                return json_err(self, "invalid search query")
            places = search_places(query)
            return json_ok(self, {
                "status": "ok",
                "q": query,
                "results": search_panchayats(query),
                "places": places,
                "n_places": len(places),
                "gis_note": "Panchayat matches are gauge-attached names; polygons are not "
                            "held. State and district matches carry verified open GIS "
                            "boundaries but no gauge network outside Karnataka.",
            })
        if path == "/api/grid":
            # Real ECMWF cell values across a viewport, so the forecast grid can be drawn
            # and clicked. Every value is a genuine grid sample; nothing is interpolated
            # and nothing is filled where the archive has no value.
            try:
                s, w, n, e = [float(x) for x in (q("bbox") or "").split(",")]
            except (TypeError, ValueError):
                return json_err(self, "bbox required as south,west,north,east")
            if not (n > s and e > w):
                return json_err(self, "degenerate bbox")
            date = q("date")
            if not date or not SAFE_DATE.match(date):
                return json_err(self, "date required as YYYY-MM-DD")
            try:
                lead = int(q("lead") or "1")
            except ValueError:
                return json_err(self, "invalid lead")
            if lead < 1 or lead > 7:
                return json_err(self, "lead must be 1-7")
            # A 0.25 deg grid over all of India is ~17k cells; cap the request so a
            # zoomed-out client cannot ask the server to serialise the whole domain.
            s, n = max(s, 6.0), min(n, 38.5)
            w, e = max(w, 66.0), min(e, 100.0)
            ncell = ((n - s) / 0.25 + 1) * ((e - w) / 0.25 + 1)
            if ncell > 1200:
                return json_ok(self, {"status": "zoom_in", "cells": [],
                                      "n_cells_requested": int(ncell),
                                      "max_cells": 1200,
                                      "message": "Zoom in to display the forecast grid."})
            cells, lat = [], s
            first = None
            while lat <= n + 1e-9:
                lon = w
                while lon <= e + 1e-9:
                    c = sample_forecast(lat, lon, date, lead)
                    if c.get("status") == "ok":
                        if first is None:
                            first = c
                        cells.append({
                            "lat": c["grid_lat"], "lon": c["grid_lon"],
                            "bounds": c["cell_bounds"],
                            "precip_mm": c["cell_precip_mm"],
                        })
                    lon += 0.25
                lat += 0.25
            # De-duplicate: two probe points can land on the same nearest grid point.
            seen, uniq = set(), []
            for c in cells:
                k = (c["lat"], c["lon"])
                if k not in seen:
                    seen.add(k)
                    uniq.append(c)
            out = {"status": "ok" if uniq else "unavailable", "n": len(uniq),
                   "date": date, "lead_days": lead, "resolution_deg": 0.25,
                   "units": "mm", "interpolation": "none - nearest verified grid point",
                   "label": "0.25 deg forecast cells. NOT Panchayat predictions.",
                   "cells": uniq}
            if first:
                out["source"] = first.get("source")
                out["forecast_run"] = first.get("forecast_run")
                # Archive records carry valid_time, live records valid_date.
                out["valid_time"] = first.get("valid_time")
                out["valid_date"] = first.get("valid_date")
                out["data_class"] = first.get("data_class")
            elif not uniq:
                out["message"] = "Forecast not available for this date."
            return json_ok(self, out)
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
                # The single structured contract the UI panel reads. `uncertainty` and
                # `thresholds` below are the older shape and are kept verbatim so existing
                # clients and tests keep working.
                "distribution": distribution_state(),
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

    def _index(self):
        """Serve index.html with the Google Maps loader injected when a key is set.

        The key has to reach the browser for the Maps JS API to work at all -- that is
        unavoidable for any client-side map. What IS avoidable is shipping it through a
        JSON endpoint that anything can fetch and log, so it goes straight into the
        page's own <script src> here and appears nowhere else. Referrer restrictions at
        Google's end are what actually protect it.
        """
        html = (ROOT / "product" / "index.html").read_text(encoding="utf-8")
        key = (os.environ.get("GOOGLE_MAPS_API_KEY") or "").strip()
        if key:
            tag = (
                '<script>window.__gmapsPending=true;'
                'window.__gmapsPromise=new Promise(function(res){'
                'window.__gmapsBoot=function(){window.__gmapsPending=false;res(true);};'
                'setTimeout(function(){window.__gmapsPending=false;'
                'res(!!(window.google&&window.google.maps));},12000);});</script>'
                '<script async src="https://maps.googleapis.com/maps/api/js?key='
                + key + '&v=weekly&loading=async&callback=__gmapsBoot'
                '"></script>'
            )
            html = html.replace("</head>", tag + "</head>", 1)
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path, cache="no-store"):
        if not path.exists() or not path.is_file():
            return json_err(self, "not found", 404)
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".svg":
            ctype = "image/svg+xml"
        if path.suffix == ".geojson":
            ctype = "application/geo+json"
        # The UI text carries degree signs, em dashes and a sigma. Without an explicit
        # charset a browser may fall back to a locale default and mangle them.
        if ctype.startswith("text/") or path.suffix in (".js", ".css", ".html", ".svg",
                                                        ".json", ".geojson", ".md"):
            if "charset" not in ctype:
                ctype += "; charset=utf-8"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", cache)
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
    # Count only -- never the names, never the values.
    n_env = load_dotenv()
    if n_env:
        print(f"loaded {n_env} variable(s) from .env")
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

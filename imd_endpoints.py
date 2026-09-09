"""
=============================================================================
 THE ONE FILE TO EDIT AFTER READING IMD'S OFFICIAL API REFERENCE
=============================================================================

Why this file exists as an isolated config block:

  As of the last check from this machine, https://api.imd.gov.in/ serves its
  landing page (HTTP 200, "IMD API Management Platform", "Secure JWT") but
  EVERY documented sub-path -- api_reference.html, register.php, login.php --
  returns HTTP 404 to a non-registered / non-whitelisted client. The older
  public services now answer 401 instead of 200:

      https://mausam.imd.gov.in/api/current_wx_api.php   -> 401
      https://city.imd.gov.in/api/cityweather_loc.php    -> 401

  So the exact request paths, parameter names and JSON field names for the
  three endpoints below could NOT be verified from here. They are marked
  UNVERIFIED and are written as guesses shaped like IMD's URL conventions.

  Rather than sprinkle those guesses through the codebase, every unverifiable
  detail is collected here. Once you register at api.imd.gov.in, get a key and
  get your IP whitelisted, open the real API reference and correct the three
  EndpointSpec entries below. Nothing else in the pipeline needs to change:
  the client, the model, the validator and the advisory layer all read this.

  `python run_live.py probe` tests each configured path against the live
  gateway and reports which ones answer, so you can fix them one at a time.

  Field mapping is deliberately TOLERANT: each logical field lists several
  candidate JSON key names, matched case/underscore/space-insensitively. A
  correct-but-differently-named real response will often just work; if it
  does not, add the real key name to the candidate list.
"""
from __future__ import annotations

from dataclasses import dataclass, field


VERIFIED_AGAINST_OFFICIAL_DOCS = False  # <-- flip to True once you have checked

BASE_URL = "https://api.imd.gov.in"


@dataclass
class EndpointSpec:
    key: str
    path: str                       # UNVERIFIED unless noted
    method: str = "GET"
    params: dict = field(default_factory=dict)
    # Where the list of records lives inside the response envelope; each entry
    # is a path of keys to try, in order. [] means "response is already a list".
    record_paths: list = field(default_factory=lambda: [[], ["data"], ["result"],
                                                        ["records"], ["response"]])
    field_map: dict = field(default_factory=dict)
    notes: str = ""


# ---------------------------------------------------------------------------
# 1. District / State Rainfall Forecast  (5-day, district-wise)
#    -> the LIVE block-level forecast feature fed to the GAT, replacing the
#       historical monsoon-sum feature used during training.
# ---------------------------------------------------------------------------
DISTRICT_RAINFALL_FORECAST = EndpointSpec(
    key="district_rainfall_forecast",
    path="/api/districtwise_rainfall_forecast.php",   # UNVERIFIED
    params={},          # e.g. {"state_id": ..., "date": ...} -- fill from docs
    field_map={
        # logical name        -> candidate JSON keys
        "district":    ["district", "district_name", "dist_name", "DISTRICT", "name"],
        "state":       ["state", "state_name", "STATE", "st_name"],
        "district_id": ["district_id", "dist_id", "id", "distid"],
        "latitude":    ["latitude", "lat", "LAT", "y"],
        "longitude":   ["longitude", "lon", "long", "LON", "x"],
        "date":        ["date", "forecast_date", "day_date", "valid_date"],
        # 5 daily rainfall quantities; IMD payloads commonly use day-indexed keys
        "rain_day1":   ["rainfall_day1", "rain_day1", "day1_rainfall", "day1", "rf_day1"],
        "rain_day2":   ["rainfall_day2", "rain_day2", "day2_rainfall", "day2", "rf_day2"],
        "rain_day3":   ["rainfall_day3", "rain_day3", "day3_rainfall", "day3", "rf_day3"],
        "rain_day4":   ["rainfall_day4", "rain_day4", "day4_rainfall", "day4", "rf_day4"],
        "rain_day5":   ["rainfall_day5", "rain_day5", "day5_rainfall", "day5", "rf_day5"],
    },
    notes="5-day district-wise rainfall forecast. Live GAT input feature.",
)

# ---------------------------------------------------------------------------
# 2. Agromet Advisory
#    -> real advisory text, so the mapping layer can imitate IMD's actual
#       phrasing and section format instead of inventing a house style.
# ---------------------------------------------------------------------------
AGROMET_ADVISORY = EndpointSpec(
    key="agromet_advisory",
    path="/api/agromet_advisory.php",                 # UNVERIFIED
    params={},
    field_map={
        "district":        ["district", "district_name", "dist_name", "DISTRICT"],
        "state":           ["state", "state_name", "STATE"],
        "district_id":     ["district_id", "dist_id", "id"],
        "issue_date":      ["issue_date", "date", "advisory_date", "bulletin_date"],
        "valid_upto":      ["valid_upto", "valid_till", "validity"],
        "crop":            ["crop", "crop_name", "crops"],
        "advisory":        ["advisory", "advisory_text", "agromet_advisory",
                            "advisories", "text", "advice", "content"],
        "weather_summary": ["weather_summary", "weather", "summary", "wx_summary"],
        "language":        ["language", "lang"],
    },
    notes="Real IMD agromet bulletins. Used to calibrate advisory output style.",
)

# ---------------------------------------------------------------------------
# 3. AWS / ARG station observations
#    -> real point-level ground truth, finer than subdivision level. This is
#       what the station-level MAE/RMSE is computed against.
# ---------------------------------------------------------------------------
AWS_ARG_STATIONS = EndpointSpec(
    key="aws_arg_stations",
    path="/api/aws_arg_data.php",                     # UNVERIFIED
    params={},
    field_map={
        "station_id":   ["station_id", "stn_id", "id", "station_code", "code"],
        "station_name": ["station_name", "station", "stn_name", "name", "STATION"],
        "station_type": ["station_type", "type", "stn_type"],   # AWS | ARG
        "district":     ["district", "district_name", "dist_name"],
        "state":        ["state", "state_name"],
        "latitude":     ["latitude", "lat", "LAT"],
        "longitude":    ["longitude", "lon", "long", "LON"],
        "obs_time":     ["obs_time", "datetime", "date_time", "timestamp",
                         "obs_datetime", "date"],
        # rainfall accumulation at the station -- the ground-truth quantity
        "rainfall_mm":  ["rainfall", "rainfall_mm", "rain", "rf", "precipitation",
                         "rain_mm", "RAINFALL", "rainfall_24hr", "rain24"],
        "temperature":  ["temperature", "temp", "t2m", "air_temp"],
        "humidity":     ["humidity", "rh", "relative_humidity"],
    },
    notes="AWS/ARG point observations. Ground truth for station-level validation.",
)


ENDPOINTS = {
    e.key: e for e in (DISTRICT_RAINFALL_FORECAST, AGROMET_ADVISORY, AWS_ARG_STATIONS)
}


# ---------------------------------------------------------------------------
# Authentication style. The portal advertises "Secure JWT", so Bearer is the
# default. If the real reference specifies a plain API-key header or a query
# parameter instead, change AUTH_STYLE -- the client honours all three.
# ---------------------------------------------------------------------------
AUTH_STYLE = "bearer"           # "bearer" | "header_key" | "query_key"
AUTH_HEADER_NAME = "x-api-key"  # used when AUTH_STYLE == "header_key"
AUTH_QUERY_NAME = "api_key"     # used when AUTH_STYLE == "query_key"

# If the gateway issues a short-lived JWT in exchange for account credentials,
# set this path and use IMDGatewayClient.login(user, password).
TOKEN_PATH = "/api/token"       # UNVERIFIED

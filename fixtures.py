"""
Offline fixtures.

!!  NOTHING IN THIS FILE IS REAL IMD DATA.  !!

These exist for exactly one reason: so the client -> normaliser -> GAT -> MDN
-> validator -> advisory chain can be run and tested end to end on a machine
that has no API key and no whitelisted IP. Every record produced here is
tagged Origin.FIXTURE, which makes the run ledger print

    VERDICT: this run contains SYNTHETIC FIXTURE data.

and which makes the station-validation report refuse to quote its MAE/RMSE as
a real skill measurement.

The record SHAPES deliberately imitate the awkward parts of real government
JSON -- numbers as strings, mixed key casing, 'NIL' sentinels, a wrapping
envelope -- so that the tolerant normaliser in imd_gateway.py is genuinely
exercised rather than being handed clean input.
"""
from __future__ import annotations

import datetime as _dt

import numpy as np

# A few real district names with real approximate centroids, used only so the
# haversine graph has plausible geometry. The RAINFALL NUMBERS ARE INVENTED.
_DISTRICTS = [
    ("Thrissur",        "Kerala",         10.52, 76.21),
    ("Palakkad",        "Kerala",         10.78, 76.65),
    ("Ernakulam",       "Kerala",          9.98, 76.29),
    ("Kozhikode",       "Kerala",         11.25, 75.78),
    ("Idukki",          "Kerala",          9.85, 76.97),
    ("Coimbatore",      "Tamil Nadu",     11.02, 76.96),
    ("Nilgiris",        "Tamil Nadu",     11.41, 76.70),
    ("Dakshina Kannada", "Karnataka",     12.85, 75.24),
    ("Kodagu",          "Karnataka",      12.42, 75.74),
    ("Udupi",           "Karnataka",      13.34, 74.75),
]


def _rng(seed=1729):
    return np.random.default_rng(seed)


def district_forecast_fixture(seed=1729) -> dict:
    """Shaped like a 5-day district-wise rainfall forecast response."""
    rng = _rng(seed)
    today = _dt.date.today()
    rows = []
    for i, (dist, state, lat, lon) in enumerate(_DISTRICTS):
        base = float(rng.gamma(2.0, 9.0))
        row = {
            "District_Name": dist,
            "State_Name": state,
            "dist_id": 100 + i,
            "Lat": f"{lat:.4f}",
            "Long": f"{lon:.4f}",
            "forecast_date": today.isoformat(),
        }
        for d in range(1, 6):
            v = max(0.0, base * float(rng.uniform(0.2, 1.6)) - rng.uniform(0, 4))
            # imitate real sentinel values
            row[f"Rainfall_Day{d}"] = "NIL" if v < 0.5 else f"{v:.1f}"
        rows.append(row)
    return {"status": "success", "data": rows}


def agromet_advisory_fixture(seed=1729) -> dict:
    """
    Shaped like an agromet advisory response.

    The advisory TEXT below imitates the register of IMD agromet bulletins so
    that AgrometAdvisoryMapper.learn_style() has something structurally
    realistic to parse. It is NOT copied from any real IMD bulletin.
    """
    today = _dt.date.today()
    rows = []
    for dist, state, _, _ in _DISTRICTS[:5]:
        text = (
            "WEATHER SUMMARY:\n"
            "Light to moderate rain is likely at most places during the next "
            "five days.\n"
            "GENERAL ADVISORY:\n"
            "Farmers are advised to ensure proper drainage in fields and to "
            "postpone spraying operations during rainy days.\n"
            "Rice:\n"
            "Transplanting may be taken up in fields with adequate moisture. "
            "Monitor for stem borer incidence.\n"
            "Coconut:\n"
            "Provide drainage in coconut basins to avoid water stagnation.\n"
        )
        rows.append({
            "district_name": dist,
            "state_name": state,
            "issue_date": today.isoformat(),
            "valid_upto": (today + _dt.timedelta(days=5)).isoformat(),
            "crop": "Rice, Coconut",
            "advisory_text": text,
            "weather_summary": "Light to moderate rain likely.",
            "language": "English",
        })
    return {"status": "success", "records": rows}


def aws_arg_fixture(forecast_records=None, seed=99, noise_mm=12.0) -> dict:
    """
    Shaped like an AWS/ARG station observation response.

    Three stations are placed near each fixture district, and their 'observed'
    rainfall is generated as (district forecast + spatial offset + noise) so
    that the validation code has a non-degenerate signal to score. This makes
    the resulting MAE/RMSE a test of the PLUMBING ONLY -- it is a measurement
    of the noise this function injects, not of the model's real skill.
    """
    rng = _rng(seed)
    now = _dt.datetime.now().replace(microsecond=0)
    fc_by_district = {}
    if forecast_records:
        from imd_gateway import to_float
        for r in forecast_records:
            # normalize() leaves values as raw strings ("12.3", "NIL"), so the
            # same coercion the real pipeline uses has to be applied here too.
            vals = [to_float(r.get(f"rain_day{d}")) for d in range(1, 6)]
            vals = [v for v in vals if v is not None]
            name = r.get("district") or r.get("district_name")
            if name:
                fc_by_district[str(name).strip()] = sum(vals) if vals else 0.0

    rows = []
    sid = 0
    for dist, state, lat, lon in _DISTRICTS:
        district_total = fc_by_district.get(dist, float(rng.gamma(2.0, 20.0)))
        for j in range(3):
            sid += 1
            slat = lat + float(rng.normal(0, 0.12))
            slon = lon + float(rng.normal(0, 0.12))
            obs = max(0.0, district_total * float(rng.uniform(0.55, 1.5))
                      + float(rng.normal(0, noise_mm)))
            rows.append({
                "STATION_ID": f"FIX{sid:04d}",
                "Station_Name": f"{dist} AWS-{j + 1}",
                "type": "AWS" if j % 2 == 0 else "ARG",
                "district_name": dist,
                "state_name": state,
                "latitude": f"{slat:.4f}",
                "longitude": f"{slon:.4f}",
                "obs_datetime": now.isoformat(sep=" "),
                "rainfall": "NIL" if obs < 0.3 else f"{obs:.1f}",
                "temp": f"{rng.uniform(22, 33):.1f}",
                "rh": f"{rng.uniform(60, 96):.0f}",
            })
    return {"status": "success", "data": rows}


FIXTURES = {
    "district_rainfall_forecast": district_forecast_fixture,
    "agromet_advisory": agromet_advisory_fixture,
    "aws_arg_stations": aws_arg_fixture,
}


def load_fixture(endpoint_key: str, **kw):
    """Return normalised records for an endpoint, using imd_gateway's parser."""
    import imd_endpoints as EP
    from imd_gateway import extract_records, normalize

    spec = EP.ENDPOINTS[endpoint_key]
    payload = FIXTURES[endpoint_key](**kw)
    return normalize(extract_records(payload, spec.record_paths), spec.field_map)

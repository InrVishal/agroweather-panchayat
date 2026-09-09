"""API tests for the hackathon product server. No rainfall is invented.

    py product_api_test.py
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import backend.product_server as ps


class Silent(ps.Handler):
    def log_message(self, fmt, *args):
        pass


def serve():
    httpd = ps.ThreadingHTTPServer(("127.0.0.1", 8766), Silent)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd


def get(path):
    with urllib.request.urlopen("http://127.0.0.1:8766" + path, timeout=30) as r:
        return json.loads(r.read().decode("utf-8")), r.status


def get_status(path):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8766" + path, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = json.loads(e.read().decode("utf-8"))
        return e.code, body


def main():
    httpd = serve()
    fails = []

    def check(name, cond, detail=""):
        if cond:
            print("  PASS", name)
        else:
            print("  FAIL", name, detail)
            fails.append(name)

    print("startup")
    h, _ = get("/api/health")
    check("health", h.get("status") == "ok")

    loc, _ = get("/api/locations")
    check("karnataka districts", loc.get("status") == "ok" and len(loc.get("districts") or []) >= 20)
    check("gis pending", loc["panchayat_gis"]["status"] == "pending_verified_gis")

    other, _ = get("/api/districts?state=MH")
    check("other state pending", other.get("status") == "pending_validation")

    d0 = loc["districts"][0]["code"]
    blocks, _ = get("/api/blocks?district_code=" + d0)
    check("blocks", blocks.get("status") == "ok" and blocks["blocks"])
    b0 = blocks["blocks"][0]["code"]
    pans, _ = get("/api/panchayats?district_code=" + d0 + "&block_code=" + b0)
    check("panchayats named", pans["panchayats"] and pans["panchayats"][0].get("boundary") == "pending_verified_gis")

    search, _ = get("/api/search?q=Arehalli")
    check("search", any("AREHALLI" in r["panchayat"].upper() for r in search["results"]))

    code, body = get_status("/api/forecast?lat=foo&lon=1")
    check("forecast rejects bad lat", code == 400)

    code, body = get_status("/api/search?q=<script>")
    check("search rejects tags", code == 400)

    gauges, _ = get("/api/gauges")
    g = next(x for x in gauges["gauges"] if x["gp_name"].upper() == "AREHALLI")
    fc, _ = get(
        "/api/forecast?lat=%s&lon=%s&date=2025-08-15&lead=1" % (g["lat"], g["lon"])
    )
    check("cell forecast class", fc["cell_forecast"].get("data_class") == "verified_forecast_cell"
          or fc["cell_forecast"].get("status") in ("ok", "not_in_archive", "unavailable"))
    check("panchayat pending", fc["panchayat_prediction"]["status"] == "pending_validation")
    check("no fake panchayat mm", "panchayat_mm" not in fc)
    if fc["cell_forecast"].get("status") == "ok":
        check("cell has provenance", fc["cell_forecast"].get("forecast_run") and fc["cell_forecast"].get("resolution_deg") == 0.25)

    adv, _ = get("/api/advisory")
    check("advisory pending", adv["status"] == "pending_validation")
    check("no fake rec", all(c["status"] == "pending_validation" for c in adv["categories"]))

    demo, _ = get("/api/demo/scenario")
    check("demo labelled", demo["data_class"] == "demonstration" and "NOT A LIVE FORECAST" in demo["banner"])

    prov, _ = get("/api/provenance")
    check("imd not gt", "not" in prov["historical_validation"]["not"].lower() or "Panchayat" in prov["historical_validation"]["not"])

    st, _ = get("/api/status")
    check("info value fail", st["validation"]["information_value_0p25"]["status"] == "FAIL")
    check("semantics pass", st["validation"]["forecast_semantics"]["status"] == "PASS")

    html, status = None, None
    with urllib.request.urlopen("http://127.0.0.1:8766/", timeout=15) as r:
        html = r.read().decode("utf-8", "replace")
        status = r.status
    check("index html", status == 200 and "AgroWeather Panchayat" in html)
    check("no eval in page", "eval(" not in html)

    httpd.shutdown()
    print()
    if fails:
        print("FAILED", len(fails), fails)
        raise SystemExit(1)
    print("ALL API TESTS PASSED")


if __name__ == "__main__":
    main()

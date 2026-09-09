"""Prepare India administrative geography for the product from geoBoundaries gbOpen.

Run: py prepare_india_gis.py

INPUT (downloaded, immutable, hash-recorded)
  data/gis/india_adm1_simplified.geojson   36 States / Union Territories
  data/gis/india_adm2_simplified.geojson  735 Districts

OUTPUT
  data/gis/india_index.json            names + codes + bbox + centroid only (no geometry)
  data/gis/states_simplified.geojson    state outlines for the national map
  data/gis/districts/<STATE>.geojson     one file per state, loaded on demand

WHY THIS EXISTS
  The two source files are 12.5 MB combined. Shipping that to a browser at startup would
  make the first paint unusable, so geometry is simplified for display and split per state
  for lazy loading, and the selectors are driven by a small index with no geometry at all.

TWO THINGS THAT ARE COMPUTED, AND ARE THEREFORE STATED PLAINLY
  1. geoBoundaries ADM2 carries NO parent-state field. Districts are assigned to a state by
     testing the district centroid against the state polygons (ray casting), with a
     bounding-box prefilter and a nearest-state fallback for centroids that fall outside
     every polygon (coastal/island cases). This is a derived relationship, not a field
     copied from the source, and it is labelled as such in the output.
  2. Geometry is simplified with Douglas-Peucker for DISPLAY only. Simplified outlines are
     never used to decide which forecast cell a location belongs to -- that always uses the
     exact coordinates against the verified ECMWF grid.

NOT CLAIMED: that these boundaries are official. They are openly licensed community and
third-party datasets; provenance and limitations are recorded in
docs/NATIONAL_GEOGRAPHIC_DATA.md.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import unicodedata

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ADM1 = "data/gis/india_adm1_simplified.geojson"
ADM2 = "data/gis/india_adm2_simplified.geojson"
ADM4 = "data/gis/india_adm4_raw.geojson"      # CD Block; optional stage
OUT = "data/gis"
DIST_DIR = f"{OUT}/districts"

TOL_STATE = 0.020        # ~2 km, national view
TOL_DIST = 0.008         # ~0.9 km, state view
# Blocks are an order of magnitude smaller than districts, so they get a tighter
# tolerance: simplifying a block at the district tolerance would round off the very
# geography the block layer exists to show.
TOL_BLOCK = 0.0025       # ~280 m, district/block view


# ----------------------------------------------------------------- geometry
def perp(p, a, b):
    (x, y), (x1, y1), (x2, y2) = p, a, b
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(x - x1, y - y1)
    t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))


def dp(pts, tol):
    """Douglas-Peucker, iterative so a 20k-vertex ring cannot blow the stack."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        dmax, idx = 0.0, i
        for k in range(i + 1, j):
            d = perp(pts[k], pts[i], pts[j])
            if d > dmax:
                dmax, idx = d, k
        if dmax > tol:
            keep[idx] = True
            stack.append((i, idx))
            stack.append((idx, j))
    return [p for p, k in zip(pts, keep) if k]


def simplify_ring(ring, tol):
    out = dp([tuple(p[:2]) for p in ring], tol)
    if len(out) < 4:                       # keep a closed, valid ring
        out = [tuple(p[:2]) for p in ring][:4]
    if out[0] != out[-1]:
        out.append(out[0])
    return [[round(x, 5), round(y, 5)] for x, y in out]


def polys(geom):
    """Normalise Polygon / MultiPolygon to a list of polygons (list of rings)."""
    if geom is None:
        return []
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    if geom["type"] == "MultiPolygon":
        return list(geom["coordinates"])
    return []


def simplify_geom(geom, tol, min_ring_area=1e-5):
    """Simplify every ring; drop slivers that would be invisible at display scale."""
    out = []
    for poly in polys(geom):
        rings = []
        for r_i, ring in enumerate(poly):
            s = simplify_ring(ring, tol)
            if r_i == 0 and abs(ring_area(s)) < min_ring_area:
                rings = []
                break
            rings.append(s)
        if rings:
            out.append(rings)
    if not out:
        return None
    if len(out) == 1:
        return {"type": "Polygon", "coordinates": out[0]}
    return {"type": "MultiPolygon", "coordinates": out}


def ring_area(ring):
    a = 0.0
    for i in range(len(ring) - 1):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[i + 1][0], ring[i + 1][1]
        a += x1 * y2 - x2 * y1
    return a / 2.0


def bbox(geom):
    xs, ys = [], []
    for poly in polys(geom):
        for x, y in ((p[0], p[1]) for p in poly[0]):
            xs.append(x)
            ys.append(y)
    if not xs:
        return None
    return [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]


def centroid(geom):
    """Area-weighted centroid of the largest ring — a robust interior point for labels
    and for the district→state assignment."""
    best, best_a = None, 0.0
    for poly in polys(geom):
        r = poly[0]
        a = abs(ring_area(r))
        if a > best_a:
            best_a, best = a, r
    if best is None:
        return None
    cx = cy = f = 0.0
    for i in range(len(best) - 1):
        x1, y1 = best[i][0], best[i][1]
        x2, y2 = best[i + 1][0], best[i + 1][1]
        cr = x1 * y2 - x2 * y1
        f += cr
        cx += (x1 + x2) * cr
        cy += (y1 + y2) * cr
    if abs(f) < 1e-12:
        xs = [p[0] for p in best]
        ys = [p[1] for p in best]
        return [round(sum(xs) / len(xs), 5), round(sum(ys) / len(ys), 5)]
    f *= 3.0
    return [round(cx / f, 5), round(cy / f, 5)]


def point_in_ring(x, y, ring):
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y):
            xx = (xj - xi) * (y - yi) / (yj - yi + 1e-18) + xi
            if x < xx:
                inside = not inside
        j = i
    return inside


def point_in_geom(x, y, geom):
    for poly in polys(geom):
        if point_in_ring(x, y, poly[0]):
            if not any(point_in_ring(x, y, h) for h in poly[1:]):
                return True
    return False


def fold(name):
    """geoBoundaries writes transliterated names with macrons -- 'Karnataka' appears as
    'Karnataka' with a combining macron, 'Tamil Nadu' as 'Tamil Nadu' likewise. Users
    search and read the plain forms, so the display name is the diacritic-folded string
    while the exact source string is preserved alongside it as name_source."""
    return "".join(c for c in unicodedata.normalize("NFKD", name)
                   if not unicodedata.combining(c))


def code_of(name):
    return re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")[:40]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def build_blocks(states, assigned):
    """Assign every ADM4 CD Block to a state AND a district, then write per-state files.

    geoBoundaries ADM4 carries shapeName/shapeID only -- no parent state, no parent
    district -- so parentage is derived here exactly the way districts are: an
    area-weighted interior centroid tested against the parent polygons by ray casting,
    with a bbox prefilter. A block whose centroid falls outside every district (coastal
    slivers, islands) is attributed to the nearest district centroid WITHIN its state
    rather than being dropped, and the count of such fallbacks is reported so the number
    is visible rather than hidden.

    Returns (per_state, stats) or (None, None) when the raw file is absent -- the block
    stage is optional and the rest of the pipeline must still run without it.
    """
    if not os.path.exists(ADM4):
        return None, None
    a4 = json.load(open(ADM4, encoding="utf-8"))
    feats = a4["features"]
    print(f"loaded {len(feats)} ADM4 CD Blocks")

    dists = []
    for code, lst in assigned.items():
        for d in lst:
            dists.append((code, d))

    per_state = {s["code"]: [] for s in states}
    n_state_fb = n_dist_fb = n_dropped = 0
    for f in feats:
        raw = f["properties"].get("shapeName") or ""
        g = f["geometry"]
        if not raw.strip() or not g:
            n_dropped += 1
            continue
        c = centroid(g)
        if c is None:
            n_dropped += 1
            continue
        x, y = c
        # --- state ---
        hit = None
        for st in states:
            bb = st["bbox"]
            if bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3] and point_in_geom(x, y, st["geom"]):
                hit = st
                break
        if hit is None:
            hit = min(states, key=lambda t: (t["centroid"][0] - x) ** 2
                      + (t["centroid"][1] - y) ** 2)
            n_state_fb += 1
        # --- district within that state ---
        cand = assigned[hit["code"]]
        dhit = None
        for d in cand:
            bb = d["bbox"]
            if bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3] and point_in_geom(x, y, d["geom"]):
                dhit = d
                break
        if dhit is None and cand:
            dhit = min(cand, key=lambda d: (d["centroid"][0] - x) ** 2
                       + (d["centroid"][1] - y) ** 2)
            n_dist_fb += 1
        nm = fold(raw)
        per_state[hit["code"]].append(dict(
            name=nm, name_source=raw, code=code_of(nm),
            shape_id=f["properties"].get("shapeID"),
            district=(dhit["name"] if dhit else None),
            district_code=(dhit["code"] if dhit else None),
            geom=g, bbox=bbox(g), centroid=c))

    os.makedirs(f"{OUT}/blocks", exist_ok=True)
    written = 0
    for st in states:
        lst = sorted(per_state[st["code"]], key=lambda b: b["name"])
        fc = dict(type="FeatureCollection", features=[
            dict(type="Feature",
                 properties=dict(name=b["name"], name_source=b["name_source"],
                                 code=b["code"], shape_id=b["shape_id"],
                                 district=b["district"], district_code=b["district_code"],
                                 state=st["name"], state_code=st["code"]),
                 geometry=simplify_geom(b["geom"], TOL_BLOCK))
            for b in lst])
        with open(f"{OUT}/blocks/{st['code']}.geojson", "w", encoding="utf-8") as fh:
            json.dump(fc, fh, separators=(",", ":"))
        written += len(lst)
    stats = dict(n_source=len(feats), n_assigned=written, n_dropped=n_dropped,
                 nearest_state_fallback=n_state_fb, nearest_district_fallback=n_dist_fb)
    return per_state, stats


def main():
    os.makedirs(DIST_DIR, exist_ok=True)
    a1 = json.load(open(ADM1, encoding="utf-8"))
    a2 = json.load(open(ADM2, encoding="utf-8"))
    print(f"loaded {len(a1['features'])} states, {len(a2['features'])} districts")

    states = []
    for f in a1["features"]:
        raw = f["properties"]["shapeName"]
        nm = fold(raw)
        g = f["geometry"]
        states.append(dict(name=nm, name_source=raw, code=code_of(nm), geom=g,
                           bbox=bbox(g), centroid=centroid(g),
                           shape_id=f["properties"].get("shapeID"),
                           iso=f["properties"].get("shapeISO")))
    states.sort(key=lambda s: s["name"])

    # --- assign each district to a state by centroid, bbox-prefiltered ---------
    assigned = {s["code"]: [] for s in states}
    unassigned = 0
    for f in a2["features"]:
        raw = f["properties"]["shapeName"]
        nm = fold(raw)
        g = f["geometry"]
        c = centroid(g)
        if c is None:
            unassigned += 1
            continue
        x, y = c
        hit = None
        for s in states:
            b = s["bbox"]
            if b and b[0] - 0.05 <= x <= b[2] + 0.05 and b[1] - 0.05 <= y <= b[3] + 0.05:
                if point_in_geom(x, y, s["geom"]):
                    hit = s
                    break
        if hit is None:
            # coastal / island centroids can fall just outside a simplified polygon;
            # fall back to the nearest state centroid rather than dropping the district
            hit = min(states, key=lambda s: (s["centroid"][0] - x) ** 2
                      + (s["centroid"][1] - y) ** 2)
            unassigned += 1
        assigned[hit["code"]].append(dict(
            name=nm, name_source=raw, code=code_of(nm), geom=g, bbox=bbox(g), centroid=c,
            shape_id=f["properties"].get("shapeID")))

    # --- write per-state district files (lazy-loaded) --------------------------
    for s in states:
        ds = sorted(assigned[s["code"]], key=lambda d: d["name"])
        fc = {"type": "FeatureCollection",
              "features": [{"type": "Feature",
                            "properties": {"name": d["name"], "code": d["code"],
                                           "state": s["name"], "level": "ADM2"},
                            "geometry": simplify_geom(d["geom"], TOL_DIST)}
                           for d in ds if simplify_geom(d["geom"], TOL_DIST)]}
        with open(f"{DIST_DIR}/{s['code']}.geojson", "w", encoding="utf-8") as fh:
            json.dump(fc, fh, separators=(",", ":"))

    # --- national state outlines ---------------------------------------------
    sfc = {"type": "FeatureCollection",
           "features": [{"type": "Feature",
                         "properties": {"name": s["name"], "code": s["code"],
                                        "level": "ADM1"},
                         "geometry": simplify_geom(s["geom"], TOL_STATE)}
                        for s in states if simplify_geom(s["geom"], TOL_STATE)]}
    with open(f"{OUT}/states_simplified.geojson", "w", encoding="utf-8") as fh:
        json.dump(sfc, fh, separators=(",", ":"))

    # --- ADM4 CD Blocks (optional stage) --------------------------------------
    blocks, bstats = build_blocks(states, assigned)

    # --- compact index (no geometry) -----------------------------------------
    index = dict(
        generated_by="prepare_india_gis.py",
        source=dict(
            name="geoBoundaries gbOpen (wmgeolab), release 9469f09",
            adm1=dict(level="ADM1 (State / Union Territory)", n=len(states),
                      license="Creative Commons Attribution 2.5 India (CC BY 2.5 IN)",
                      attribution="DataMeet India community, Election Commission of India",
                      year_represented=2011, sha256=sha(ADM1)),
            adm2=dict(level="ADM2 (District)",
                      n=sum(len(v) for v in assigned.values()),
                      license="Open Data Commons Open Database License 1.0 (ODbL)",
                      attribution="Pathways Data Pvt. Ltd., lgdirectory.gov.in",
                      year_represented=2021, sha256=sha(ADM2)),
            **(dict(adm4=dict(level="ADM4 (CD Block / sub-district)",
                              n=bstats["n_assigned"],
                              n_source_features=bstats["n_source"],
                              license="Open Data Commons Open Database License 1.0 (ODbL)",
                              attribution="geoBoundaries gbOpen (wmgeolab)",
                              year_represented=2019, sha256=sha(ADM4)))
               if bstats else {}),
            official=False,
            official_note="Openly licensed community/third-party datasets. NOT Survey of "
                          "India and NOT an authoritative statement of national "
                          "boundaries. Disputed areas may not reflect any government's "
                          "official position.",
        ),
        derived=dict(
            district_to_state="computed by centroid point-in-polygon against ADM1; "
                              "geoBoundaries ADM2 carries no parent-state field",
            districts_by_nearest_state_fallback=unassigned,
            **(dict(block_to_state_district="computed by centroid point-in-polygon "
                                            "against ADM1 then ADM2; geoBoundaries ADM4 "
                                            "carries no parent field",
                    blocks_by_nearest_state_fallback=bstats["nearest_state_fallback"],
                    blocks_by_nearest_district_fallback=bstats["nearest_district_fallback"],
                    blocks_dropped_no_name_or_centroid=bstats["n_dropped"])
               if bstats else {}),
            simplification=f"Douglas-Peucker, state tol {TOL_STATE} deg, "
                           f"district tol {TOL_DIST} deg, FOR DISPLAY ONLY",
            forecast_cell_lookup="never uses simplified geometry; always exact "
                                 "coordinates against the verified ECMWF grid",
        ),
        name_display="diacritics folded from the source transliteration; "
                     "name_source keeps the exact string",
        states=[dict(code=s["code"], name=s["name"], name_source=s["name_source"],
                     iso=s["iso"],
                     bbox=s["bbox"], centroid=s["centroid"],
                     n_districts=len(assigned[s["code"]]),
                     n_blocks=(len(blocks[s["code"]]) if blocks else None),
                     districts=[dict(code=d["code"], name=d["name"],
                                     name_source=d["name_source"],
                                     bbox=d["bbox"], centroid=d["centroid"])
                                for d in sorted(assigned[s["code"]],
                                                key=lambda d: d["name"])])
                for s in states],
    )
    with open(f"{OUT}/india_index.json", "w", encoding="utf-8") as fh:
        json.dump(index, fh, separators=(",", ":"))

    tot = sum(len(v) for v in assigned.values())
    print(f"states {len(states)}  districts assigned {tot}  "
          f"(nearest-state fallback {unassigned})")
    print(f"index      {os.path.getsize(f'{OUT}/india_index.json')/1024:.0f} KB")
    print(f"states geo {os.path.getsize(f'{OUT}/states_simplified.geojson')/1024:.0f} KB")
    if bstats:
        print(f"blocks     source {bstats['n_source']}  assigned {bstats['n_assigned']}  "
              f"dropped {bstats['n_dropped']}  "
              f"(nearest-state {bstats['nearest_state_fallback']}, "
              f"nearest-district {bstats['nearest_district_fallback']})")
        bt = sum(os.path.getsize(f"{OUT}/blocks/{s['code']}.geojson") for s in states)
        print(f"block geo  {bt/1024/1024:.1f} MB total across {len(states)} files")
    big = sorted(((os.path.getsize(f'{DIST_DIR}/{s["code"]}.geojson'), s["name"])
                  for s in states), reverse=True)[:3]
    for sz, nm in big:
        print(f"  largest district file: {nm} {sz/1024:.0f} KB")


if __name__ == "__main__":
    main()

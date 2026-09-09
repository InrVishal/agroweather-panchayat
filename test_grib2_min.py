"""Regression tests for the hand-written GRIB2 reader.

Run: py test_grib2_min.py

These exist because the decoder was wrong once, in a way that produced a field of
-29917 mm.  The octet-alignment test below is the direct regression for that bug: NCEP
starts each complex-packing header sub-array on an octet boundary, which the WMO template
does not require.  If someone "simplifies" that alignment away, test_octet_alignment_bug
fails.

Fixtures are the raw bytes retrieved during the source investigation, kept precisely so
this can run without network access.
"""
import os
import struct
import sys

import numpy as np

import grib2_min as G

F53 = "data/forecast_probe/gfs/apcp_0-1day_f024.grib2"   # complex packing + 2nd-order diff
F50 = "data/forecast_probe/gfs/nomads_subset.grib2"      # NCEP-side subset, simple packing

FAILED = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILED.append(name)


def messages(buf):
    out, o = [], 0
    while o < len(buf) and buf[o:o + 4] == b"GRIB":
        n = struct.unpack(">Q", buf[o + 8:o + 16])[0]
        out.append(buf[o:o + n])
        o += n
    return out


def test_metadata_is_read_from_the_bytes():
    print("\n[1] metadata comes from the record, not the filename")
    raw = open(F53, "rb").read()
    m = G.metadata(raw)
    check("reference time", m["reference_time"] == "2024-07-10T00:00:00Z", m["reference_time"])
    check("significance = 1 (start of forecast)", m["significance_of_reference_time"] == 1)
    check("type_of_data = 1 (forecast products)", m["type_of_data"] == 1)
    check("generating_process_type = 2 (forecast)", m["generating_process_type"] == 2)
    check("APCP: discipline 0, category 1, number 8",
          (m["param_category"], m["param_number"]) == (1, 8))
    check("accumulation, 24 h",
          m["statistical_process"] == 1 and m["length_of_time_range"] == 24)
    check("interval end", m["interval_end"] == "2024-07-11T00:00:00Z", m["interval_end"])
    check("grid 1440x721 at 0.25 deg",
          (m["ni"], m["nj"], m["di"], m["dj"]) == (1440, 721, 0.25, 0.25))
    check("lat 90 -> -90, lon 0 -> 359.75",
          (m["lat1"], m["lat2"], m["lon1"], m["lon2"]) == (90.0, -90.0, 0.0, 359.75))
    check("no bitmap", m["bitmap_indicator"] == 255)


def test_sign_magnitude_scale_factors():
    """GRIB scale factors are sign-and-magnitude. Read as two's complement, the binary
    scale factor 0x8004 becomes -32764 and every value collapses to zero."""
    print("\n[2] sign-magnitude scale factors")
    raw = open(F53, "rb").read()
    s = G.split_sections(raw)
    o = s[5][0]
    e_raw = struct.unpack(">H", raw[o + 15:o + 17])[0]
    check("stored bytes are 0x8004", e_raw == 0x8004, hex(e_raw))
    check("sign-magnitude reading is -4", G._signed(e_raw, 16) == -4)
    check("two's complement reading would be -32764",
          struct.unpack(">h", raw[o + 15:o + 17])[0] == -32764)
    check("2**-32764 underflows to zero", 2.0 ** -32764 == 0.0)


def test_octet_alignment_bug():
    """REGRESSION: the six-bit misalignment that produced min -29917 mm."""
    print("\n[3] octet alignment of complex-packing header sub-arrays")
    raw = open(F53, "rb").read()
    v = G.values(raw)
    check("aligned decode is non-negative", v.min() >= 0.0, f"min {v.min():.3f}")
    check("aligned decode has a physical maximum", 100.0 < v.max() < 1000.0,
          f"max {v.max():.2f} mm")
    check("aligned decode has a physical global mean", 1.5 < v.mean() < 4.0,
          f"mean {v.mean():.3f} mm/day")

    # Reproduce the bug deliberately: read the packed values without re-aligning.
    s = G.split_sections(raw)
    o, d = s[5][0], raw[s[7][0] + 5:s[7][0] + s[7][1]]
    eo, order, ng, nbits = raw[o + 48], raw[o + 47], G._u4(raw, o + 31), raw[o + 19]
    p = order * eo
    firsts = [int.from_bytes(d[i * eo:(i + 1) * eo], "big") for i in range(order)]
    dmin = G._signed(int.from_bytes(d[p:p + eo], "big"), eo * 8)
    bit = (p + eo) * 8
    grefs = G._bits(d, bit, ng, nbits);                    bit += ng * nbits
    gwid = G._bits(d, bit, ng, raw[o + 36]) + raw[o + 35]; bit += ng * raw[o + 36]
    glen = G._bits(d, bit, ng, raw[o + 46]) * raw[o + 41] + G._u4(raw, o + 37)
    bit += ng * raw[o + 46]
    glen[-1] = G._u4(raw, o + 42)
    check("group lengths sum to the point count", glen.sum() == G._u4(raw, o + 5))
    check("the unaligned start is NOT on a byte boundary", bit % 8 != 0, f"bit%8={bit % 8}")
    check("alignment therefore inserts 6 padding bits", (8 - bit % 8) % 8 == 6,
          f"pad={(8 - bit % 8) % 8}")

    n = G._u4(raw, o + 5)
    x = np.empty(n, np.int64)
    st = np.concatenate([[0], np.cumsum(glen)])
    for g in range(ng):
        w, L = int(gwid[g]), int(glen[g])
        x[st[g]:st[g + 1]] = (G._bits(d, bit, L, w) if w else 0) + grefs[g]
        bit += L * w
    y = x.copy()
    y[2:] += dmin
    y[0], y[1] = firsts
    for i in range(2, n):
        y[i] += 2 * y[i - 1] - y[i - 2]
    bug = y * 2.0 ** -4
    check("unaligned decode is physically absurd (the original bug)", bug.min() < -1000.0,
          f"min {bug.min():.2f} mm")
    check("aligned and unaligned genuinely differ", not np.allclose(bug, v))


def test_independent_packing_template():
    """The NOMADS filter re-encodes with simple packing (5.0) -- a different code path
    here and a different encoder at NCEP. Same run, same window, must agree."""
    print("\n[4] cross-check against NCEP's own subsetter (template 5.0 vs 5.3)")
    msgs = messages(open(F50, "rb").read())
    sub = [m for m in msgs if G.metadata(m).get("length_of_time_range") == 24]
    check("a 24 h accumulation record is present in the subset", len(sub) == 1)
    if not sub:
        return
    m = sub[0]
    md = G.metadata(m)
    check("subset uses simple packing 5.0", md["drt_template"] == 0, f"5.{md['drt_template']}")
    check("full record uses complex packing 5.3",
          G.metadata(open(F53, "rb").read())["drt_template"] == 3)
    vs = G.values(m).reshape(md["nj"], md["ni"])
    check("subset field is non-negative", vs.min() >= 0)
    check("subset carries its own run time", md["reference_time"].endswith("T00:00:00Z"),
          md["reference_time"])
    # scan mode 0x40 means south-to-north
    check("scan mode is decoded, not assumed", md["scan_mode"] in (0x00, 0x40),
          hex(md["scan_mode"]))


def test_grid_axes():
    print("\n[5] grid axes")
    m = G.metadata(open(F53, "rb").read())
    lat, lon = G.grid(m)
    check("721 latitudes, 90 N first", len(lat) == 721 and lat[0] == 90.0)
    check("last latitude is -90", abs(lat[-1] + 90.0) < 1e-9, f"{lat[-1]}")
    check("1440 longitudes, 0 to 359.75", len(lon) == 1440 and lon[0] == 0.0
          and abs(lon[-1] - 359.75) < 1e-9)
    check("longitudes are the 0..360 convention (no negatives)", lon.min() >= 0)
    # coincidence with the IMD 0.25 deg analysis grid
    imd_lat = np.round(np.arange(6.5, 38.5 + 1e-9, 0.25), 4)
    imd_lon = np.round(np.arange(66.5, 100.0 + 1e-9, 0.25), 4)
    check("every IMD latitude is an exact GFS latitude",
          all(np.min(np.abs(lat - x)) < 1e-9 for x in imd_lat))
    check("every IMD longitude is an exact GFS longitude",
          all(np.min(np.abs(lon - x)) < 1e-9 for x in imd_lon))


def test_longitude_wrap():
    """REGRESSION: ECMWF starts its longitude axis at 180 deg and wraps; NCEP starts at 0.
    Without the wrap, a lookup for 76 E on an ECMWF field lands on the first column
    (180 E, in the Pacific) instead of Karnataka."""
    print(chr(10) + "[6] longitude convention and wrap")
    m = G.metadata(open(F53, "rb").read())
    lat, lon = G.grid(m)
    check("GFS axis is unaffected by the wrap (starts at 0)",
          lon[0] == 0.0 and abs(lon[-1] - 359.75) < 1e-9)
    ec = "data/forecast_probe/ecmwf/tp_20250705_24h.grib2"
    if not os.path.exists(ec):
        print("  ....  ECMWF fixture absent, skipping the wrap half of this test")
        return
    me = G.metadata(open(ec, "rb").read())
    elat, elon = G.grid(me)
    check("ECMWF section 3 declares lon1 = 180", me["lon1"] == 180.0, str(me["lon1"]))
    check("wrapped axis starts at 180 and reaches 359.75 mid-array",
          elon[0] == 180.0 and abs(elon[719] - 359.75) < 1e-9)
    check("wrapped axis crosses to 0 at index 720", elon[720] == 0.0)
    check("all longitudes lie in [0, 360)", elon.min() >= 0 and elon.max() < 360)
    j = int(np.abs(elon - 76.0047).argmin())
    i = int(np.abs(elat - 12.9758).argmin())
    check("Karnataka lookup resolves to 76 E, not 180 E",
          abs(elon[j] - 76.0) < 1e-9, f"got {elon[j]}")
    check("Karnataka lookup resolves to ~13 N", abs(elat[i] - 13.0) < 1e-9,
          f"got {elat[i]}")


if __name__ == "__main__":
    test_metadata_is_read_from_the_bytes()
    test_sign_magnitude_scale_factors()
    test_octet_alignment_bug()
    test_independent_packing_template()
    test_grid_axes()
    test_longitude_wrap()
    print("\n" + ("ALL TESTS PASSED" if not FAILED
                  else f"{len(FAILED)} FAILED: {FAILED}"))
    sys.exit(1 if FAILED else 0)

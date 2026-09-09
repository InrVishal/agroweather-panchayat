"""Minimal GRIB2 reader for GFS 0.25 deg APCP records.

Written by hand rather than via eccodes because (a) no native ecCodes library is
available for Python 3.14 on this machine, and (b) the whole point of this phase is
to read the run time and lead time OUT OF THE FILE rather than trust a filename or
a wrapper.  Supports data representation template 5.3 (complex packing with spatial
differencing), which is what NCEP uses for pgrb2 APCP.

Reference: WMO FM-92 GRIB edition 2, sections 0-8.
"""
import struct
import numpy as np

_u1 = lambda b, o: b[o]
_u2 = lambda b, o: struct.unpack(">H", b[o:o + 2])[0]
_u4 = lambda b, o: struct.unpack(">I", b[o:o + 4])[0]


def _signed(v, nbits):
    """GRIB integers are sign-and-magnitude, not two's complement."""
    top = 1 << (nbits - 1)
    return -(v - top) if v & top else v


def split_sections(raw):
    assert raw[:4] == b"GRIB", "not a GRIB message"
    assert raw[7] == 2, "not GRIB edition 2"
    o, secs = 16, {}
    while raw[o:o + 4] != b"7777":
        ln = _u4(raw, o)
        secs[raw[o + 4]] = (o, ln)
        o += ln
    return secs


def metadata(raw):
    """Everything the provenance record needs, read from the bytes themselves."""
    s = split_sections(raw)
    o = s[1][0]
    ref = dict(year=_u2(raw, o + 12), month=raw[o + 14], day=raw[o + 15],
               hour=raw[o + 16], minute=raw[o + 17], second=raw[o + 18])
    m = dict(centre=_u2(raw, o + 5), master_table=raw[o + 9],
             significance_of_reference_time=raw[o + 11],
             reference_time="%04d-%02d-%02dT%02d:%02d:%02dZ" % tuple(ref.values()),
             type_of_data=raw[o + 20])
    o = s[3][0]
    m.update(n_points=_u4(raw, o + 6), grid_template=_u2(raw, o + 12),
             ni=_u4(raw, o + 30), nj=_u4(raw, o + 34),
             lat1=_signed(_u4(raw, o + 46), 32) / 1e6, lon1=_signed(_u4(raw, o + 50), 32) / 1e6,
             lat2=_signed(_u4(raw, o + 55), 32) / 1e6, lon2=_signed(_u4(raw, o + 59), 32) / 1e6,
             di=_u4(raw, o + 63) / 1e6, dj=_u4(raw, o + 67) / 1e6, scan_mode=raw[o + 71])
    o = s[4][0]
    tmpl = _u2(raw, o + 7)
    m.update(pdt_template=tmpl, param_category=raw[o + 9], param_number=raw[o + 10],
             generating_process_type=raw[o + 11],
             time_range_unit=raw[o + 17], forecast_time=_u4(raw, o + 18))
    if tmpl == 8:
        m.update(interval_end="%04d-%02d-%02dT%02d:%02d:%02dZ" % (
            _u2(raw, o + 34), raw[o + 36], raw[o + 37], raw[o + 38], raw[o + 39], raw[o + 40]),
            n_time_ranges=raw[o + 41], statistical_process=raw[o + 46],
            length_of_time_range_unit=raw[o + 48], length_of_time_range=_u4(raw, o + 49))
    m["drt_template"] = _u2(raw, s[5][0] + 9)
    m["bitmap_indicator"] = raw[s[6][0] + 5]
    return m


def _bits(buf, start_bit, count, width):
    """Extract `count` big-endian bit-fields of `width` bits starting at `start_bit`."""
    if count == 0 or width == 0:
        return np.zeros(count, dtype=np.int64)
    first = start_bit // 8
    last = (start_bit + count * width + 7) // 8
    b = np.unpackbits(np.frombuffer(buf[first:last], dtype=np.uint8))
    off = start_bit - first * 8
    b = b[off:off + count * width].reshape(count, width).astype(np.int64)
    w = (1 << np.arange(width - 1, -1, -1, dtype=np.int64))
    return b @ w


def values(raw):
    """Decode the field to physical units. Returns (ni*nj,) float64 array."""
    s = split_sections(raw)
    o5, _ = s[5]
    n = _u4(raw, o5 + 5)
    drt = _u2(raw, o5 + 9)
    if drt not in (0, 3):
        raise NotImplementedError("data representation template 5.%d" % drt)
    R = struct.unpack(">f", raw[o5 + 11:o5 + 15])[0]
    if drt == 0:                      # simple packing, as used by the NOMADS filter
        E0 = _signed(_u2(raw, o5 + 15), 16)
        D0 = _signed(_u2(raw, o5 + 17), 16)
        nb = raw[o5 + 19]
        o7, ln7 = s[7]
        xs = _bits(raw[o7 + 5:o7 + ln7], 0, n, nb)
        return (R + xs * (2.0 ** E0)) / (10.0 ** D0)
    # GRIB scale factors are sign-and-magnitude: 0x8004 is -4, not -32764.
    E = _signed(_u2(raw, o5 + 15), 16)
    D = _signed(_u2(raw, o5 + 17), 16)
    nbits = raw[o5 + 19]
    ng = _u4(raw, o5 + 31)
    gw_ref, gw_bits = raw[o5 + 35], raw[o5 + 36]
    gl_ref, gl_inc, gl_last, gl_bits = _u4(raw, o5 + 37), raw[o5 + 41], _u4(raw, o5 + 42), raw[o5 + 46]
    order, extra_octets = raw[o5 + 47], raw[o5 + 48]
    if raw[s[6][0] + 5] != 255:
        raise NotImplementedError("bitmapped fields are not supported")

    o7, ln7 = s[7]
    d = raw[o7 + 5:o7 + ln7]

    # 1. extra descriptors: the first `order` values, then the overall minimum
    p, firsts = 0, []
    for _ in range(order):
        firsts.append(int.from_bytes(d[p:p + extra_octets], "big")); p += extra_octets
    dmin = _signed(int.from_bytes(d[p:p + extra_octets], "big"), extra_octets * 8); p += extra_octets

    # NCEP writes each of the three header sub-arrays starting on an octet
    # boundary.  The spec does not require it, so the alignment is applied here
    # explicitly rather than assumed: without it the packed values are read six
    # bits early and the reconstructed field diverges (min -29917 mm).
    align = lambda b: (b + 7) // 8 * 8
    bit = align(p * 8)
    grefs = _bits(d, bit, ng, nbits);           bit = align(bit + ng * nbits)
    gwid = _bits(d, bit, ng, gw_bits) + gw_ref; bit = align(bit + ng * gw_bits)
    glen = _bits(d, bit, ng, gl_bits) * gl_inc + gl_ref
    bit = align(bit + ng * gl_bits)
    glen[-1] = gl_last
    assert glen.sum() == n, (glen.sum(), n)

    # 2. the packed values, group by group (widths vary)
    x = np.empty(n, dtype=np.int64)
    starts = np.concatenate([[0], np.cumsum(glen)])
    for g in range(ng):
        w, L = int(gwid[g]), int(glen[g])
        x[starts[g]:starts[g + 1]] = (_bits(d, bit, L, w) if w else 0) + grefs[g]
        bit += L * w

    # 3. undo spatial differencing
    if order == 1:
        x[0] = firsts[0]
        x[1:] += dmin
        np.cumsum(x, out=x)
    elif order == 2:
        x[2:] += dmin
        x[0], x[1] = firsts[0], firsts[1]
        for i in range(2, n):                       # inherently sequential
            x[i] += 2 * x[i - 1] - x[i - 2]
    elif order != 0:
        raise NotImplementedError("spatial differencing order %d" % order)

    return (R + x * (2.0 ** E)) / (10.0 ** D)


def grid(meta):
    """Latitude / longitude axes implied by section 3 (scan mode 0 = N->S, W->E).

    Longitudes are wrapped into [0, 360).  This matters: NCEP GFS starts its axis at
    0 deg and never wraps, but ECMWF open data starts at 180 deg, so its axis runs
    180 .. 359.75, 0 .. 179.75.  Without the wrap, a lookup for 76 E on an ECMWF field
    lands on the first column (180 E, in the Pacific) instead of Karnataka.
    """
    lat = meta["lat1"] - np.arange(meta["nj"]) * meta["dj"]
    lon = (meta["lon1"] + np.arange(meta["ni"]) * meta["di"]) % 360.0
    return lat, lon

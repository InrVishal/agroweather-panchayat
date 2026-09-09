"""Make the ecCodes binary shipped inside `ecmwflibs` visible to the `eccodes` bindings.

The bindings look for the library through `findlibs`, which does not check inside the
ecmwflibs package on Windows, so the DLL that is already on disk is never found. Setting
ECCODES_HOME (and the DLL search path) before the first import fixes it.

Importing this module gives a working `eccodes` on Python 3.14 with CCSDS/AEC support,
which is what ECMWF GRIB2 (data representation template 5.42) needs.
"""
import os

import ecmwflibs

_P = os.path.dirname(ecmwflibs.__file__)
os.environ.setdefault("ECCODES_HOME", _P)
os.environ.setdefault("ECCODES_DIR", _P)
if _P not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _P + os.pathsep + os.environ.get("PATH", "")
try:
    os.add_dll_directory(_P)
except (AttributeError, OSError):
    pass

import eccodes  # noqa: E402

VERSION = eccodes.codes_get_api_version()


def decode(raw):
    """Return (values 1-D, metadata dict) for a single GRIB message, via ecCodes."""
    h = eccodes.codes_new_from_message(raw)
    try:
        get = lambda k: eccodes.codes_get(h, k)
        m = dict(
            reference_time=f"{get('dataDate'):08d}T{get('dataTime'):04d}Z",
            step=get("step"), stepUnits=eccodes.codes_get_string(h, "stepUnits"),
            stepType=eccodes.codes_get_string(h, "stepType"),
            shortName=eccodes.codes_get_string(h, "shortName"),
            units=eccodes.codes_get_string(h, "units"),
            packingType=eccodes.codes_get_string(h, "packingType"),
            Ni=get("Ni"), Nj=get("Nj"),
            lat1=get("latitudeOfFirstGridPointInDegrees"),
            lon1=get("longitudeOfFirstGridPointInDegrees"),
            lat2=get("latitudeOfLastGridPointInDegrees"),
            lon2=get("longitudeOfLastGridPointInDegrees"),
            di=get("iDirectionIncrementInDegrees"),
            dj=get("jDirectionIncrementInDegrees"),
            typeOfLevel=eccodes.codes_get_string(h, "typeOfLevel"),
            dataType=eccodes.codes_get_string(h, "dataType"),
            centre=eccodes.codes_get_string(h, "centre"),
        )
        try:
            m["validityDate"] = get("validityDate")
            m["validityTime"] = get("validityTime")
        except Exception:
            pass
        return eccodes.codes_get_values(h), m
    finally:
        eccodes.codes_release(h)

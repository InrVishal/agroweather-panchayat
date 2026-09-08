"""Spatial information budget for Karnataka rainfall — how does UNRESOLVED within-cell
variability change with the spatial aggregation scale?

Run: py analysis/spatial_information_budget.py

NO MODEL IS TRAINED HERE.  Nothing is fitted for prediction.  No rainfall is synthesised,
interpolated, or filled.  Every number below is computed from the 1,054 QC-passed gauge
records in data/ksndmc/ksndmc_daily_jjas.npz.

WHAT THIS IS AND IS NOT
-----------------------
This estimates how much rainfall variability exists BETWEEN GAUGES that fall inside the
same box, as the box shrinks.  That is an empirical property of the observation field.

It is NOT a fine-resolution rainfall product, NOT a forecast, and NOT ground truth at any
scale finer than the gauge spacing supports.  A 0.05 deg aggregation of a network whose
median nearest-neighbour spacing is several kilometres does not create 0.05 deg truth --
it mostly creates boxes holding a single gauge, where the within-box deviation is zero BY
CONSTRUCTION rather than because the rainfall was uniform.  That artefact is the single
biggest trap in this analysis, so three estimators are reported side by side:

  naive        mean(w^2) over ALL station-days, w = y_i - mean(y in same box-day).
               This is the quantity that enters the MSE budget.  Singleton boxes push it
               towards zero mechanically.
  multi-gauge  the same, restricted to box-days holding >= 2 gauges.  Honest for the
               population it covers, but that population shrinks as boxes shrink.
  unbiased     pooled sum(w^2) / sum(n-1) over box-days with n >= 2.  Corrects the
               (n-1)/n shrinkage of the plug-in variance.

and the coverage fraction is reported at every scale so a reader can see exactly how much
of the network is still contributing.

The PARTITION-FREE estimator is the semivariogram in part C, which uses gauge PAIRS at
their true separation and never bins anything onto a grid.  It is the defensible answer to
"how much variance lives below scale L", because it does not depend on where the box edges
happen to fall.
"""
import datetime as dt
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from error_decomposition_2025 import load, join, ALIGNMENTS   # noqa: E402

# Aggregation scales, in degrees.  0.25 is the operational NWP scale already tested twice;
# 0.10 and 0.05 bracket the scales quoted for regional / convection-permitting NWP.
SCALES = [0.25, 0.125, 0.10, 0.05, 0.025]

# WGS84, so distances are real rather than "1 degree = 111 km".
_A, _F = 6378137.0, 1 / 298.257223563
_E2 = _F * (2 - _F)


def km_per_degree(lat_deg):
    """Kilometres per degree of latitude and of longitude on WGS84 at a given latitude."""
    p = np.radians(lat_deg)
    s = np.sin(p)
    w = np.sqrt(1 - _E2 * s * s)
    m_lat = np.pi * _A * (1 - _E2) / (180 * w ** 3)         # meridional
    m_lon = np.pi * _A * np.cos(p) / (180 * w)              # parallel
    return m_lat / 1000.0, m_lon / 1000.0


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


# ---------------------------------------------------------------- TASK 1: geometry
def geometry(o):
    lat, lon = o["lat"], o["lon"]
    lo, mid, hi = float(lat.min()), float(lat.mean()), float(lat.max())
    g = {}
    for tag, la in (("south", lo), ("centre", mid), ("north", hi)):
        klat, klon = km_per_degree(la)
        g[tag] = dict(latitude=round(la, 4),
                      cell_ns_km=round(0.25 * klat, 3),
                      cell_ew_km=round(0.25 * klon, 3),
                      cell_area_km2=round(0.25 * klat * 0.25 * klon, 1))

    # measured gauge spacing: nearest-neighbour distance for every gauge
    d = haversine_km(lat[:, None], lon[:, None], lat[None, :], lon[None, :])
    np.fill_diagonal(d, np.inf)
    nn = d.min(1)
    g["gauge_spacing_km"] = dict(
        n_gauges=int(len(lat)),
        nearest_neighbour_min=round(float(nn.min()), 3),
        nearest_neighbour_p25=round(float(np.percentile(nn, 25)), 3),
        nearest_neighbour_median=round(float(np.median(nn)), 3),
        nearest_neighbour_mean=round(float(nn.mean()), 3),
        nearest_neighbour_p75=round(float(np.percentile(nn, 75)), 3),
        nearest_neighbour_p95=round(float(np.percentile(nn, 95)), 3),
        nearest_neighbour_max=round(float(nn.max()), 3),
        measurement="haversine, WGS84 mean radius, from the 1054 QC-passed gauge "
                    "coordinates; measured, not assumed")
    g["distinct_gp_codes"] = int(len(np.unique(o["gp_code"])))
    g["districts"] = int(len(np.unique(o["district"])))
    return g, d, nn


# ------------------------------------------------- TASK 2: scale-resolved budget
def budget_at_scale(J, res):
    """Within-cell statistics when gauges are binned to `res` degrees.

    Three estimators, plus the occupancy diagnostics that say whether each is meaningful.
    """
    # Cells are CENTRE-aligned on multiples of `res`, i.e. a gauge is assigned to its
    # nearest grid point.  This is the same convention the GFS/ECMWF decomposition uses
    # (gi/gj = argmin |gauge - gridpoint|), so the 0.25 deg row below must reproduce the
    # published 83.789 mm^2 exactly.  Using edge-aligned floor() boxes instead shifts every
    # cell by half a cell and gives a different (86.078) answer for the same field.
    ci = np.round(J["lat_st"] / res).astype(np.int64)
    cj = np.round(J["lon_st"] / res).astype(np.int64)
    cellkey = ci * 100003 + cj
    cellday = cellkey * 1000003 + J["dayidx"]
    uk, inv = np.unique(cellday, return_inverse=True)
    cnt = np.bincount(inv)
    obs = J["obs"]
    ybar = (np.bincount(inv, weights=obs) / cnt)[inv]
    w = obs - ybar
    n_at = cnt[inv]                       # gauges in this station's own box-day
    multi = n_at >= 2

    ucell = np.unique(cellkey)
    ss_multi = float((w[multi] ** 2).sum())
    dof = float((cnt[cnt >= 2] - 1).sum())
    klat, klon = km_per_degree(float(J["lat_st"].mean()))

    return dict(
        resolution_deg=res,
        cell_ns_km=round(res * klat, 3),
        cell_ew_km=round(res * klon, 3),
        cell_area_km2=round(res * klat * res * klon, 2),
        n_cells_occupied=int(len(ucell)),
        n_cell_days=int(len(uk)),
        n_station_days=int(len(obs)),
        gauges_per_occupied_cell=round(len(np.unique(J["st"])) / max(len(ucell), 1), 4),
        gauges_per_cellday_mean=round(float(cnt.mean()), 4),
        gauges_per_cellday_max=int(cnt.max()),
        pct_cell_days_singleton=round(100.0 * float((cnt == 1).mean()), 2),
        pct_station_days_in_multigauge_cellday=round(100.0 * float(multi.mean()), 2),
        n_station_days_multigauge=int(multi.sum()),
        # --- the three estimators -------------------------------------------------
        within_mse_naive=float((w ** 2).mean()),
        within_mse_multigauge=float((w[multi] ** 2).mean()) if multi.any() else None,
        within_variance_unbiased=(ss_multi / dof) if dof > 0 else None,
        within_sd_unbiased=(float(np.sqrt(ss_multi / dof)) if dof > 0 else None),
        within_mae_naive=float(np.abs(w).mean()),
        within_mae_multigauge=float(np.abs(w[multi]).mean()) if multi.any() else None,
        dof_multigauge=int(dof),
    )


# --------------------------------------------- TASK 3 backbone: semivariogram
BINS = np.array([0, 2, 4, 6, 8, 10, 12.5, 15, 20, 25, 30, 40, 50, 65, 80, 100.0])


def semivariogram(J, d_all, maxkm=100.0):
    """gamma(h) = 0.5 * E[(y_i - y_j)^2] over same-day gauge pairs at separation h.

    Partition-free: no grid, no interpolation, no fitted model.  Uses only pairs of real
    gauges that both reported on the same day.  This says how much rainfall variance lives
    BELOW a given separation, and unlike the box statistics it does not depend on where box
    edges happen to fall.
    """
    st = J["st"]
    ust = np.unique(st)
    remap = {s: k for k, s in enumerate(ust)}
    sidx = np.array([remap[s] for s in st])
    uday = np.unique(J["dayidx"])
    dremap = {d: k for k, d in enumerate(uday)}
    didx = np.array([dremap[d] for d in J["dayidx"]])

    M = np.full((len(ust), len(uday)), np.nan)
    M[sidx, didx] = J["obs"]
    present = np.isfinite(M)

    sub = d_all[np.ix_(ust, ust)]
    iu, ju = np.triu_indices(len(ust), 1)
    dist = sub[iu, ju]
    keep = dist <= maxkm
    iu, ju, dist = iu[keep], ju[keep], dist[keep]
    b = np.digitize(dist, BINS) - 1

    rows = []
    for c in range(len(BINS) - 1):
        sel = b == c
        if not sel.any():
            continue
        a, z = iu[sel], ju[sel]
        both = present[a] & present[z]
        n = int(both.sum())
        if n == 0:
            continue
        diff = M[a] - M[z]
        sq = np.where(both, diff ** 2, 0.0)
        ab = np.where(both, np.abs(diff), 0.0)
        rows.append(dict(bin_lo_km=float(BINS[c]), bin_hi_km=float(BINS[c + 1]),
                         mean_separation_km=round(float((dist[sel][:, None] * both).sum() / n), 3),
                         n_station_pairs=int(sel.sum()),
                         n_pair_days=n,
                         semivariance_mm2=round(0.5 * float(sq.sum()) / n, 4),
                         rms_difference_mm=round(float(np.sqrt(sq.sum() / n)), 4),
                         mean_abs_difference_mm=round(float(ab.sum() / n), 4)))
    return rows


BANDS = [(0.0, 5.0), (5.0, 10.0), (10.0, 15.0), (15.0, 25.0), (25.0, 40.0)]


def anchored_semivariogram(J, d_all, bands=BANDS):
    """gamma(h) restricted to gauges that have a partner in EVERY distance band.

    Why this exists: the plain semivariogram compares different geography at different
    lags.  Karnataka's densest gauge clusters sit in the Western Ghats, which is also its
    wettest and most variable terrain, so short-lag bins are drawn disproportionately from
    high-variance country and long-lag bins from the drier interior plateau.  That confound
    can make gamma(h) look flat, or even fall with distance, for reasons that have nothing
    to do with spatial correlation.

    Restricting to a common set of ANCHOR gauges -- ones represented at every lag -- makes
    the lags comparable, because the same stations contribute to each band.
    """
    ust = np.unique(J["st"])
    sub = d_all[np.ix_(ust, ust)]
    ok = np.ones(len(ust), bool)
    for lo, hi in bands:
        ok &= ((sub > lo) & (sub <= hi)).any(1)
    anchors = np.where(ok)[0]

    remap = {s: k for k, s in enumerate(ust)}
    sidx = np.array([remap[s] for s in J["st"]])
    uday = np.unique(J["dayidx"])
    dremap = {d: k for k, d in enumerate(uday)}
    M = np.full((len(ust), len(uday)), np.nan)
    M[sidx, np.array([dremap[d] for d in J["dayidx"]])] = J["obs"]
    present = np.isfinite(M)

    rows = []
    for lo, hi in bands:
        ai, aj = np.where((sub[np.ix_(anchors, np.arange(len(ust)))] > lo) &
                          (sub[np.ix_(anchors, np.arange(len(ust)))] <= hi))
        a, z = anchors[ai], aj
        keep = a < z                      # each unordered pair once
        a, z = a[keep], z[keep]
        if len(a) == 0:
            continue
        both = present[a] & present[z]
        n = int(both.sum())
        if n == 0:
            continue
        sq = np.where(both, (M[a] - M[z]) ** 2, 0.0)
        ab = np.where(both, np.abs(M[a] - M[z]), 0.0)
        dd = sub[a, z]
        rows.append(dict(band_lo_km=lo, band_hi_km=hi,
                         mean_separation_km=round(float((dd[:, None] * both).sum() / n), 3),
                         n_station_pairs=int(len(a)), n_pair_days=n,
                         semivariance_mm2=round(0.5 * float(sq.sum()) / n, 4),
                         rms_difference_mm=round(float(np.sqrt(sq.sum() / n)), 4),
                         mean_abs_difference_mm=round(float(ab.sum() / n), 4)))
    return rows, dict(n_anchor_gauges=int(len(anchors)),
                      n_gauges_in_sample=int(len(ust)),
                      bands_km=[list(b) for b in bands],
                      method="gauges with at least one partner in every distance band; "
                             "the same anchors contribute to every band, so lags are "
                             "geographically comparable")


def anchored_ratio_profile(J, d_all, bands, n_boot=400, seed=20260908):
    """Ratio gamma(h) / gamma(longest band), with day-bootstrap confidence intervals.

    The RATIO is the quantity this analysis relies on, not the absolute level.  The anchor
    gauges sit in the densest parts of the network, which in Karnataka means the Western
    Ghats -- wetter and more variable than the state as a whole -- so their absolute
    semivariance is not representative.  Their lag-to-lag ratio is, because the same
    stations appear at every lag.

    Resampling is over DAYS, not over pairs: pairs sharing a day are strongly dependent
    (one storm drives them all), so a pair-level bootstrap would badly understate the
    uncertainty.
    """
    ust = np.unique(J["st"])
    sub = d_all[np.ix_(ust, ust)]
    ok = np.ones(len(ust), bool)
    for lo, hi in bands:
        ok &= ((sub > lo) & (sub <= hi)).any(1)
    anchors = np.where(ok)[0]

    remap = {s: k for k, s in enumerate(ust)}
    uday = np.unique(J["dayidx"])
    dremap = {d: k for k, d in enumerate(uday)}
    M = np.full((len(ust), len(uday)), np.nan)
    M[np.array([remap[s] for s in J["st"]]),
      np.array([dremap[d] for d in J["dayidx"]])] = J["obs"]
    present = np.isfinite(M)

    per_band = []
    for lo, hi in bands:
        mask = (sub > lo) & (sub <= hi)
        a, z = np.where(mask)
        keep = (a < z) & np.isin(a, anchors)
        a, z = a[keep], z[keep]
        both = present[a] & present[z]
        sq = np.where(both, (M[a] - M[z]) ** 2, 0.0)
        per_band.append((sq.sum(0), both.sum(0), float(sub[a, z].mean())))  # per-day sums

    rng = np.random.default_rng(seed)
    nd = len(uday)
    prof, boots = [], np.empty((n_boot, len(bands)))
    for b in range(n_boot):
        pick = rng.integers(0, nd, nd)
        for k, (s, c, _) in enumerate(per_band):
            boots[b, k] = 0.5 * s[pick].sum() / max(c[pick].sum(), 1)
    ref = len(bands) - 1
    ratios = boots / boots[:, [ref]]
    for k, (lo, hi) in enumerate(bands):
        s, c, hm = per_band[k]
        point = 0.5 * s.sum() / max(c.sum(), 1)
        pref = 0.5 * per_band[ref][0].sum() / max(per_band[ref][1].sum(), 1)
        prof.append(dict(band_lo_km=lo, band_hi_km=hi,
                         mean_separation_km=round(hm, 3),
                         n_pair_days=int(c.sum()),
                         semivariance_mm2=round(point, 4),
                         ratio_to_longest_band=round(point / pref, 4),
                         ratio_ci95=[round(float(np.percentile(ratios[:, k], 2.5)), 4),
                                     round(float(np.percentile(ratios[:, k], 97.5)), 4)]))
    seps = np.array([p[2] for p in per_band])
    return prof, boots, seps, dict(n_anchor_gauges=int(len(anchors)),
                      n_gauges_in_sample=int(len(ust)),
                      n_days=int(nd), n_bootstrap=n_boot,
                      bootstrap_unit="day (whole-day resampling, because pairs sharing a "
                                     "day are driven by the same weather and are not "
                                     "independent)")


# mean separation of two points drawn uniformly at random in a square of side L.
# (Robbins' constant / 3 for the unit square.)
MEAN_SEP_UNIT_SQUARE = 0.5214054331


def projected_budget(boots, seps, sides_km, measured_within_025, ref_side_km,
                     total_mse_ref, total_mse_label):
    """Project the MEASURED 0.25 deg within-cell term to other cell sizes.

    Method, and its one assumption, stated plainly:

      For two points uniform in a square of side L the mean separation is 0.5214 L, and the
      variance of a point about its cell mean is gamma at that separation.  So the within-
      cell variance for cell side L scales as gamma(0.5214 L).  The RATIO
      gamma(0.5214 L) / gamma(0.5214 L_ref) is taken from the anchored profile -- where the
      same gauges contribute at every lag -- and multiplied onto the MEASURED 0.25 deg
      within-cell MSE.  Only the ratio comes from the anchor gauges; the absolute level
      comes from the full network, so the Ghats bias in the anchor set does not propagate.

    Uncertainty is propagated through the same day-bootstrap replicates, so the interval
    reflects the fact that 121 monsoon days is a modest sample of storm geometries.

    THIS IS NOT A FORECAST RESULT.  It says how the OBSERVED field's variance partitions by
    scale.  It does not assert that any forecast at resolution L attains it -- a real model
    resolves less than its grid spacing suggests.  Every number here is therefore an UPPER
    BOUND on what refining the forecast grid could reclassify.
    """
    h_ref = MEAN_SEP_UNIT_SQUARE * ref_side_km
    order = np.argsort(seps)
    s = seps[order]
    rows = []
    for L in sides_km:
        h = MEAN_SEP_UNIT_SQUARE * L
        r = np.array([np.interp(h, s, b[order]) / np.interp(h_ref, s, b[order])
                      for b in boots])
        point = float(np.median(r))
        lo, hi = np.percentile(r, [2.5, 97.5])
        proj = measured_within_025 * point
        reclaimed = measured_within_025 - proj
        rows.append(dict(
            cell_side_km=round(L, 2),
            mean_intra_cell_separation_km=round(h, 3),
            below_shortest_measured_lag=bool(h < s[0]),
            ratio_to_reference=round(point, 4),
            ratio_ci95=[round(float(lo), 4), round(float(hi), 4)],
            projected_within_cell_mse_mm2=round(proj, 3),
            projected_within_cell_mse_ci95=[round(measured_within_025 * float(lo), 3),
                                            round(measured_within_025 * float(hi), 3)],
            within_cell_mse_reclassified_mm2=round(reclaimed, 3),
            pct_of_reference_total_mse=round(100.0 * reclaimed / total_mse_ref, 3),
            pct_of_reference_total_mse_ci95=[
                round(100.0 * measured_within_025 * (1 - float(hi)) / total_mse_ref, 3),
                round(100.0 * measured_within_025 * (1 - float(lo)) / total_mse_ref, 3)],
        ))
    return dict(reference_cell_side_km=round(ref_side_km, 2),
                measured_within_cell_mse_mm2=round(measured_within_025, 4),
                reference_total_mse_mm2=total_mse_ref,
                reference_total_mse_source=total_mse_label,
                interpretation="UPPER BOUND on the within-cell MSE a finer forecast grid "
                               "could reclassify as resolved. Not an achievable skill "
                               "figure, and not comparable to R_oos.",
                by_cell_side=rows)


def projected_within_variance(vgram, sides_km):
    """Expected within-cell variance for a square cell of side L, read off gamma(h).

    For two points uniform in a square of side L the mean separation is 0.5214 L, and the
    expected squared difference between them is 2*gamma at that separation; the variance
    about the cell mean is half of that, i.e. gamma itself.  So the estimate is simply
    gamma(0.5214 L), linearly interpolated between measured lags.

    This is an ESTIMATE from the observed pair statistics.  It is not a measurement of any
    forecast, and it does not assert that a forecast at resolution L would achieve it.
    """
    h = np.array([r["mean_separation_km"] for r in vgram])
    g = np.array([r["semivariance_mm2"] for r in vgram])
    order = np.argsort(h)
    h, g = h[order], g[order]
    out = []
    for L in sides_km:
        hh = MEAN_SEP_UNIT_SQUARE * L
        out.append(dict(cell_side_km=round(L, 2),
                        mean_intra_cell_separation_km=round(hh, 2),
                        gamma_at_that_separation_mm2=round(float(np.interp(hh, h, g)), 3),
                        extrapolated=bool(hh < h[0] or hh > h[-1])))
    return out


# ------------------------------------------------------ TASK 1: administrative scale
# VERIFIED administrative statistics, not estimates.
KARNATAKA_AREA_KM2 = 191791.0        # standard official figure for the state's area
KARNATAKA_GRAMA_PANCHAYATS = 6022    # CAG of India ATIR 2019 & 2020, Chapter I, sourced to
                                     # RDPR Annual Report 2018-19; the figure 6,022 recurs
                                     # in five separate tables of that report.
KARNATAKA_TALUK_PANCHAYATS = 176
KARNATAKA_ZILLA_PANCHAYATS = 30


def administrative_scale(geo, o):
    """Ratio between the 0.25 deg forecast cell and the Gram Panchayat.

    NO PANCHAYAT POLYGONS ARE USED OR FABRICATED.  Authoritative GP boundary geometry was
    not available to this analysis, so no per-Panchayat area is claimed.  What is computed
    is the STATE MEAN area implied by two verified scalars -- state area and GP count --
    and its equivalent square side.  Real Panchayats vary widely around that mean; the mean
    is sufficient for an order-of-magnitude scale ratio and nothing more is claimed from it.

    One known bias is stated rather than hidden: Grama Panchayats cover the RURAL area
    only, so dividing the whole state area by the GP count slightly OVERSTATES the mean GP
    area, and therefore slightly UNDERSTATES the number of Panchayats per forecast cell.
    """
    mean_gp_km2 = KARNATAKA_AREA_KM2 / KARNATAKA_GRAMA_PANCHAYATS
    cell_km2 = geo["centre"]["cell_area_km2"]
    return dict(
        karnataka_area_km2=KARNATAKA_AREA_KM2,
        grama_panchayats=KARNATAKA_GRAMA_PANCHAYATS,
        taluk_panchayats=KARNATAKA_TALUK_PANCHAYATS,
        zilla_panchayats=KARNATAKA_ZILLA_PANCHAYATS,
        source="CAG of India, Annual Technical Inspection Report 2019 & 2020, Chapter I "
               "(Grama Panchayats in Karnataka), sourced to RDPR Annual Report 2018-19",
        evidence_class="VERIFIED ADMINISTRATIVE STATISTIC",
        mean_gp_area_km2=round(mean_gp_km2, 3),
        mean_gp_equivalent_square_side_km=round(float(np.sqrt(mean_gp_km2)), 3),
        forecast_cell_area_km2=cell_km2,
        panchayats_per_025deg_cell=round(cell_km2 / mean_gp_km2, 2),
        area_ratio_cell_to_gp=round(cell_km2 / mean_gp_km2, 2),
        gauges_available=int(len(o["lat"])),
        distinct_gp_codes_with_a_gauge=int(len(np.unique(o["gp_code"]))),
        pct_of_gps_with_a_qc_passed_gauge=round(
            100.0 * len(np.unique(o["gp_code"])) / KARNATAKA_GRAMA_PANCHAYATS, 2),
        polygons_used=False,
        caveat="GPs cover rural area only, so this OVERSTATES mean GP area and "
               "UNDERSTATES Panchayats per cell. No GP polygon geometry was used, "
               "fabricated, or inferred.")


def main():
    daily, runs, lat, lon, o, s_i, s_date, s_rain, gi, gj = load()

    # Exactly the sample used by the GFS/ECMWF lead-1 decomposition, so the 0.25 deg
    # within-cell figure below MUST reproduce the published 83.789 mm^2.
    J = join(daily, runs, 1, 1, s_i, s_date, s_rain, gi, gj)
    J["lat_st"] = o["lat"][J["st"]]
    J["lon_st"] = o["lon"][J["st"]]
    d0 = min(J["date"])
    J["dayidx"] = np.array([(x - d0).days for x in J["date"]], np.int64)

    print(f"sample: {len(J['obs'])} station-days, {len(np.unique(J['st']))} gauges, "
          f"{len(np.unique(J['dayidx']))} days")

    geo, d_all, nn = geometry(o)
    print("\n0.25 deg cell geometry (WGS84):")
    for k in ("south", "centre", "north"):
        g = geo[k]
        print(f"  {k:7s} {g['latitude']:7.3f}N  {g['cell_ns_km']:.2f} x "
              f"{g['cell_ew_km']:.2f} km = {g['cell_area_km2']:.0f} km2")
    gs = geo["gauge_spacing_km"]
    print(f"  gauge nearest-neighbour spacing: median {gs['nearest_neighbour_median']:.2f} km, "
          f"mean {gs['nearest_neighbour_mean']:.2f}, "
          f"p25 {gs['nearest_neighbour_p25']:.2f}, p75 {gs['nearest_neighbour_p75']:.2f}, "
          f"p95 {gs['nearest_neighbour_p95']:.2f}")

    adm = administrative_scale(geo, o)
    print(chr(10) + "administrative scale (Task 1):")
    print(f"  Karnataka {adm['karnataka_area_km2']:.0f} km2, "
          f"{adm['grama_panchayats']} Grama Panchayats  [{adm['evidence_class']}]")
    print(f"  mean GP area {adm['mean_gp_area_km2']:.2f} km2 "
          f"(equivalent square side {adm['mean_gp_equivalent_square_side_km']:.2f} km)")
    print(f"  0.25 deg cell {adm['forecast_cell_area_km2']:.0f} km2 -> "
          f"{adm['panchayats_per_025deg_cell']:.1f} Panchayats per forecast cell")
    print(f"  gauges {adm['gauges_available']} in "
          f"{adm['distinct_gp_codes_with_a_gauge']} distinct GPs = "
          f"{adm['pct_of_gps_with_a_qc_passed_gauge']:.1f}% of the state's GPs")

    print("\nscale-resolved within-cell budget (JJAS 2025, IMD alignment, lead-1 sample):")
    print(f"{'res':>7} {'km':>6} {'cells':>6} {'cellday':>8} {'g/cd':>6} {'%multi':>7} "
          f"{'naive':>9} {'multi':>9} {'unbiased':>9}")
    scales = []
    for res in SCALES:
        b = budget_at_scale(J, res)
        scales.append(b)
        print(f"{res:7.3f} {b['cell_ns_km']:6.1f} {b['n_cells_occupied']:6d} "
              f"{b['n_cell_days']:8d} {b['gauges_per_cellday_mean']:6.2f} "
              f"{b['pct_station_days_in_multigauge_cellday']:7.1f} "
              f"{b['within_mse_naive']:9.3f} "
              f"{(b['within_mse_multigauge'] if b['within_mse_multigauge'] is not None else float('nan')):9.3f} "
              f"{(b['within_variance_unbiased'] if b['within_variance_unbiased'] is not None else float('nan')):9.3f}")

    print("\nsemivariogram (partition-free, same-day gauge pairs):")
    rows = semivariogram(J, d_all)
    print(f"{'h_km':>8} {'pairdays':>10} {'gamma':>10} {'rmsdiff':>9} {'meanabs':>9}")
    for r in rows:
        print(f"{r['mean_separation_km']:8.2f} {r['n_pair_days']:10d} "
              f"{r['semivariance_mm2']:10.3f} {r['rms_difference_mm']:9.3f} "
              f"{r['mean_abs_difference_mm']:9.3f}")

    print("\nanchored semivariogram (same gauges contribute to every band):")
    arows, ameta = anchored_semivariogram(J, d_all)
    print(f"  anchor gauges {ameta['n_anchor_gauges']} of {ameta['n_gauges_in_sample']}")
    print(f"{'h_km':>8} {'pairdays':>10} {'gamma':>10} {'rmsdiff':>9} {'meanabs':>9}")
    for r in arows:
        print(f"{r['mean_separation_km']:8.2f} {r['n_pair_days']:10d} "
              f"{r['semivariance_mm2']:10.3f} {r['rms_difference_mm']:9.3f} "
              f"{r['mean_abs_difference_mm']:9.3f}")

    # Ratio profile with bootstrap CIs, under two band definitions.  The second is coarser
    # and therefore admits far more anchor gauges; if the two disagree, the profile is an
    # artefact of which 49 gauges happen to be closely paired.
    profiles, keep_boots = {}, {}
    for tag, bands in (("primary", BANDS),
                       ("wide_bands", [(0.0, 6.0), (6.0, 12.0), (12.0, 20.0), (20.0, 35.0)])):
        pr, boots, seps, pm = anchored_ratio_profile(J, d_all, bands)
        profiles[tag] = dict(bands=[list(b) for b in bands], meta=pm, profile=pr)
        keep_boots[tag] = (boots, seps)
        print(f"\nratio profile [{tag}] — {pm['n_anchor_gauges']} anchor gauges, "
              f"{pm['n_bootstrap']} day-bootstraps")
        for r in pr:
            lo, hi = r["ratio_ci95"]
            print(f"  h={r['mean_separation_km']:6.2f} km  gamma {r['semivariance_mm2']:8.2f}"
                  f"  ratio {r['ratio_to_longest_band']:.3f}  95% CI [{lo:.3f}, {hi:.3f}]")

    # ECMWF is the better of the two verified 0.25 deg forecasts, so its total MSE is the
    # correct denominator for "what could a finer grid still be worth".
    ECMWF_TOTAL_MSE = 268.830
    boots, seps = keep_boots["wide_bands"]
    measured_025 = [s for s in scales if s["resolution_deg"] == 0.25][0]
    budget = projected_budget(boots, seps,
                              [s["cell_ns_km"] for s in scales],
                              measured_025["within_mse_naive"],
                              measured_025["cell_ns_km"],
                              ECMWF_TOTAL_MSE,
                              "ECMWF IFS 0.25 deg lead-1, JJAS 2025 "
                              "(analysis/ECMWF_ERROR_DECOMPOSITION_2025.json)")
    print(chr(10) + "PROJECTED within-cell budget by forecast cell size (UPPER BOUND):")
    print(f"  measured 0.25 deg within-cell MSE = "
          f"{budget['measured_within_cell_mse_mm2']:.3f} mm2 "
          f"({100*budget['measured_within_cell_mse_mm2']/ECMWF_TOTAL_MSE:.1f}% of ECMWF total)")
    print(f"{'side_km':>8} {'h_km':>7} {'ratio':>7} {'proj_mse':>9} {'reclaim':>8} "
          f"{'%oftotal':>9} {'95% CI':>18}")
    for r in budget["by_cell_side"]:
        lo, hi = r["pct_of_reference_total_mse_ci95"]
        flag = " *below shortest measured lag" if r["below_shortest_measured_lag"] else ""
        print(f"{r['cell_side_km']:8.1f} {r['mean_intra_cell_separation_km']:7.2f} "
              f"{r['ratio_to_reference']:7.3f} {r['projected_within_cell_mse_mm2']:9.3f} "
              f"{r['within_cell_mse_reclassified_mm2']:8.3f} "
              f"{r['pct_of_reference_total_mse']:8.2f}%  [{lo:5.2f}, {hi:5.2f}]{flag}")

    proj = projected_within_variance(arows, [s["cell_ns_km"] for s in scales])
    print("\nprojected within-cell variance by cell side (from the anchored variogram):")
    for p in proj:
        print(f"  {p['cell_side_km']:6.1f} km cell -> mean pair separation "
              f"{p['mean_intra_cell_separation_km']:5.2f} km -> gamma "
              f"{p['gamma_at_that_separation_mm2']:8.3f} mm2"
              f"{'  (EXTRAPOLATED)' if p['extrapolated'] else ''}")

    out = dict(
        generated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        script="analysis/spatial_information_budget.py",
        model_trained=False,
        observation_source="NWDP Rainfall Manual Daily Karnataka (KSNDMC), QC-passed",
        sample=dict(station_days=int(len(J["obs"])),
                    gauges=int(len(np.unique(J["st"]))),
                    days=int(len(np.unique(J["dayidx"]))),
                    season="JJAS 2025",
                    alignment=ALIGNMENTS[1]["name"]),
        geometry=geo,
        administrative_scale=adm,
        scales=scales,
        semivariogram=rows,
        anchored_semivariogram=arows,
        anchored_semivariogram_meta=ameta,
        projected_within_variance_by_cell_side=proj,
        ratio_profiles=profiles,
        projected_budget=budget,
        semivariogram_note="gamma(h) = 0.5 * mean over same-day gauge pairs of "
                           "(y_i - y_j)^2. Partition-free. No interpolation, no fitted "
                           "model, no synthetic data.")
    with open("analysis/spatial_information_budget.json", "w") as fh:
        json.dump(out, fh, indent=1)
    print("\nwrote analysis/spatial_information_budget.json")


if __name__ == "__main__":
    main()

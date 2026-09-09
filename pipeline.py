"""
The downscaling pipeline and the station-level validator.

Flow:
    district 5-day forecast (LIVE)
        -> standardise
        -> GeoGraphAttention over the real district/station geography
        -> per-station point estimate
        -> StationMDNHead -> probabilistic output
        -> AgrometAdvisoryMapper -> advisory text

Validation is against AWS/ARG point observations, at station resolution, and
is always reported alongside the honest baseline (the raw district forecast
handed to the station unchanged). A downscaler that cannot beat that baseline
has not earned its place, and the report says so explicitly.
"""
from __future__ import annotations

import math

import numpy as np

from imd_gateway import to_float
from model_live import GeoGraphAttention, StationMDNHead

from train_model import haversine


# ---------------------------------------------------------------------------
# Record tidying
# ---------------------------------------------------------------------------
def clean_forecast_records(records, ledger=None):
    """Coerce a normalised district-forecast record set into usable numbers."""
    out = []
    dropped = 0
    for r in records:
        lat, lon = to_float(r.get("latitude")), to_float(r.get("longitude"))
        days = [to_float(r.get(f"rain_day{d}")) for d in range(1, 6)]
        days = [d for d in days if d is not None]
        if not r.get("district") or lat is None or lon is None or not days:
            dropped += 1
            continue
        out.append({
            "district": str(r["district"]).strip(),
            "state": (str(r.get("state")).strip() if r.get("state") else None),
            "lat": lat, "lon": lon,
            "daily_mm": days,
            "total_mm": float(sum(days)),
            "date": r.get("date"),
        })
    if dropped and ledger:
        ledger.warn(f"dropped {dropped} forecast record(s) missing "
                    f"district/lat/lon/rainfall -- check field_map in "
                    f"imd_endpoints.py")
    return out


def clean_station_records(records, ledger=None):
    out, dropped = [], 0
    for r in records:
        lat, lon = to_float(r.get("latitude")), to_float(r.get("longitude"))
        rain = to_float(r.get("rainfall_mm"))
        sid = r.get("station_id") or r.get("station_name")
        if sid is None or lat is None or lon is None or rain is None:
            dropped += 1
            continue
        out.append({
            "station_id": str(sid),
            "station_name": str(r.get("station_name") or sid),
            "station_type": (str(r.get("station_type")).upper()
                             if r.get("station_type") else "UNKNOWN"),
            "district": (str(r["district"]).strip() if r.get("district") else None),
            "state": (str(r["state"]).strip() if r.get("state") else None),
            "lat": lat, "lon": lon,
            "obs_time": r.get("obs_time"),
            "rainfall_mm": rain,
        })
    if dropped and ledger:
        ledger.warn(f"dropped {dropped} station record(s) missing "
                    f"id/lat/lon/rainfall -- check field_map in "
                    f"imd_endpoints.py")
    return out


# ---------------------------------------------------------------------------
# Downscaler
# ---------------------------------------------------------------------------
class LiveDownscaler:
    """
    Applies the historically-fitted GAT attention operator to a live forecast
    field defined on a new (district or station) graph.

    What transfers from training, and what does not, is enforced here:
      * GAT params  -> transfer (dimensionless, act on a standardised field)
      * ridge/MDN mm-scale params -> do NOT transfer to 5-day forecast units
    """

    def __init__(self, artifacts, ledger=None, k_neighbours=5):
        self.z = artifacts
        self.ledger = ledger
        self.k = k_neighbours
        self.gat_params = np.asarray(artifacts["gat_params"], dtype=float)
        self.hist_subdivisions = [str(s) for s in artifacts["subdivisions"]]
        self.hist_coords = np.asarray(artifacts["coords"], dtype=float)
        self.gat = None
        self.attention_self_weight = None
        self.untrained = bool(artifacts["_untrained"][0]) if "_untrained" in (
            artifacts.files if hasattr(artifacts, "files") else artifacts) else False
        self.assumed_spread = (float(artifacts["_assumed_spread"][0])
                               if self.untrained else None)
        self.mdn = StationMDNHead(k=int(artifacts["mdn_k"][0]))

    # -- historical relative spread, used only as a labelled fallback -------
    def historical_relative_spread(self) -> float:
        """
        Median (residual sigma / mean annual rainfall) across subdivisions, from
        the historical MDN. A dimensionless number, so it can be carried onto a
        forecast of different magnitude -- but it is an assumption, not a
        measurement, and everything downstream labels it TRANSFERRED.
        """
        if self.untrained:
            # No fitted MDN exists. Return the documented placeholder rather
            # than pretending a number was derived from the historical data.
            if self.ledger:
                self.ledger.assumed(
                    "mdn", f"relative spread = {self.assumed_spread:.2f} "
                    f"(PLACEHOLDER, not derived from any data)",
                    detail="artifacts have no fitted MDN; run "
                           "`validate --refit-uncertainty` against real AWS/ARG "
                           "observations to replace this with a measurement")
            return self.assumed_spread
        stds = np.asarray(self.z["mdn_stds"], dtype=float)
        weights = np.asarray(self.z["mdn_weights"], dtype=float)
        # weighted mean sigma per node
        sigma = (stds * weights).sum(axis=1)
        coef = np.asarray(self.z["ridge_coef"], dtype=float)
        inter = np.asarray(self.z["ridge_intercept"], dtype=float)
        typical = np.abs(inter) + np.abs(coef)          # ~annual mm scale per node
        rel = sigma / np.maximum(typical, 1.0)
        return float(np.median(rel[np.isfinite(rel)]))

    # -- graph + attention -------------------------------------------------
    def build_graph(self, coords, names):
        self.gat = GeoGraphAttention.build_from_coords(
            coords, k=self.k, n_features=1, node_names=names)
        self.gat.load_trained(self.gat_params)
        self.gat.self_check()          # fast path == inherited forward()
        if self.ledger:
            self.ledger.derived(
                "graph", f"k-NN geography graph: {len(coords)} nodes, "
                f"{int(self.gat.adj.sum() // 2)} edges (haversine, k={self.k})",
                detail="node coordinates are real; edges computed here")
            if self.untrained:
                self.ledger.assumed(
                    "gat_params",
                    f"GAT parameters W=I, a=0, self_bias="
                    f"{self.gat.self_bias:.1f} -- these are train_model.py's "
                    f"INITIALISATION values, NOT fitted ones",
                    detail="model_artifacts.npz predates the weight-saving "
                           "change, so no fitted GAT exists. Retrain to replace "
                           "this with the real operator.")
            else:
                self.ledger.historical(
                    "gat_params",
                    f"GAT attention parameters W/a/self_bias "
                    f"(self_bias={self.gat.self_bias:.3f})",
                    detail="fitted on IMD 1901-2017 training years")
        return self.gat

    def attend(self, values):
        """Run the attention operator on a standardised copy of the field."""
        v = np.asarray(values, dtype=float)
        mu, sd = float(v.mean()), float(v.std())
        sd = sd if sd > 1e-9 else 1.0
        zs = ((v - mu) / sd).reshape(-1, 1)
        attended, attn = self.gat.forward(zs)
        self.diagnose_attention(attn)
        return attended.flatten() * sd + mu, attn

    def diagnose_attention(self, attn):
        """
        Report how much the attention operator actually redistributes.

        This matters and is easy to miss. fit_gat() in train_model.py starts
        from self_bias=8.0 -- deliberately, so the optimiser begins near "trust
        your own node" rather than uniform neighbour-mixing. If training left
        the bias high, softmax over the k+1 candidates puts essentially all
        mass on the diagonal and the operator is an identity map: the
        downscaled field will equal the input field, and station MAE will equal
        the raw-forecast baseline exactly. That is a legitimate outcome of
        training, but it must be visible, not silently mistaken for skill.
        """
        self_w = float(np.mean(np.diag(attn)))
        off = 1.0 - self_w
        self.attention_self_weight = self_w
        msg = (f"attention self-weight = {self_w * 100:.1f}% "
               f"(neighbours {off * 100:.1f}%)")
        if self.ledger:
            self.ledger.derived("attention", msg,
                                detail="fraction of each node's attention mass "
                                       "on itself vs its geographic neighbours")
            if self_w > 0.98:
                self.ledger.warn(
                    "GAT attention is effectively an IDENTITY map "
                    f"(self-weight {self_w * 100:.1f}%). The downscaled field "
                    "will be almost identical to the raw district forecast, so "
                    "station MAE will match the baseline. The "
                    f"{'assumed' if self.untrained else 'trained'} "
                    f"self_bias={self.gat.self_bias:.2f} is what causes this -- "
                    "re-fit the GAT on district/station-resolution data before "
                    "claiming the downscaling step adds skill.")
        return self_w

    # -- district -> station ------------------------------------------------
    def predict_stations(self, forecasts, stations):
        """
        Produce a point estimate at each station.

        Step 1: build the graph over station locations, seeded with the forecast
                of the nearest district (real haversine nearest neighbour).
        Step 2: let the trained attention operator redistribute that field --
                this is the downscaling step, and it is what can beat the
                nearest-district baseline.
        Returns (predictions, baseline, attn, meta).
        """
        if not forecasts or not stations:
            raise ValueError("need both forecast and station records")

        f_coords = np.array([[f["lat"], f["lon"]] for f in forecasts])
        s_coords = np.array([[s["lat"], s["lon"]] for s in stations])
        f_total = np.array([f["total_mm"] for f in forecasts])

        # nearest district per station (real geography)
        d = haversine(s_coords[:, 0][:, None], s_coords[:, 1][:, None],
                      f_coords[:, 0][None, :], f_coords[:, 1][None, :])
        nearest = np.argmin(d, axis=1)
        nearest_km = d[np.arange(len(stations)), nearest]
        baseline = f_total[nearest]          # raw district forecast at station

        self.build_graph(s_coords, [s["station_name"] for s in stations])
        pred, attn = self.attend(baseline)
        pred = np.maximum(pred, 0.0)         # rainfall cannot be negative

        meta = {
            "nearest_district": [forecasts[i]["district"] for i in nearest],
            "nearest_km": nearest_km,
            "daily_mm": [forecasts[i]["daily_mm"] for i in nearest],
        }
        return pred, baseline, attn, meta

    # -- uncertainty --------------------------------------------------------
    def attach_uncertainty(self, predictions, station_residuals=None):
        """
        Calibrate the MDN. If real station residuals are supplied (from a past
        verified window) the mixture is fit on them -- that is the honest path.
        Otherwise fall back to transferred historical relative spread.
        """
        mode = "transferred"
        self.uncertainty_fit_report = None
        if station_residuals is not None:
            fitted, too_few = 0, 0
            min_n = max(4, 2 * self.mdn.k)
            for i, res in enumerate(station_residuals):
                if self.mdn.fit_station_residuals(i, res):
                    fitted += 1
                else:
                    too_few += 1
            self.uncertainty_fit_report = {
                "fitted": fitted, "too_few": too_few, "min_points": min_n}
            if fitted:
                mode = "station-observations"
                if self.ledger:
                    self.ledger.derived(
                        "mdn", f"MDN mixture fit on REAL AWS/ARG residuals at "
                        f"{fitted} station(s)",
                        detail="uncertainty is calibrated at station resolution")
            elif self.ledger:
                self.ledger.warn(
                    f"MDN refit SKIPPED at all {too_few} station(s): each needs "
                    f"at least {min_n} residuals to fit a {self.mdn.k}-component "
                    f"mixture, and none had that many. Widen the grouping (by "
                    f"state instead of district) or pool several forecast dates, "
                    f"then re-run. Uncertainty stays TRANSFERRED.")

        if mode == "transferred":
            rel = self.historical_relative_spread()
            for i, p in enumerate(predictions):
                sigma = max(rel * max(p, 1.0), 1.5)
                # two components: a 'near forecast' mode and a heavier-tail mode,
                # mirroring the k=2 structure the historical MDN was fit with
                self.mdn.set_transferred_spread(
                    i, sigma_mm=[sigma * 0.7, sigma * 1.8],
                    weights=[0.7, 0.3], offsets=[0.0, 0.35 * max(p, 1.0)])
            if self.ledger and not self.untrained:
                self.ledger.historical(
                    "mdn", f"MDN spread TRANSFERRED from historical residuals "
                    f"(relative sigma = {rel:.3f})",
                    detail="NOT calibrated at station level -- run "
                           "`run_live.py validate` with observations to fix")
        return mode


# ---------------------------------------------------------------------------
# Station-level validation
# ---------------------------------------------------------------------------
def _crps_mixture(mix, y, lo=None, hi=None, n=800):
    """
    CRPS for a Gaussian mixture, by numerical integration of
        int (F(x) - 1{x >= y})^2 dx
    Exact enough at n=800 for reporting to 2 decimals.
    """
    means = [m for _, m, _ in mix]
    stds = [s for _, _, s in mix]
    lo = min(min(means) - 6 * max(stds), y) if lo is None else lo
    hi = max(max(means) + 6 * max(stds), y) if hi is None else hi
    xs = np.linspace(lo, hi, n)
    F = np.zeros_like(xs)
    for w, m, s in mix:
        F += w * 0.5 * (1.0 + np.vectorize(math.erf)((xs - m) / (s * math.sqrt(2) + 1e-12)))
    H = (xs >= y).astype(float)
    return float(np.trapezoid((F - H) ** 2, xs))


def validate_against_stations(predictions, baseline, observations, mdn=None,
                              station_names=None, is_fixture=False):
    """
    Real MAE / RMSE at AWS/ARG station resolution, plus the baseline the
    downscaler has to beat, plus probabilistic scores when an MDN is supplied.
    """
    pred = np.asarray(predictions, dtype=float)
    base = np.asarray(baseline, dtype=float)
    obs = np.asarray(observations, dtype=float)
    ok = np.isfinite(pred) & np.isfinite(obs) & np.isfinite(base)
    pred, base, obs = pred[ok], base[ok], obs[ok]
    n = len(obs)
    if n == 0:
        raise ValueError("no overlapping station predictions/observations")

    err, berr = pred - obs, base - obs
    res = {
        "n_stations": n,
        "is_fixture": is_fixture,
        "mae": float(np.mean(np.abs(err))),
        "rmse": float(np.sqrt(np.mean(err ** 2))),
        "bias": float(np.mean(err)),
        "baseline_mae": float(np.mean(np.abs(berr))),
        "baseline_rmse": float(np.sqrt(np.mean(berr ** 2))),
        "baseline_name": "raw district forecast at station (no downscaling)",
        "obs_mean": float(np.mean(obs)),
        "obs_max": float(np.max(obs)),
        "corr": (float(np.corrcoef(pred, obs)[0, 1])
                 if n > 2 and np.std(pred) > 0 and np.std(obs) > 0 else float("nan")),
    }
    res["mae_skill_vs_baseline"] = (
        1.0 - res["mae"] / res["baseline_mae"] if res["baseline_mae"] > 0 else float("nan"))

    if mdn is not None:
        idx = np.where(ok)[0]
        crps, inside80, inside50 = [], 0, 0
        for k, i in enumerate(idx):
            try:
                p10 = mdn.quantile(i, pred[k], 0.10)
                p90 = mdn.quantile(i, pred[k], 0.90)
                p25 = mdn.quantile(i, pred[k], 0.25)
                p75 = mdn.quantile(i, pred[k], 0.75)
                mix = mdn.mixture(i, pred[k])
            except KeyError:
                continue
            crps.append(_crps_mixture(mix, obs[k]))
            inside80 += int(p10 <= obs[k] <= p90)
            inside50 += int(p25 <= obs[k] <= p75)
        if crps:
            res["crps"] = float(np.mean(crps))
            res["coverage_80"] = inside80 / len(crps)
            res["coverage_50"] = inside50 / len(crps)
            res["calibration"] = mdn.calibrated_on or "uncalibrated"

    res["residuals"] = err
    res["station_names"] = ([station_names[i] for i in np.where(ok)[0]]
                            if station_names else None)
    return res


def print_validation(res):
    print("\n" + "=" * 78)
    print("STATION-LEVEL VALIDATION  (AWS/ARG point observations as ground truth)")
    print("=" * 78)
    if res["is_fixture"]:
        print("!! FIXTURE RUN -- the 'observations' below are synthetic. These")
        print("!! numbers measure the plumbing, NOT model skill. Do not quote them.")
        print("-" * 78)
    print(f"Stations scored          : {res['n_stations']}")
    print(f"Observed rainfall        : mean {res['obs_mean']:.1f} mm, "
          f"max {res['obs_max']:.1f} mm")
    print()
    print(f"  Downscaled GAT+MDN     MAE {res['mae']:8.2f} mm     "
          f"RMSE {res['rmse']:8.2f} mm")
    print(f"  Baseline               MAE {res['baseline_mae']:8.2f} mm     "
          f"RMSE {res['baseline_rmse']:8.2f} mm")
    print(f"    baseline = {res['baseline_name']}")
    print(f"  Bias (pred - obs)      {res['bias']:+.2f} mm")
    print(f"  Correlation            {res['corr']:.3f}")
    skill = res["mae_skill_vs_baseline"]
    verdict = ("downscaling ADDS skill" if skill > 0.01 else
               "downscaling adds NOTHING over the raw district forecast"
               if skill > -0.01 else "downscaling is WORSE than the raw forecast")
    print(f"  MAE skill vs baseline  {skill * 100:+.1f}%   -> {verdict}")
    if "crps" in res:
        print()
        print(f"  Probabilistic (MDN, calibration={res['calibration']}):")
        print(f"    CRPS                 {res['crps']:.2f} mm  (lower is better)")
        print(f"    80% interval covers  {res['coverage_80'] * 100:.0f}% of "
              f"observations  (target 80%)")
        print(f"    50% interval covers  {res['coverage_50'] * 100:.0f}% of "
              f"observations  (target 50%)")
        if res["calibration"] == "transferred":
            print("    NOTE: spread was TRANSFERRED from historical residuals, so")
            print("          coverage far from target is expected until refit.")
    print("=" * 78)

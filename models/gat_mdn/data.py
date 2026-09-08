"""
Data loading + graph construction for the GAT+MDN JJAS-2025 experiment.

SIH26074 hackathon research prototype.

DATA (all real, verified, read-only):
  * data/sih26074/ecmwf/jjas2025_cum_lead{1..7}.npz  -- ECMWF IFS 0.25 deg cubes
                                                         (122 runs, 129x135), sha256
                                                         verified in manifest_lead*.json
  * data/ksndmc/ksndmc_daily_jjas.npz               -- real Karnataka 2025 gauges

Only lead-1 daily rainfall from the same verified join is used as the forecast.  All
additional forecast "state" features are derived from the verified cubes themselves and
are strictly causal:
  * spatial_sd   -- SD of the lead-1 forecast field over the 3x3 neighbourhood (same run)
  * crossmodel   -- |GFS - ECMWF| for the same cell and valid day (both 00 UTC)
  * tendency     -- |forecast(T+1) - forecast(T)| from the same run
The 'vintage' predictor used in heteroscedastic_baseline.py is intentionally dropped here
because only lead-1 is used for the point model (it needs lead-2..7, which are genuine on
this cube but change the semantics); the model's sigma head may use the spatial/crossmodel
features. See the experiment for exactly which columns are passed.

NO Panchayat / station / block / district identifier is used as a model input.  Terrain is
per-station and is a legitimate static physical predictor.  The graph is built from
geography (distance) + terrain (elevation difference) + cell identity ONLY.
"""
from __future__ import annotations

import datetime as dt

import numpy as np

ECMWF_CUBE = "data/sih26074/ecmwf/jjas2025_cum_lead{lead}.npz"
OBS = "data/ksndmc/ksndmc_daily_jjas.npz"
SPLIT = dt.date(2025, 8, 1)          # train Jun-Jul, test Aug-Sep
LEADS = [1, 2, 3, 4, 5, 6, 7]


def _load_obs():
    o = np.load(OBS, allow_pickle=True)
    m = o["obs_year"] == 2025
    st = o["obs_station"][m]
    date = np.array([dt.date(2025, 1, 1) + dt.timedelta(days=int(d) - 1)
                     for d in o["obs_doy"][m]])
    rain = o["obs_rain"][m].astype(np.float64)
    return o, st, date, rain


def _load_ecmwf():
    cubes = {L: np.load(ECMWF_CUBE.format(lead=L), allow_pickle=False)["cum_precip_mm"]
             .astype(np.float64) for L in LEADS}
    z1 = cubes[1]
    return cubes


def _gfs_daily():
    # GFS lead-1 on the same axes for the crossmodel feature (read-only, real archive).
    g = np.load("data/sih26074/gfs/jjas2025_cum.npz", allow_pickle=False)
    return g["cum_precip_mm"].astype(np.float64)


def build_dataset():
    """Return a dict of aligned, real station-days.

    Fields (all per-station-day, length N):
      obs, fc, cell_i, cell_j, date (dt.date), st (station index into o),
      train (bool: date < SPLIT), fc_state (columns below), lat, lon, elev,
      and the forecast-state matrix X_state.
    Also returns station-level metadata + a geography/terrain graph.
    """
    o, st, date, rain = _load_obs()
    cubes = _load_ecmwf()
    e1 = cubes[1]                          # lead-1 cumulative == daily rainfall
    lat, lon = np.load(ECMWF_CUBE.format(lead=1), allow_pickle=False)["lat"], \
        np.load(ECMWF_CUBE.format(lead=1), allow_pickle=False)["lon"]

    # map gauge date -> forecast run index (lead-1, UTC-day-shift matching the project's
    # shift_1 convention used throughout the decomposition)
    runs = [dt.date.fromisoformat(str(r))
            for r in np.load(ECMWF_CUBE.format(lead=1), allow_pickle=False)["run_date"]]
    rmap = {d + dt.timedelta(days=1): k for k, d in enumerate(runs)}   # gauge_date idx
    k = np.array([rmap.get(d, -1) for d in date])
    ok = k >= 0
    st, date, rain = st[ok], date[ok], rain[ok]
    k = k[ok]

    # cell index for each observation's station
    gi = np.abs(o["lat"][:, None] - lat[None, :]).argmin(1)
    gj = np.abs(o["lon"][:, None] - lon[None, :]).argmin(1)
    ci, cj = gi[st], gj[st]

    fc = e1[k, ci, cj]

    # forecast-state features
    pad = np.pad(e1, ((0, 0), (1, 1), (1, 1)), mode="edge")
    stack = np.stack([pad[:, a:a + e1.shape[1], b:b + e1.shape[2]]
                      for a in range(3) for b in range(3)], axis=0)
    spatial_sd = stack.std(axis=0)[k, ci, cj]

    gfs = _gfs_daily()
    g_k = np.array([rmap.get(d, -1) for d in date])
    crossmodel = np.abs(gfs[g_k, 0, ci, cj] - fc)

    e2 = cubes[2] - cubes[1]              # lead-2 daily from the same run
    tendency = np.abs(e2[k, ci, cj] - fc)

    train = np.array([d < SPLIT for d in date])
    fc_state = np.column_stack([fc, spatial_sd, crossmodel, tendency])
    state_names = ["P", "spatial_sd", "crossmodel", "tendency"]

    ds = dict(
        obs=rain, fc=fc, cell_i=ci.astype(np.int32), cell_j=cj.astype(np.int32),
        date=date, st=st.astype(np.int32), train=train,
        fc_state=fc_state, state_names=state_names,
        # station-level
        sta_lat=o["lat"], sta_lon=o["lon"], sta_elev=o["elev_mean"],
        sta_cell_i=gi, sta_cell_j=gj,
        cell_lat=lat, cell_lon=lon,
        sta_terrain=np.column_stack([
            o["elev_mean"], o["elev_std"], o["elev_relief"], o["slope_mag"],
            o["laplacian"], o["grad_e"], o["grad_n"]]),
        terrain_names=["elev_mean", "elev_std", "elev_relief", "slope_mag",
                       "laplacian", "grad_e", "grad_n"],
    )
    return ds


def build_graph(ds):
    """Geography + terrain graph over the stations that appear in the sample.

    Node ids are the GLOBAL station indices (into sta_lat etc.), so `st` in the dataset
    can index directly.  Only stations present in the sample get edges, so every node has
    defined features.  Edge attributes: [dist_km/50, elev_diff/500, same_cell_flag].
    """
    ids = np.unique(ds["st"])                       # in-sample station indices
    n = len(ids)
    dlat = ds["sta_lat"][ids][:, None] - ds["sta_lat"][ids][None, :]
    dlon = (ds["sta_lon"][ids][:, None] - ds["sta_lon"][ids][None, :]) * \
        np.cos(np.radians(ds["sta_lat"][ids][:, None]))
    d = np.sqrt(dlat ** 2 + dlon ** 2) * 111.32
    np.fill_diagonal(d, np.inf)
    src, dst, attr = [], [], []
    same_cell = ds["sta_cell_i"][ids][:, None] == ds["sta_cell_i"][ids][None, :]
    k_nn = 8
    for i in range(n):
        nb = list(np.argsort(d[i])[:k_nn])
        nb += [j for j in np.nonzero(same_cell[i])[0] if j != i and j not in nb]
        for j in nb:
            src.append(ids[j])
            dst.append(ids[i])
            attr.append([d[i, j] / 50.0,
                         (ds["sta_elev"][ids[j]] - ds["sta_elev"][ids[i]]) / 500.0,
                         1.0 if same_cell[i, j] else 0.0])
    ei = np.array([src, dst], dtype=np.int64)
    ea = np.array(attr, dtype=np.float32)
    return ei, ea


def station_node_features(ds, X):
    """Aggregate per-row feature matrix X (length N) to station-node means [n_st, d].

    The matrix is sized to the full station metadata (length of sta_lat) so node ids
    (global station indices) index it directly.  Nodes absent from the sample stay 0
    and are not part of the graph.
    """
    n_st = len(ds["sta_lat"])
    F = np.zeros((n_st, X.shape[1]))
    C = np.zeros(n_st)
    np.add.at(F, ds["st"], X)
    np.add.at(C, ds["st"], 1.0)
    return F / np.maximum(C, 1)[:, None]

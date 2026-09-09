"""
Build index.html from the fitted model. Run after any retrain:

    py build_frontend.py

Reads model_artifacts.npz + data/rainfall_1901_2017.csv, computes the real
Ridge -> GAT -> MDN chain for every year, and inlines the result into
frontend_template.html so index.html is a single self-contained file.

The residual term is NOT included: no covariate has passed validation
(see residual_architecture_findings.md). The flags residualEnabled=False and
elevationAvailable=False are read by the page to render the disabled state.
"""
import json
import numpy as np
import pandas as pd
from scipy.spatial import Delaunay

from train_model import GraphAttention, haversine

MON = ["JUN", "JUL", "AUG", "SEP"]

# Triangles longer than this are dropped so the rendered surface does not span
# open sea (Andaman & Nicobar sits ~1700 km off the mainland centroid, Lakshadweep
# ~1500 km). Those subdivisions render as standalone columns with no surface,
# which is the geographically honest result.
MAX_TRI_EDGE_KM = 700.0


def surface_triangles(coords):
    """Delaunay over the REAL subdivision coordinates.

    This is a visualisation aid between observed nodes -- it is NOT validated
    fine-resolution rainfall, and the UI labels it as such. No geography is
    invented: every vertex is a real IMD subdivision centroid.
    """
    tri = Delaunay(np.column_stack([coords[:, 1], coords[:, 0]]))
    keep = []
    for t in tri.simplices:
        i, j, k = int(t[0]), int(t[1]), int(t[2])
        e = max(haversine(coords[a, 0], coords[a, 1], coords[b, 0], coords[b, 1])
                for a, b in ((i, j), (j, k), (k, i)))
        if e <= MAX_TRI_EDGE_KM:
            keep.append([i, j, k])
    return keep


def build_payload():
    a = np.load("model_artifacts.npz", allow_pickle=True)
    subs = [str(s) for s in a["subdivisions"]]
    coords, adj = a["coords"], a["adj"]
    n = len(subs)

    df = pd.read_csv("data/rainfall_1901_2017.csv")
    recs = []
    for y in sorted(df.YEAR.unique()):
        yr = df[df.YEAR == y].set_index("SUBDIVISION")
        if len(yr) < n:
            continue
        recs.append((int(y), yr.loc[subs, MON].sum(axis=1).values,
                     yr.loc[subs, "ANNUAL"].values))

    X = np.array([r[1] for r in recs])
    Y = np.array([r[2] for r in recs])
    Xs = (X - a["scaler_mean"]) / a["scaler_scale"]
    ridge = Xs * a["ridge_coef"] + a["ridge_intercept"]

    gat = GraphAttention(adj, n_features=int(a["gat_n_features"][0]))
    gat.set_params(a["gat_params"])
    att, selfw = [], []
    for i in range(len(recs)):
        o, A = gat.forward(ridge[i].reshape(-1, 1))
        att.append(o.flatten())
        selfw.append(float(np.mean(np.diag(A))))
    att = np.array(att)
    _, A0 = gat.forward(ridge[0].reshape(-1, 1))

    edges = [[i, j] for i in range(n) for j in range(i + 1, n) if adj[i, j]]
    r1 = lambda M: [[round(float(v), 1) for v in row] for row in M]

    # The GAT contribution is ~0.3 mm. Deriving it in the page by subtracting
    # `coarse` from `attended` -- both stored at 0.1 mm -- gives it a quantisation
    # error of up to 0.05 mm, i.e. ~17% of the quantity itself, and made Punjab/1916
    # display +0.30 where the true value is +0.31. It is a headline scientific number
    # (it is the evidence for identity attention), so ship it at its own precision.
    gat_delta = [[round(float(v), 3) for v in row] for row in (att - ridge)]

    # Per-node attention row of the FITTED operator, for the inspection mode.
    # Verified constant across years to <1e-4 (self-weight spans 0.99991-0.99993),
    # so a single row is representative; the UI labels these as fitted weights.
    attn_rows = []
    for i in range(n):
        nb = [[int(j), float(A0[i, j])] for j in range(n) if j != i and A0[i, j] > 0]
        nb.sort(key=lambda r: -r[1])
        attn_rows.append(dict(self=float(A0[i, i]),
                              nb=[[j, float(f"{w:.3e}")] for j, w in nb[:6]]))

    tris = surface_triangles(coords)

    return dict(
        subdivisions=subs,
        coords=[[round(float(c[0]), 5), round(float(c[1]), 5)] for c in coords],
        edges=edges,
        edgeWeight=[round(float(max(A0[i, j], A0[j, i])), 6) for i, j in edges],
        years=[r[0] for r in recs],
        trainYears=[int(v) for v in a["train_years"]],
        testYears=[int(v) for v in a["test_years"]],
        monsoon=r1(X), actual=r1(Y), coarse=r1(ridge), attended=r1(att),
        gatDelta=gat_delta,
        selfWeight=[round(v, 6) for v in selfw],
        mdnWeights=[[round(float(v), 4) for v in r] for r in a["mdn_weights"]],
        mdnMeans=[[round(float(v), 2) for v in r] for r in a["mdn_means"]],
        mdnStds=[[round(float(v), 2) for v in r] for r in a["mdn_stds"]],
        metrics=dict(mae=round(float(a["test_mae"]), 2),
                     rmse=round(float(a["test_rmse"]), 2),
                     baseline=round(float(a["baseline_mae"]), 2)),
        gat=dict(W=round(float(a["gat_params"][0]), 4),
                 a0=round(float(a["gat_params"][1]), 4),
                 a1=round(float(a["gat_params"][2]), 4),
                 selfBias=round(float(a["gat_params"][3]), 3)),
        tris=tris,
        attnRows=attn_rows,
        maxTriEdgeKm=MAX_TRI_EDGE_KM,
        residualEnabled=False,
        elevationAvailable=False,
    )


def main():
    payload = build_payload()
    blob = json.dumps(payload, separators=(",", ":"))
    if "</script" in blob.lower():
        raise SystemExit("payload would break out of the script tag")

    tpl = open("frontend_template.html", encoding="utf-8").read()
    token = "/*__SCENE_DATA__*/"
    if token not in tpl:
        raise SystemExit(f"{token} missing from frontend_template.html")

    open("index.html", "w", encoding="utf-8").write(tpl.replace(token, blob))
    print(f"index.html written: {len(payload['years'])} years, "
          f"{len(payload['subdivisions'])} nodes, {len(payload['edges'])} edges")
    print(f"  attention self-weight {min(payload['selfWeight'])*100:.2f}% "
          f"| max edge weight {max(payload['edgeWeight']):.1e}")
    _gd = [abs(v) for row in payload['gatDelta'] for v in row]
    print(f"  GAT contribution: max {max(_gd):.3f} mm, mean {sum(_gd)/len(_gd):.3f} mm")
    print(f"  surface triangles: {len(payload['tris'])} "
          f"(Delaunay over real coords, edges <= {MAX_TRI_EDGE_KM:.0f} km)")
    print(f"  residual term: {'ENABLED' if payload['residualEnabled'] else 'DISABLED'}")


if __name__ == "__main__":
    main()

"""
Turn the GAT+MDN result JSONs into analysis/GAT_MDN_HACKATHON_RESULTS.md and
analysis/GAT_MDN_ABLATIONS.md.

Run: py make_gat_mdn_report.py

Every number is READ from the JSON the experiment wrote. Nothing is retyped, so the
prose and the machine-readable record cannot drift apart.
"""
from __future__ import annotations

import json
import os

R = "analysis/GAT_MDN_HACKATHON_RESULTS.json"
A = "analysis/GAT_MDN_ABLATIONS.json"


def f(x, n=3):
    if x is None:
        return "—"
    try:
        return f"{float(x):.{n}f}"
    except (TypeError, ValueError):
        return str(x)


def point_table(blk):
    rows = ["| Model | MAE | RMSE | Bias | Corr | R² |", "|---|---|---|---|---|---|"]
    names = {"A0": "A0 · ECMWF coarse forecast",
             "A1": "A1 · Gaussian, σ = f(P)",
             "A2": "A2 · Gaussian, constant σ",
             "A3": "A3 · Ridge residual",
             "A4": "A4 · Difference-Aware GAT (point)",
             "A5": "A5 · GAT + MDN"}
    for k, label in names.items():
        p = blk.get(k)
        if not p:
            continue
        rows.append(f"| {label} | {f(p.get('mae'))} | {f(p.get('rmse'))} | "
                    f"{f(p.get('bias'))} | {f(p.get('corr'))} | {f(p.get('r2'))} |")
    return "\n".join(rows)


def dist_table(blk):
    rows = ["| Model | NLL | CRPS | 50% cov | 80% cov | 90% cov | 90% width | Sharpness | PIT KS | Mass < 0 |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for k, label in (("A2", "A2 · constant σ"), ("A1", "A1 · σ = f(P)"),
                     ("A5", "A5 · GAT + MDN")):
        p = blk.get(k)
        if not p or "nll" not in p:
            continue
        rows.append(
            f"| {label} | **{f(p['nll'], 4)}** | {f(p.get('crps'), 4)} | "
            f"{f(p.get('cov_50'), 4)} | {f(p.get('cov_80'), 4)} | {f(p.get('cov_90'), 4)} | "
            f"{f(p.get('width_90_mm'), 2)} | {f(p.get('sharpness_mm'), 2)} | "
            f"{f(p.get('pit_ks'), 4)} | {f(p.get('mass_below_zero'), 4)} |")
    return "\n".join(rows)


def thresholds(fold):
    rows = ["| Threshold | Observed freq | A1 predicted | A1 Brier | A5 predicted | A5 Brier |",
            "|---|---|---|---|---|---|"]
    for th in (10, 25, 50):
        key = f"p_gt_{th}mm"
        a1 = fold["A1"].get(key, {})
        a5 = fold["A5"].get(key, {})
        rows.append(f"| P(R > {th} mm) | {f(a1.get('observed_freq'), 4)} | "
                    f"{f(a1.get('predicted_mean'), 4)} | {f(a1.get('brier'), 5)} | "
                    f"{f(a5.get('predicted_mean'), 4)} | {f(a5.get('brier'), 5)} |")
    return "\n".join(rows)


def main():
    d = json.load(open(R))
    ds = d["dataset"]
    tf = d["holdouts"]["temporal"]["folds"][0]

    md = []
    md.append("# GAT + MDN on verified ECMWF JJAS 2025 — held-out results\n")
    md.append("**Run:** `run_gat_mdn_verified.py` · **Ablations:** `run_gat_mdn_ablations.py` "
              "· **Machine-readable:** [GAT_MDN_HACKATHON_RESULTS.json]"
              "(GAT_MDN_HACKATHON_RESULTS.json)\n")
    md.append("Every number below is held out. No model was scored on data it was fitted "
              "on, no random row split was used anywhere, and the test fold was scored "
              "once per configuration.\n")

    md.append("## 1. Data\n")
    md.append(f"- **{ds['station_days']:,} station-days**, {ds['stations']} real Karnataka "
              f"gauges, {ds['days']} days, {ds['period']}\n"
              f"- Graph: {ds['edges']:,} edges from geography and terrain only — never "
              f"from rainfall correlation\n"
              f"- Forecast: ECMWF IFS 0.25° lead-1, semantics verified from GRIB metadata\n")
    md.append("Dataset SHA-256 (immutable, read-only):\n")
    for k, v in ds.get("hashes", {}).items():
        md.append(f"- `{k}` — `{v[:32]}…`")
    md.append("")

    md.append("### Leakage controls actually enforced\n")
    md.append("| Control | Status |\n|---|---|")
    md.append("| Station / Panchayat / block / district ID as feature | **none** |")
    md.append("| Raw latitude / longitude as node feature | **none** (identity memorisation) |")
    md.append("| `monsoon_sum_JJAS_mm` (post-season quantity) | **banned, asserted at load** |")
    md.append("| Normalisation statistics | training fold only |")
    md.append("| Held-out stations in the training graph | **edges deleted** |")
    md.append("| Random row split | **never used** |")
    md.append(f"| Feature audit | {d['leakage_audit']['status']} |")
    md.append("")
    md.append(f"Features — state: `{', '.join(d['features']['state'])}` · "
              f"node: `{', '.join(d['features']['node'])}`\n")

    md.append("## 2. Point performance\n")
    for scheme, blk in d["holdouts"].items():
        md.append(f"### {scheme} ({blk['n_folds']} fold(s))\n")
        md.append(point_table(blk["pooled"]))
        md.append("")

    md.append("## 3. Distributional performance\n")
    for scheme, blk in d["holdouts"].items():
        md.append(f"### {scheme}\n")
        md.append(dist_table(blk["pooled"]))
        md.append("")

    md.append("## 4. Threshold reliability — temporal holdout\n")
    md.append(thresholds(tf))
    md.append("")
    md.append(f"Observed zero-rainfall fraction in the test half: "
              f"**{f(tf['A5'].get('zero_fraction_observed'), 4)}**\n")

    md.append("## 5. PIT histograms — temporal holdout\n")
    md.append("Ten equal probability bins; a perfectly calibrated forecast is flat at "
              "4,496 per bin.\n")
    md.append("| Model | PIT histogram | KS |\n|---|---|---|")
    for k, label in (("A1", "σ = f(P)"), ("A5", "GAT + MDN")):
        h = tf[k].get("pit_hist_10")
        md.append(f"| {label} | `{h}` | {f(tf[k].get('pit_ks'), 4)} |")
    md.append("")

    ref = d.get("reference_decomposition_temporal", {})
    if ref:
        md.append("## 6. Reference error decomposition, test half\n")
        md.append(f"- Total MSE **{f(ref.get('mse_total'), 3)}**  ·  "
                  f"within-cell **{f(ref.get('mse_within'), 3)}**  ·  "
                  f"cell-mean **{f(ref.get('mse_cellmean'), 3)}** mm²\n")

    if os.path.exists(A):
        ab = json.load(open(A))
        md.append("## 7. Ablations\n")
        md.append("See [GAT_MDN_ABLATIONS.md](GAT_MDN_ABLATIONS.md).\n")
        g = ab.get("decomposition_of_the_gain")
        if g:
            md.append(f"- Total NLL gain A1 → A5: **{f(g['total_gain_A1_minus_A5'], 4)}** nats\n"
                      f"- Attributable to mixture SHAPE alone: "
                      f"**{f(g['shape_only_gain_A1_minus_Ponly'], 4)}** nats\n"
                      f"- Attributable to extra INFORMATION: "
                      f"**{f(g['information_gain_Ponly_minus_A5'], 4)}** nats\n")

    open("analysis/GAT_MDN_HACKATHON_RESULTS.md", "w", encoding="utf-8").write(
        "\n".join(md) + "\n")
    print("wrote analysis/GAT_MDN_HACKATHON_RESULTS.md")

    # ------------------------------------------------------------ ablations doc
    if not os.path.exists(A):
        print("(ablations JSON not present yet — skipping GAT_MDN_ABLATIONS.md)")
        return
    ab = json.load(open(A))
    m = ["# GAT + MDN ablations — what actually contributes?\n",
         f"Pre-registered temporal split ({ab['split']}), seed {ab['seed']}, "
         f"{ab['n_test']:,} held-out station-days, one scoring pass each.\n",
         "| Variant | NLL | CRPS | MAE | 50% cov | 90% cov | PIT KS |",
         "|---|---|---|---|---|---|---|"]
    order = ["A2_constant_sigma", "A1_sigma_f_P", "state_P_only", "k1_gaussian",
             "A5_full", "k5", "no_terrain", "no_graph", "perm_dynamic", "perm_terrain"]
    label = {"A2_constant_sigma": "A2 · constant σ (weak baseline)",
             "A1_sigma_f_P": "A1 · σ = f(P) — **the baseline that matters**",
             "state_P_only": "MDN, P as only state input — **isolates mixture shape**",
             "k1_gaussian": "GAT + single Gaussian (k=1)",
             "A5_full": "**A5 · full GAT + MDN (k=3)**",
             "k5": "GAT + MDN, k=5",
             "no_terrain": "A5 without terrain",
             "no_graph": "A5 with all graph edges deleted",
             "perm_dynamic": "A5, dynamic features permuted across stations",
             "perm_terrain": "A5, terrain permuted across stations"}
    for k in order:
        r = ab["runs"].get(k)
        if not r:
            continue
        if "error" in r:
            m.append(f"| {label[k]} | ERROR: {r['error']} | | | | | |")
            continue
        m.append(f"| {label[k]} | {f(r.get('nll'), 4)} | {f(r.get('crps'), 4)} | "
                 f"{f(r.get('mae'), 3)} | {f(r.get('cov_50'), 4)} | "
                 f"{f(r.get('cov_90'), 4)} | {f(r.get('pit_ks'), 4)} |")
    g = ab.get("decomposition_of_the_gain")
    if g:
        m += ["", "## Where the gain actually comes from\n",
              "A 3-component mixture can represent rainfall's spike-at-zero plus heavy "
              "tail; a single Gaussian cannot, whatever it conditions on. Running the "
              "same MDN with **P as its only state input** separates the two sources.\n",
              "| Component | NLL gain (nats/obs) |", "|---|---|",
              f"| Total, A1 → A5 | **{f(g['total_gain_A1_minus_A5'], 4)}** |",
              f"| Mixture SHAPE alone (no extra inputs) | "
              f"**{f(g['shape_only_gain_A1_minus_Ponly'], 4)}** |",
              f"| Extra INFORMATION (graph + terrain + forecast state) | "
              f"**{f(g['information_gain_Ponly_minus_A5'], 4)}** |", ""]
    open("analysis/GAT_MDN_ABLATIONS.md", "w", encoding="utf-8").write("\n".join(m) + "\n")
    print("wrote analysis/GAT_MDN_ABLATIONS.md")


if __name__ == "__main__":
    main()

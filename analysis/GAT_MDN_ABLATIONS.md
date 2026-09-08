# GAT + MDN ablations — what actually contributes?

Pre-registered temporal split (temporal Jun-Jul -> Aug-Sep), seed 42, 44,957 held-out station-days, one scoring pass each.

| Variant | NLL | CRPS | MAE | 50% cov | 90% cov | PIT KS |
|---|---|---|---|---|---|---|
| A2 · constant σ (weak baseline) | 4.1312 | 7.1352 | 7.516 | 0.8309 | 0.9599 | 0.2564 |
| A1 · σ = f(P) — **the baseline that matters** | 3.6969 | 5.8295 | 7.516 | 0.8626 | 0.9577 | 0.2490 |
| MDN, P as only state input — **isolates mixture shape** | 2.6094 | 5.2545 | 8.001 | 0.4506 | 0.9258 | 0.1118 |
| GAT + single Gaussian (k=1) | 4.4917 | 5.8795 | 7.978 | 0.7021 | 0.9391 | 0.2175 |
| **A5 · full GAT + MDN (k=3)** | 2.7752 | 5.0576 | 7.682 | 0.4847 | 0.9217 | 0.0239 |
| GAT + MDN, k=5 | 2.7073 | 5.0527 | 7.578 | 0.4636 | 0.8767 | 0.0518 |
| A5 without terrain | 2.8285 | 5.3090 | 8.331 | 0.4521 | 0.9489 | 0.0953 |
| A5 with all graph edges deleted | 2.7783 | 5.2827 | 8.155 | 0.4596 | 0.9377 | 0.0561 |
| A5, dynamic features permuted across stations | 2.5848 | 5.1388 | 7.981 | 0.4890 | 0.9152 | 0.1577 |
| A5, terrain permuted across stations | 2.7519 | 5.3840 | 8.311 | 0.4622 | 0.9304 | 0.1073 |

## Where the gain actually comes from

A 3-component mixture can represent rainfall's spike-at-zero plus heavy tail; a single Gaussian cannot, whatever it conditions on. Running the same MDN with **P as its only state input** separates the two sources.

| Component | NLL gain (nats/obs) |
|---|---|
| Total, A1 → A5 | **0.9216** |
| Mixture SHAPE alone (no extra inputs) | **1.0874** |
| Extra INFORMATION (graph + terrain + forecast state) | **-0.1658** |


## Reading this table honestly

The NLL column alone would support "the graph and the forecast-state features contribute
nothing." That is not the whole picture, and the other columns say so.

**What is beyond dispute — the mixture dominates.** Every k=3 variant scores NLL 2.58–2.83
no matter what else is changed. Every k=1 variant scores 3.70–4.49. The single largest
effect in the entire experiment is the jump from one Gaussian to three (+1.72 nats), and it
requires no graph, no terrain and no atmospheric state. Half the held-out observations are
exactly zero rainfall, so the predictive density needs a spike at zero plus a heavy tail —
a shape no single Gaussian can take at any σ.

**What is more nuanced — the extra features trade likelihood for calibration.**

| | NLL | CRPS | MAE | PIT KS |
|---|---|---|---|---|
| MDN, P only | **2.6094** | 5.2545 | 8.001 | 0.1118 |
| Full A5 | 2.7752 | **5.0576** | **7.682** | **0.0239** |
| Dynamic features permuted | **2.5848** | 5.1388 | 7.981 | 0.1577 |

The full model loses on NLL but wins on CRPS, MAE and — decisively — on calibration, with a
PIT KS of 0.0239 against 0.1118. The permutation control is the tell: permuting the dynamic
features *improves* NLL while making calibration markedly worse (KS 0.1577). So those
features are doing something real for the shape of the predictive distribution, and NLL,
which is dominated by the density at the zero spike, is simply the wrong single number to
judge them by.

**The defensible conclusion**, stated at the strength the evidence supports: the mixture
supplies the overwhelming majority of the distributional gain and would be worth adopting on
its own; the graph, terrain and forecast-state features add a modest, genuine improvement in
calibration and sharpness, but no additional predictive information in the likelihood sense.
The brief's decisive question — *does GAT+MDN provide useful conditional uncertainty beyond
knowing the forecast rainfall amount?* — is answered **mostly no**: a mixture conditioned on
forecast rainfall alone captures nearly all of it.

**One caveat that limits the terrain result specifically.** On the temporal split every
station appears in both training and test, so any fixed per-station feature can act as a
pseudo-identity. Permuted terrain scores as well as real terrain (2.7519 vs 2.7752), while
removing terrain entirely is worse (2.8285) — the model benefits from having *some*
per-station signature, not from the *correct* one. Terrain is therefore functioning here as
station-level capacity rather than physical information, and the spatial holdouts, not this
table, are the honest test of whether it generalises.

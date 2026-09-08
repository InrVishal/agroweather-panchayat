# Pre-registered decision criterion — forecast error decomposition, JJAS 2025

**Written 2026-09-08, BEFORE the decomposition was computed.**
Git-tracked so the timestamp is checkable.

## The question

Given a 0.25 deg GFS forecast and the actual within-cell gauge variability, how much
predictive signal is theoretically available to a Panchayat-level downscaler?

## The criterion

Let `MSE_total` be the mean squared error of the raw lead-1 GFS forecast against gauge
observations. Decompose it (exactly, see below) into a within-cell component and a
cell-mean component, and split the within-cell component into a station-persistent part
and a transient part.

Let `R_oos` be the **out-of-sample** share of `MSE_total` removable by the station-
persistent within-cell structure -- persistent offsets estimated on 2025-06-01..07-31 and
evaluated on 2025-08-01..09-30, never on the same days.

> **PROCEED TO MULTI-SEASON ACQUISITION  if  R_oos >= 10% of MSE_total.**
> **DO NOT PROCEED -- SUB-GRID SIGNAL INSUFFICIENT  if  R_oos < 10%.**

## Why 10%

`R_oos` is an **upper bound** on what any downscaler using static per-location predictors
(terrain, land cover, aspect, exposure) could achieve, because a per-station offset fitted
freely is at least as expressive as any function of that station's fixed attributes.

Below 10% of MSE, perfect exploitation of every static sub-grid predictor yields roughly
5% or less of MAE. That is the same order as results this project has already measured and
rejected: the GAT+MDN gain of 1.7% over a calibrated baseline, and the terrain effect of
3.1% that failed to replicate across block size and leave-region-out. Four further seasons
of acquisition and a modelling programme cannot be justified by a ceiling of that size.

Above 10%, the ceiling is materially larger than anything yet attempted, and the remaining
question becomes how much of the ceiling terrain-like predictors can actually reach --
which needs more seasons to answer.

## What I had already seen when writing this

Full disclosure, because it bears on whether this criterion is genuinely prior:

- **Seen:** lead-1 MAE 8.379-8.812 mm/day; mean |gauge - cell mean| = 4.130 mm/day;
  observed mean 9.246 mm/day; lead 1-7 MAE and correlation.
- **NOT seen:** the split of within-cell variance into persistent and transient parts,
  in-sample or out-of-sample. `R_oos` has not been computed in any form.

The criterion is set on a quantity that has not been observed. The already-seen 4.130
figure is a *combined* within-cell MAE and says nothing about how much of it is persistent
-- which is the entire question.

## Decomposition to be used (declared in advance)

For gauge `i` in cell `c` on day `t`, with `f` the cell-day forecast and `ybar` the
within-cell-day gauge mean:

```
e = y - f = (y - ybar) + (ybar - f) = w + m
```

`sum_i w = 0` within each cell-day and `m` is constant within a cell-day, so the cross
term vanishes **exactly**:

```
MSE_total = MSE_within + MSE_cellmean
```

Each component is then split into a persistent part and a transient part by the same
argument (`w = s_i + u`, `m = b_c + r`), again with a vanishing cross term.

**MAE does not decompose additively.** MAE figures will be reported alongside, clearly
labelled as non-additive, and the decision will rest on the variance decomposition.

Only cell-days containing at least 2 gauges can contribute to the within-cell terms; that
subset will be reported separately and its representativeness checked.

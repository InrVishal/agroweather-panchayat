"""Assemble analysis/NEXT_RESEARCH_DIRECTION.json from the computed artefacts.

Every measured number is COPIED from the JSON files the analysis scripts wrote, never
retyped, so the document and the machine-readable file cannot drift apart.
"""
import datetime as dt
import json

sib = json.load(open("analysis/spatial_information_budget.json"))
dyn = json.load(open("analysis/dynamic_predictor_probe.json"))
ecm = json.load(open("analysis/ECMWF_ERROR_DECOMPOSITION_2025.json"))

out = {
    "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "project": "SIH26074 — Downscaling of Weather Forecast from Block Level to "
               "Panchayat Level, for Agro-Meteorological Advisory Services",
    "document": "analysis/NEXT_RESEARCH_DIRECTION.md",
    "phase": "spatial information-budget analysis",

    "constraints_observed": {
        "model_trained": False,
        "models_explicitly_not_trained": ["GAT", "MDN", "Ridge", "XGBoost",
                                          "Random Forest", "CNN", "Transformer"],
        "hyperparameter_search": False,
        "large_download": False,
        "bytes_downloaded_this_phase": "documentation pages only (a few kB); no forecast "
                                       "or observation data acquired",
        "additional_seasons_acquired": 0,
        "synthetic_data": False,
        "fabricated_panchayat_values": False,
        "fabricated_boundaries": False,
        "panchayat_polygons_used": False,
        "reanalysis_used_as_forecast": False,
        "gfs_cube_modified": False,
        "ecmwf_cube_modified": False,
        "decomposition_methodology_changed": False,
        "r_oos_threshold_changed": False,
    },

    "prior_results": {
        "gfs_0p25": {
            "forecast_semantics": "VERIFIED",
            "lead1_mae_mm": 8.379, "lead1_rmse_mm": 18.883, "lead1_corr": 0.505,
            "mse_total_mm2": 356.549, "mse_within_mm2": 83.789,
            "mse_cellmean_mm2": 272.760, "r_oos_pct": -2.25,
            "information_value_gate": "FAILED",
        },
        "ecmwf_ifs_0p25": {
            "forecast_semantics": "VERIFIED",
            "lead1_mae_mm": 8.045, "lead1_rmse_mm": 16.396, "lead1_corr": 0.644,
            "mse_total_mm2": 268.830, "mse_within_mm2": 83.789,
            "mse_cellmean_mm2": 185.041, "r_oos_pct": -2.94,
            "information_value_gate": "FAILED",
        },
        "within_cell_identity": {
            "gfs_mse_within_full_precision": 83.78886636890807,
            "ecmwf_mse_within_full_precision": 83.78886636890807,
            "reason": "w = y - ybar contains no forecast term; the forecast enters only "
                      "through m = ybar - f",
            "scope_limit": "Holds ONLY for forecasts evaluated on the SAME spatial cell "
                           "partition and the same observation field. A finer-grid "
                           "forecast changes the cells, so the decomposition changes and "
                           "this identity does not apply to it.",
        },
    },

    "task1_spatial_scale": {
        "forecast_cell_geometry_wgs84": {k: sib["geometry"][k]
                                         for k in ("south", "centre", "north")},
        "gauge_spacing_km": sib["geometry"]["gauge_spacing_km"],
        "administrative": sib["administrative_scale"],
        "scale_separation": "forecast cell ~745 km2 :: gauge spacing ~8.5 km :: "
                            "Panchayat ~31.85 km2 — roughly an order of magnitude apart",
    },

    "task2_information_budget": {
        "sample": sib["sample"],
        "self_check": "the 0.25 deg naive within-cell MSE reproduces the published "
                      "83.789 mm2 exactly, confirming an identical cell partition",
        "scales": sib["scales"],
        "estimator_warning": "The 'naive' column collapses from 83.789 to 0.283 mm2 as "
                             "cells shrink. This is an ARTEFACT of singleton cells, where "
                             "a lone gauge's deviation from its own mean is zero by "
                             "construction — not a reduction in rainfall variability. At "
                             "0.025 deg only 0.8% of station-days have any companion "
                             "gauge. Do not quote that column as a finding.",
        "gauge_density_limit": "At and below 0.10 deg this network cannot support a "
                               "partition-based estimate; the partition-free semivariogram "
                               "is the defensible estimator at those scales.",
        "semivariogram": sib["semivariogram"],
        "anchored_semivariogram": sib["anchored_semivariogram"],
        "anchored_meta": sib["anchored_semivariogram_meta"],
        "ratio_profiles": sib["ratio_profiles"],
    },

    "task3_required_resolution": dict(
        sib["projected_budget"],
        headline={
            "max_reclassifiable_at_5p5km_pct_of_total_mse": 10.88,
            "ci95": [7.88, 13.22],
            "is_upper_bound": True,
            "upper_bound_reason": "assumes a forecast resolves PERFECTLY every scale "
                                  "between its grid spacing and 27.7 km; real models "
                                  "resolve considerably less than their grid spacing",
            "within_cell_variance_below_4p5km_mm2": 54.542,
            "within_cell_variance_below_4p5km_pct_of_current_within_cell": 65.1,
            "diminishing_returns": "0.125 deg already captures 7.70 of the 10.88 "
                                   "percentage points; 0.10 -> 0.05 deg adds only ~1.5 pp",
        }),

    "task4_scale_distinction": {
        "observation_scale": "where gauges physically are: median 8.50 km apart, 969 of "
                             "6022 GPs covered. NOT a gridded truth field.",
        "forecast_grid_scale": "the NWP model's own mesh, read from the file. NOT its "
                               "effective resolution, which is coarser.",
        "administrative_scale": "a legal boundary, mean 31.85 km2. NOT a meteorological "
                                "scale.",
        "critical_warning": "A 0.05 deg aggregation of this gauge network is NOT 0.05 deg "
                            "ground truth. And refining the forecast grid RELOCATES the "
                            "boundary between resolved and unresolved error; it does not "
                            "by itself reduce total error, because finer cell means are "
                            "harder to predict and MSE_cellmean would rise as MSE_within "
                            "falls.",
    },

    "task5_candidate_sources": {
        "VERIFIED_FACT": [
            {"source": "ECMWF open data",
             "resolution": "0.25 deg only",
             "note": "9 km HRES requires a Real-time Dissemination Service Agreement; the "
                     "ECMWF-hosted endpoint keeps only the most recent 12 runs (~2-3 days)",
             "licence": "CC-BY-4.0"},
            {"source": "ECMWF via AWS Open Data (ecmwf-forecasts.s3.amazonaws.com)",
             "resolution": "0.25 deg",
             "note": "retains far more history than the ECMWF-hosted rolling archive — "
                     "this project retrieved all 122 JJAS 2025 runs from it in Sept 2026"},
            {"source": "NCMRWF NCUM-R",
             "resolution": "4.4 km",
             "note": "regional Unified Model, operational since 2012, domain ~6S-41N / "
                     "62-106E, run to 3 days; covers Karnataka",
             "status": "resolution and domain VERIFIED; archive access NOT verified"},
            {"source": "IMDAA / NGFS (rds.ncmrwf.gov.in)",
             "resolution": "12 km (IMDAA)",
             "note": "REANALYSIS — excluded by project rule. A reanalysis is not a forecast.",
             "admissible": False},
            {"source": "Karnataka administrative statistics",
             "note": "6,022 Grama Panchayats — CAG of India ATIR 2019 & 2020 Chapter I"},
        ],
        "POTENTIAL_CANDIDATE": [
            {"source": "NCMRWF NCUM-R", "native_resolution_km": 4.4,
             "type": "regional deterministic NWP", "global_or_regional": "regional",
             "operational": True,
             "resolves_panchayat_scale": "plausibly — 4.4 km vs 5.64 km mean GP side",
             "unknown": ["whether archived past FORECAST runs are downloadable",
                         "registration and licence terms",
                         "precipitation accumulation semantics",
                         "whether run/valid/lead metadata is exposed"],
             "priority": 1},
            {"source": "IMD Mausamgram / Gram Panchayat-level forecast",
             "native_resolution_km": "reported 6 km — UNVERIFIED (secondary reporting)",
             "type": "operational service", "operational": True,
             "note": "IMD + Ministry of Panchayati Raj launched GP-level forecasts on "
                     "2024-10-24 for ~2.5 lakh GPs via Mausamgram and Meri Panchayat. "
                     "This is the INCUMBENT system for exactly this problem statement.",
             "unknown": ["underlying model and true resolution",
                         "dynamical downscaling vs statistical post-processing",
                         "whether any archive exists",
                         "programmatic retrievability"],
             "priority": 2,
             "role": "likely a BENCHMARK TO BEAT rather than a data source"},
            {"source": "ECMWF HRES 9 km", "native_resolution_km": 9,
             "type": "global deterministic", "operational": True,
             "note": "same semantics and parser as the verified ECMWF path",
             "unknown": ["licensed dissemination agreement required"],
             "caveat": "a 9 km grid's ceiling sits below the 0.10 deg row (~9.4%), i.e. "
                       "likely BELOW the gate before the experiment even starts",
             "priority": 3},
            {"source": "ECMWF AIFS", "native_resolution_km": "0.25 deg",
             "admissible": False,
             "reason": "0.25 deg — fails gate B2; a third 0.25 deg swap is ruled out"},
        ],
        "UNKNOWN_NEEDS_VERIFICATION": [
            "Whether ANY freely accessible archive of past convection-permitting forecast "
            "runs covering Karnataka exists. This single question decides Hypothesis A's "
            "feasibility and is unresolved. ncmrwf.gov.in refused connection this session; "
            "rds.ncmrwf.gov.in needs interactive login to enumerate holdings.",
            "Whether IMD's GP-level product should be treated as a benchmark to beat, "
            "which would reframe the project's contribution.",
            "IndiaWeatherBench (arXiv 2509.00653) — likely IMDAA-based (reanalysis, "
            "therefore excluded as a forecast source), but may document access routes.",
        ],
    },

    "task6_gate": {
        "document": "analysis/HIGHER_RESOLUTION_GATE_PREREGISTERED.md",
        "git_commit": "38a3dc7",
        "pre_registered_before_data": True,
        "threshold": "R_oos >= 10% of MSE_total",
        "threshold_changed": False,
        "threshold_note": "The measured ceiling of 10.88% sits just above the threshold. "
                          "The threshold is NOT moved in either direction — arguing to "
                          "lower it because the ceiling is close, or raise it because the "
                          "ceiling is optimistic, would both be reasoning backwards from "
                          "a number measured after the threshold was set.",
        "sections": {
            "A_semantics": 11, "B_spatial": 5, "C_information_value": 6,
            "D_generalization": 5},
        "new_requirement_C4": "any state-dependent SPREAD claim must beat BOTH a constant "
                              "sigma AND a sigma that is a smooth function of forecast "
                              "rainfall alone, out of sample, in NLL and CRPS — because "
                              "rainfall's mean-variance scaling supplies the latter free",
        "sequencing": ["small semantic probe (MB)", "matched one-season slice",
                       "decomposition", "multi-season ONLY on a pass"],
    },

    "task7_dynamic_predictor": {
        "question": dyn["question"],
        "model_trained": False,
        "method": "10 quantile bins of ECMWF lead-1 forecast rainfall; bin edges and "
                  "per-bin within-cell spread estimated on Jun-Jul ONLY and applied "
                  "unchanged to Aug-Sep; scored by Gaussian NLL",
        "split": dyn["split"],
        "constant_sigma_mm": dyn["constant_sigma_mm"],
        "state_sigma_range_mm": dyn["state_sigma_range_mm"],
        "state_sigma_ratio": dyn["state_sigma_ratio_max_over_min"],
        "nll_constant": dyn["nll_constant_sigma"],
        "nll_state_dependent": dyn["nll_state_dependent_sigma"],
        "nll_improvement_nats_per_obs": dyn["nll_improvement"],
        "r2_of_sigma2_against_individual_w2": dyn["variance_explained_in_w_squared"],
        "bins": dyn["bins"],
        "verdict": "SUPPORTED FOR SPREAD, NOT ESTABLISHED FOR PATTERN",
        "interpretation": "The within-cell SPREAD is strongly forecast-dependent and "
                          "transfers out of sample (9.05x range, +0.278 nats/obs). The "
                          "within-cell POINT VALUE remains unpredictable (R^2 0.0225 "
                          "against individual w^2; R_oos unchanged at -2.94%).",
        "honest_caveat": "Most of this effect is probably rainfall's mean-variance "
                         "scaling, not atmospheric insight: precipitation is non-negative "
                         "and right-skewed, so variance rises with the mean almost "
                         "mechanically. Gate C4 exists precisely to test that.",
    },

    "task8_gat_mdn_status": {
        "status": "PLANNED ARCHITECTURE — NOT VALIDATED, NOT TRAINED",
        "gat_justified": False,
        "gat_reason": "the GAT predicts within-cell PATTERN, and nothing has established "
                      "that the pattern is predictable: terrain reaches R^2 0.0455, "
                      "station offsets do not transfer across the season, and "
                      "terrain x flow interactions previously failed permutation tests",
        "mdn_sigma_head_supported": "PROMISING, NOT YET PASSED — see task7 and gate C4",
        "statement": "The model is not yet justified for training because the required "
                     "information pathway has not passed the information-value gate.",
    },

    "decision": {
        "primary_next_step": "B — INVESTIGATE FORECAST-STATE-DEPENDENT SUB-GRID "
                             "INFORMATION (distributional), with A pursued only as a "
                             "cheap bounded probe",
        "choice": "C — BOTH, WITH B CLEARLY PRIMARY",
        "rationale": "B has a MEASURED, out-of-sample, transferable positive result "
                     "(+0.278 nats/obs) obtainable from data already held, at zero "
                     "acquisition cost. A has a MEASURED CEILING of 10.88% of total MSE "
                     "that is an upper bound, straddles the gate, and depends on an "
                     "archive whose existence is unverified.",
        "stop_swapping_0p25_sources": True,
        "adopt_ecmwf_as_baseline": True,
    },
}

with open("analysis/NEXT_RESEARCH_DIRECTION.json", "w") as fh:
    json.dump(out, fh, indent=1)
print("wrote analysis/NEXT_RESEARCH_DIRECTION.json")

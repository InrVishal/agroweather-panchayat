# KSNDMC quality control

**Date:** 2026-09-08 · Rules fixed in `prepare_ksndmc.py :: QC_RULES` **before** any result
was computed. Machine-readable summary: `data/ksndmc/ksndmc_qc_summary.json`.

---

## 1. The problem QC has to solve, and what makes it hard

KSNDMC supplies **no QC flags, no commissioning dates and no decommissioning dates**. Press
reporting in 2025 indicated **over 3,533 of 6,533 telemetric gauges (54%) defunct**. A gauge
that stopped transmitting in July still appears in an annual-total file — as a small number,
indistinguishable in form from a genuinely dry site.

So partial-year reporting has to be **inferred from the values**. That is inference, not
fact, and it is the weakest link in this dataset. The rules below are deliberately
conservative, were fixed in advance, and their effect is measured in §4.

The countervailing risk is real: Karnataka's rainfall spans **102 to 4,976 mm** in one year,
a 49× range. **No rule may discard a station merely for being extreme.** Every rule below
targets *implausibility* or *internal inconsistency*, never magnitude.

---

## 2. Rules, as declared

| Rule | Test | Rationale |
|---|---|---|
| `join_unique` | name matches exactly one gauge location | ambiguous names sit a median 141.6 km apart and cannot be resolved without a district field; assigning one would attach real rainfall to the wrong terrain |
| `coord_valid` | finite, inside 11–19 °N, 73.5–79 °E | catches malformed geometry |
| `rain_finite` | total present and numeric | — |
| `rain_nonneg` | total ≥ 0 | impossible negatives |
| `rain_floor` | total **≥ 100 mm** | no location in Karnataka receives under 100 mm in a year. The driest districts (Ballari, Koppala) have district medians of 229–252 mm even in this deficient year. A sub-100 mm total means a gauge reported for part of the year, not a dry place |
| `peer_ratio` | total **≥ 25%** of the median of other gauges in the same 0.25° cell (cells with ≥4 gauges) | catches partial-year reporting that clears the absolute floor. Gauges 5 km apart in one cell cannot legitimately differ four-fold in an annual total |

**Explicitly not applied:** no upper bound, no outlier trimming, no smoothing, no
distribution-based rejection, no comparison against the IMD grid. The 4,976 mm coastal
station is retained.

**Why no IMD-grid-based rule.** Filtering the target using the field it will be compared
against would make the target partly a function of the baseline and quietly bias the
experiment. The `peer_ratio` test uses **only KSNDMC gauges against other KSNDMC gauges**.

---

## 3. Effect

| Stage | n | |
|---|---|---|
| CSV station rows | 5,266 | |
| KML gauge locations | 5,929 | |
| — dropped, name unmatched | −552 | 10.5% |
| — dropped, name ambiguous | −686 | 13.0% |
| **Joined with coordinates** | **4,028** | 76.5% |
| — dropped, `coord_valid` | −0 | |
| — dropped, `rain_finite` | −0 | |
| — dropped, `rain_nonneg` | −0 | |
| — dropped, `rain_floor` (<100 mm) | **−427** | 10.6% of joined |
| — dropped, `peer_ratio` (<25% of cell peers) | **−97** | 2.4% of joined |
| **Retained** | **3,504** | **87.0% of joined, 66.5% of the CSV** |

**524 stations (13.0% of joined) fail a plausibility rule.** That is broadly consistent with
a network carrying substantial gauge attrition, and it is the single largest source of
uncertainty in this dataset.

The distribution before QC shows the problem plainly: **450 stations (8.5%) reported ≤50 mm
for the whole year** and 68 reported ≤1 mm. Those are not dry places in a state whose driest
district median is 229 mm.

---

## 4. Is QC driving the result? Retention by district

Retention ranges **73.8% to 96.3%** — no district is decimated, and no region is
selectively emptied.

| Lowest retention | | Highest retention | |
|---|---|---|---|
| Shivamogga | 124/168 = 73.8% | Belagavi | 360/374 = 96.3% |
| Ballari | 102/137 = 74.5% | Bengaluru Rural | 72/76 = 94.7% |
| Dakshina Kannada | 125/164 = 76.2% | Yadgir | 83/88 = 94.3% |
| Koppala | 61/78 = 78.2% | Tumakuru | 234/250 = 93.6% |

**One honest caveat.** Two of the four lowest-retention districts — **Shivamogga (73.8%) and
Dakshina Kannada (76.2%)** — are Western Ghats / coastal districts, precisely the
high-relief regions where the orographic hypothesis most needs to be tested. Losing a
quarter of the gauges there reduces power exactly where power matters most. The full
per-district table is in `ksndmc_qc_summary.json`.

There is no evidence this biases the *direction* of any result: the retained Ghats stations
still span 3,064 mm (Dakshina Kannada median) to 280 mm (Ballari median), so the orographic
gradient survives QC intact.

---

## 5. What could not be checked

Because the data is one annual total per station, with no dates and no flags:

| Check the brief asks for | Status |
|---|---|
| Missing dates | **Impossible** — no dates in the file |
| Duplicate records | Checked at station level: no duplicate name+coordinate pairs survive the unique-join rule |
| Impossible negatives | Checked — none found |
| Implausibly repeated values | **Impossible** — no time series |
| Suspicious constant-value periods | **Impossible** — no time series |
| Coordinate validity | Checked — all 4,028 joined stations inside Karnataka |
| Commissioning / decommissioning | **Not supplied.** This is why `rain_floor` and `peer_ratio` exist — they are a proxy for information KSNDMC did not publish |
| Temporal gaps | **Impossible** |
| Unit consistency | Header states mm; range and district medians are consistent with mm |
| Extreme rainfall retained | **Yes — deliberately.** Max retained 4,976 mm |

A daily series would allow all of these directly. Obtaining daily per-station data from
KSNDMC — with the station status fields — remains the single most valuable data request
outstanding.

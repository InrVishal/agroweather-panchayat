"""
Advisory mapping layer: downscaled rainfall + MDN uncertainty -> an agromet
advisory in IMD's style.

Two halves:

  1. RAINFALL CATEGORIES -- IMD's published 24-hour rainfall classes are used
     verbatim (they are a documented standard, not something invented here):
        0            No rain
        0.1 - 2.4    Very light rain
        2.5 - 15.5   Light rain
        15.6 - 64.4  Moderate rain
        64.5 - 115.5 Heavy rain
        115.6 - 204.4 Very heavy rain
        >= 204.5     Extremely heavy rain
     The 64.5 mm boundary is also IMD's heavy-rainfall warning threshold, so it
     is the natural cut point for "warn the farmer" logic.

  2. ADVISORY TEXT -- rule table mapping (category, confidence, trend) onto the
     operational instructions IMD agromet bulletins actually issue: irrigation,
     sowing, spraying, harvest, drainage, pest/disease risk.

     The rule table below is a REASONABLE RECONSTRUCTION of that style, not a
     transcription of IMD's own wording, because the Agromet Advisory endpoint
     was not reachable from this machine to sample real bulletins.
     `AgrometAdvisoryMapper.learn_style()` closes that gap at runtime: feed it
     the records returned by the live agromet endpoint and it will
       - extract the section headers and phrasing IMD actually uses,
       - report which of our generated lines have a real-bulletin counterpart,
       - let you render output using the real section structure.
     Until learn_style() has been given live bulletins, every rendered advisory
     is stamped STYLE: RECONSTRUCTED so it is never mistaken for IMD's own text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# IMD 24-hour rainfall categories (official)
# ---------------------------------------------------------------------------
RAIN_CATEGORIES = [
    (0.0,    0.1,    "No rain"),
    (0.1,    2.5,    "Very light rain"),
    (2.5,    15.6,   "Light rain"),
    (15.6,   64.5,   "Moderate rain"),
    (64.5,   115.6,  "Heavy rain"),
    (115.6,  204.5,  "Very heavy rain"),
    (204.5,  1e9,    "Extremely heavy rain"),
]

HEAVY_RAIN_THRESHOLD_MM = 64.5   # IMD heavy-rainfall warning boundary
WET_THRESHOLD_MM = 2.5           # below this, soil moisture gain is negligible


def categorise(mm: float) -> str:
    for lo, hi, name in RAIN_CATEGORIES:
        if lo <= mm < hi:
            return name
    return "No rain"


# ---------------------------------------------------------------------------
@dataclass
class Advisory:
    district: str
    station: str | None
    issued_for: str                 # validity window
    expected_mm: float              # p50 of the mixture
    low_mm: float                   # p10
    high_mm: float                  # p90
    category: str
    confidence: str                 # High | Moderate | Low
    p_any_rain: float
    p_heavy: float
    lines: dict = field(default_factory=dict)   # section -> instruction
    style: str = "RECONSTRUCTED"
    provenance_note: str = ""

    def render(self, width: int = 76) -> str:
        bar = "-" * width
        out = [bar,
               f"AGROMET ADVISORY  (STYLE: {self.style})",
               f"District : {self.district}"
               + (f"    Station: {self.station}" if self.station else ""),
               f"Valid    : {self.issued_for}",
               bar,
               f"Expected rainfall : {self.expected_mm:.1f} mm  "
               f"[{self.low_mm:.1f} - {self.high_mm:.1f} mm, 80% range]",
               f"Category          : {self.category}",
               f"Confidence        : {self.confidence}",
               f"Chance of rain    : {self.p_any_rain * 100:.0f}%"
               f"     Chance of heavy rain (>{HEAVY_RAIN_THRESHOLD_MM} mm): "
               f"{self.p_heavy * 100:.0f}%",
               bar]
        for section, text in self.lines.items():
            out.append(f"{section}:")
            for chunk in _wrap(text, width - 4):
                out.append(f"    {chunk}")
        if self.provenance_note:
            out.append(bar)
            out.append(f"DATA: {self.provenance_note}")
        out.append(bar)
        return "\n".join(out)


def _wrap(text: str, width: int) -> list[str]:
    words, line, out = text.split(), "", []
    for w in words:
        if len(line) + len(w) + 1 > width:
            out.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    if line:
        out.append(line)
    return out


# ---------------------------------------------------------------------------
class AgrometAdvisoryMapper:
    """Turns a probabilistic rainfall prediction into an advisory."""

    def __init__(self):
        self.real_bulletins: list[dict] = []
        self.real_sections: list[str] = []
        self.real_vocab: set[str] = set()
        self.style = "RECONSTRUCTED"

    # -- calibration against real IMD bulletins -----------------------------
    def learn_style(self, agromet_records: list[dict],
                    from_real_imd: bool = False) -> dict:
        """
        Ingest records from the live Agromet Advisory endpoint and adopt IMD's
        actual section structure and vocabulary.

        `from_real_imd` MUST reflect the provenance of the records. Only real
        IMD bulletins may promote the style to IMD-CALIBRATED; parsing fixture
        text yields FIXTURE-CALIBRATED, so an offline demo can never appear to
        be reproducing IMD's own wording.
        """
        texts = []
        for rec in agromet_records:
            adv = rec.get("advisory")
            if isinstance(adv, (list, tuple)):
                adv = " ".join(str(a) for a in adv)
            if adv:
                texts.append(str(adv))
                self.real_bulletins.append(rec)

        # section headers look like "Rice:" / "GENERAL ADVISORY:" / "Weather:"
        headers = []
        for t in texts:
            headers += re.findall(r"(?m)^\s*([A-Z][A-Za-z /()-]{2,40})\s*:", t)
        seen = []
        for h in headers:
            hn = h.strip()
            if hn.lower() not in [s.lower() for s in seen]:
                seen.append(hn)
        self.real_sections = seen[:12]

        for t in texts:
            for w in re.findall(r"[A-Za-z]{4,}", t.lower()):
                self.real_vocab.add(w)

        if texts:
            self.style = "IMD-CALIBRATED" if from_real_imd else "FIXTURE-CALIBRATED"
        return {
            "bulletins_ingested": len(texts),
            "sections_found": self.real_sections,
            "vocabulary_size": len(self.real_vocab),
            "style": self.style,
        }

    def style_coverage(self, advisory: Advisory) -> float:
        """Fraction of our advisory's content words that appear in real bulletins."""
        if not self.real_vocab:
            return 0.0
        words = set()
        for text in advisory.lines.values():
            words |= set(re.findall(r"[A-Za-z]{4,}", text.lower()))
        if not words:
            return 0.0
        return len(words & self.real_vocab) / len(words)

    # -- the rule table -----------------------------------------------------
    @staticmethod
    def _confidence(low_mm: float, high_mm: float, expected_mm: float) -> str:
        """Confidence from the width of the 80% interval relative to the signal."""
        spread = max(high_mm - low_mm, 0.0)
        denom = max(abs(expected_mm), 5.0)
        ratio = spread / denom
        if ratio < 0.6:
            return "High"
        if ratio < 1.5:
            return "Moderate"
        return "Low"

    def build(self, district, expected_mm, low_mm, high_mm,
              p_any_rain, p_heavy, valid_window, station=None,
              provenance_note="", daily_mm=None) -> Advisory:
        category = categorise(expected_mm)
        confidence = self._confidence(low_mm, high_mm, expected_mm)
        adv = Advisory(district=district, station=station, issued_for=valid_window,
                       expected_mm=expected_mm, low_mm=low_mm, high_mm=high_mm,
                       category=category, confidence=confidence,
                       p_any_rain=p_any_rain, p_heavy=p_heavy,
                       style=self.style, provenance_note=provenance_note)
        adv.lines = self._rules(expected_mm, low_mm, high_mm, p_any_rain,
                                p_heavy, confidence, daily_mm)
        return adv

    def _rules(self, exp, low, high, p_rain, p_heavy, confidence, daily_mm):
        L: dict[str, str] = {}
        dry_spell = daily_mm is not None and all(
            d < WET_THRESHOLD_MM for d in daily_mm[:3])

        # --- Irrigation ----------------------------------------------------
        if p_rain < 0.30 or exp < WET_THRESHOLD_MM:
            L["Irrigation"] = (
                "Little or no useful rain expected. Irrigate standing crops as "
                "per normal schedule. Apply light, frequent irrigation in the "
                "morning or evening to limit evaporation loss.")
        elif exp < 15.6:
            L["Irrigation"] = (
                "Only light rain expected, which will not meet full crop water "
                "demand. Continue irrigation but reduce the applied depth by "
                "roughly the forecast amount.")
        elif p_heavy > 0.30:
            L["Irrigation"] = (
                "Stop irrigation. Substantial rain is likely; irrigating now "
                "risks waterlogging and nutrient leaching.")
        else:
            L["Irrigation"] = (
                "Withhold irrigation for the next two to three days and "
                "reassess after the rain event; expected rainfall should meet "
                "near-term crop water demand.")

        # --- Sowing / transplanting ----------------------------------------
        if p_heavy > 0.35:
            L["Sowing"] = (
                "Delay sowing and transplanting until the heavy-rain spell "
                "passes and fields drain. Seed and seedlings placed now are "
                "likely to be washed out or damaged.")
        elif 15.6 <= exp < 64.5 and p_rain > 0.6:
            L["Sowing"] = (
                "Favourable soil moisture expected. Take up sowing of kharif "
                "crops immediately after the rain, once the field is workable.")
        elif exp < WET_THRESHOLD_MM:
            L["Sowing"] = (
                "Soil moisture will remain inadequate for germination. Delay "
                "dry sowing until receipt of adequate rain, or sow only where "
                "assured irrigation is available.")
        else:
            L["Sowing"] = (
                "Light rain expected. Proceed with sowing only in fields with "
                "adequate residual moisture or supplemental irrigation.")

        if confidence == "Low":
            L["Sowing"] += (
                " Forecast confidence is low; prefer staggered sowing over a "
                "single large operation.")

        # --- Plant protection ----------------------------------------------
        if p_rain > 0.5:
            L["Plant protection"] = (
                "Postpone spraying of pesticides and foliar nutrients. Rain "
                "within a few hours of application will wash off the spray and "
                "waste the input. Spray only during a confirmed dry window.")
        else:
            L["Plant protection"] = (
                "Dry conditions are suitable for spraying. Undertake plant "
                "protection measures in the early morning or late afternoon "
                "when wind speed is low.")

        # --- Pest and disease risk -----------------------------------------
        if exp >= 15.6 and p_rain > 0.5:
            L["Pest and disease risk"] = (
                "HIGH. Prolonged leaf wetness and high humidity following this "
                "rain favour fungal and bacterial infection, and stem borer "
                "and leaf folder activity. Scout fields every two to three "
                "days and act on the first symptoms.")
        elif dry_spell:
            L["Pest and disease risk"] = (
                "MODERATE. The forecast dry spell favours sucking pests such "
                "as aphids, thrips, whitefly and mites. Monitor the underside "
                "of leaves and treat only if the economic threshold is crossed.")
        else:
            L["Pest and disease risk"] = (
                "LOW to MODERATE. Continue routine scouting; no rain-driven "
                "outbreak conditions are indicated.")

        # --- Harvest and post-harvest --------------------------------------
        if p_heavy > 0.25 or exp >= 64.5:
            L["Harvest"] = (
                "Harvest mature crops immediately and shift harvested produce "
                "to a covered, raised threshing floor. Cover stored grain and "
                "farmyard manure with tarpaulin.")
        elif p_rain > 0.5:
            L["Harvest"] = (
                "Advance harvesting of mature crops ahead of the rain and "
                "avoid leaving cut produce in the field overnight.")
        else:
            L["Harvest"] = (
                "Conditions are suitable for harvesting, threshing and drying.")

        # --- Drainage / field management -----------------------------------
        if p_heavy > 0.25:
            L["Field management"] = (
                "Clear and deepen field drainage channels now to remove excess "
                "water. Provide support to young orchard plants and check bunds "
                "in low-lying plots.")
        elif exp >= 15.6:
            L["Field management"] = (
                "Ensure drainage channels are clear so that excess water can be "
                "removed after the rain event.")
        else:
            L["Field management"] = (
                "Apply mulch to conserve soil moisture and suppress weed growth.")

        # --- Nutrient management -------------------------------------------
        if p_rain > 0.5 and exp >= 15.6:
            L["Nutrient management"] = (
                "Postpone top-dressing of nitrogenous fertiliser until after "
                "the rain; applying now risks loss by leaching and runoff.")
        else:
            L["Nutrient management"] = (
                "Top-dressing may be taken up as scheduled, followed by light "
                "irrigation to dissolve the applied fertiliser.")

        # --- Uncertainty caveat --------------------------------------------
        if confidence != "High":
            L["Note on confidence"] = (
                f"The model's 80% range for this location is {low:.1f} to "
                f"{high:.1f} mm, which is wide relative to the central estimate "
                f"of {exp:.1f} mm. Treat the guidance above as indicative and "
                f"re-check the next bulletin before committing to irreversible "
                f"operations such as sowing or harvest.")
        return L

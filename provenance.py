"""
Provenance tracking: every number that reaches a prediction or an advisory
carries a tag saying where it came from.

The point of this module is demo honesty. In a live demo it must be impossible
to confuse a real IMD API reading with a value that came out of the 1901-2017
training set or out of an offline fixture. Every fetch, every feature and every
output is recorded in a RunLedger, and the ledger is printed as a table at the
end of each run.
"""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from enum import Enum
from typing import Any


class Origin(Enum):
    """Where a value came from. Ordered from 'most real' to 'least real'."""

    LIVE_API = "LIVE-API"          # fetched from api.imd.gov.in during THIS run
    CACHED_API = "CACHED-API"      # a real IMD response, replayed from local cache
    HISTORICAL = "HISTORICAL"      # from the 1901-2017 IMD training set
    DERIVED = "DERIVED"            # computed by the model from the above
    ASSUMED = "ASSUMED-PLACEHOLDER"  # a stand-in constant, derived from nothing
    FIXTURE = "SYNTHETIC-FIXTURE"  # NOT REAL. offline plumbing test only

    @property
    def is_real_observation(self) -> bool:
        return self in (Origin.LIVE_API, Origin.CACHED_API, Origin.HISTORICAL)

    @property
    def is_live(self) -> bool:
        return self in (Origin.LIVE_API, Origin.CACHED_API)


@dataclass
class Provenance:
    origin: Origin
    source: str                     # human label, e.g. "district_rainfall_forecast"
    fetched_at: str | None = None   # ISO timestamp of the underlying fetch
    endpoint: str | None = None     # full URL, when applicable
    detail: str = ""

    def tag(self) -> str:
        return f"[{self.origin.value}]"

    def __str__(self) -> str:
        bits = [self.tag(), self.source]
        if self.detail:
            bits.append(f"({self.detail})")
        if self.fetched_at:
            bits.append(f"@{self.fetched_at}")
        return " ".join(bits)


@dataclass
class Tagged:
    """A value plus its provenance."""

    value: Any
    prov: Provenance

    def __repr__(self) -> str:
        return f"Tagged({self.value!r}, {self.prov.origin.value})"


class RunLedger:
    """Collects provenance for one pipeline run and prints a summary."""

    def __init__(self, run_name: str = "run"):
        self.run_name = run_name
        self.started_at = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
        self.entries: list[tuple[Provenance, str]] = []
        self._warnings: list[str] = []

    def record(self, prov: Provenance, what: str, echo: bool = True) -> Provenance:
        self.entries.append((prov, what))
        if echo:
            print(f"  {prov.tag():<20} {what}"
                  + (f"  <- {prov.endpoint}" if prov.endpoint else ""))
        return prov

    def warn(self, msg: str) -> None:
        self._warnings.append(msg)
        print(f"  [WARN]               {msg}")

    # -- convenience constructors -------------------------------------------
    def live(self, source, what, endpoint=None, fetched_at=None, detail=""):
        return self.record(Provenance(Origin.LIVE_API, source, fetched_at, endpoint, detail), what)

    def cached(self, source, what, endpoint=None, fetched_at=None, detail=""):
        return self.record(Provenance(Origin.CACHED_API, source, fetched_at, endpoint, detail), what)

    def historical(self, source, what, detail=""):
        return self.record(Provenance(Origin.HISTORICAL, source, detail=detail), what)

    def derived(self, source, what, detail=""):
        return self.record(Provenance(Origin.DERIVED, source, detail=detail), what)

    def assumed(self, source, what, detail=""):
        return self.record(Provenance(Origin.ASSUMED, source, detail=detail), what)

    def fixture(self, source, what, detail=""):
        return self.record(Provenance(Origin.FIXTURE, source, detail=detail), what)

    # -- reporting ----------------------------------------------------------
    def counts(self) -> dict[Origin, int]:
        out: dict[Origin, int] = {}
        for prov, _ in self.entries:
            out[prov.origin] = out.get(prov.origin, 0) + 1
        return out

    def has_fixtures(self) -> bool:
        return any(p.origin is Origin.FIXTURE for p, _ in self.entries)

    def has_assumptions(self) -> bool:
        return any(p.origin is Origin.ASSUMED for p, _ in self.entries)

    def has_live(self) -> bool:
        return any(p.origin.is_live for p, _ in self.entries)

    def report(self) -> None:
        print("\n" + "=" * 78)
        print(f"DATA PROVENANCE LEDGER  --  {self.run_name}  (started {self.started_at})")
        print("=" * 78)
        for origin in Origin:
            rows = [(p, w) for p, w in self.entries if p.origin is origin]
            if not rows:
                continue
            print(f"\n{origin.value}  ({len(rows)} item(s))")
            for prov, what in rows:
                stamp = f"  @{prov.fetched_at}" if prov.fetched_at else ""
                print(f"    - {what}{stamp}")
                if prov.endpoint:
                    print(f"        endpoint: {prov.endpoint}")
                if prov.detail:
                    print(f"        detail:   {prov.detail}")

        if self._warnings:
            print(f"\nWARNINGS ({len(self._warnings)})")
            for w in self._warnings:
                print(f"    ! {w}")

        print("\n" + "-" * 78)
        if self.has_fixtures():
            print("VERDICT: this run contains SYNTHETIC FIXTURE data.")
            print("         Numbers tagged SYNTHETIC-FIXTURE are NOT real IMD data and")
            print("         must not be presented as live output. They exist only so the")
            print("         pipeline can be exercised without gateway access.")
        elif self.has_live():
            print("VERDICT: forecast/observation inputs came from the IMD API Gateway.")
            print("         Model parameters remain HISTORICAL (fit on 1901-2017 IMD data).")
            if self.has_assumptions():
                print("         WARNING: some model parameters are ASSUMED "
                      "PLACEHOLDERS, not fitted")
                print("         values. See the ASSUMED-PLACEHOLDER section above.")
        else:
            print("VERDICT: no live gateway data in this run -- historical/offline only.")
        print("-" * 78)

"""Data contract for crowdcheck.

The output of ``crowd_check`` is a **contestation map**, not a true/false
verdict. It separates two axes that most tools conflate:

- ``consensus``  - do people *agree*?            (0 = war, 1 = settled)
- ``confidence`` - do we have *enough signal*     (0 = thin, 1 = strong)
                   to say anything at all?

Everything here is plain stdlib dataclasses so the core has zero dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any


class Stance(str, Enum):
    """Where a single piece of evidence stands relative to the claim."""

    SUPPORT = "support"   # agrees with the claim
    DISPUTE = "dispute"   # argues against the claim
    QUALIFY = "qualify"   # "it depends" / conditional / mixed
    NEUTRAL = "neutral"   # mentions it without taking a side


@dataclass
class Evidence:
    """One engagement-scored item from a source platform."""

    platform: str                 # "reddit" | "x" | "hackernews" | "youtube" | ...
    text: str                     # the quotable snippet
    url: str = ""
    author: str = ""
    date: str = ""                # ISO date, best-effort
    engagement: float = 0.0       # raw platform engagement (upvotes/likes/views)
    stance: Stance = Stance.NEUTRAL
    stance_confidence: float = 0.5  # how sure we are about the stance label
    weight: float = 0.0           # normalized influence (filled in by calibrate)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["stance"] = self.stance.value
        return d


@dataclass
class Position:
    """A camp: all evidence sharing a stance, aggregated."""

    stance: str
    weight: float                 # share of total weighted signal (0..1)
    count: int                    # number of items
    top_quote: str = ""
    who: str = ""                 # human-readable "who holds this" summary
    sources: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MarketSignal:
    """Optional real-money prediction-market reading. ``source`` names the market."""

    question: str
    probability: float            # 0..1
    source: str = "prediction market"  # free-text: a real run cites the specific market
    url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Coverage:
    """What we actually reached - the honesty layer."""

    sources_hit: list[str] = field(default_factory=list)
    item_count: int = 0
    distinct_authors: int = 0
    thin: bool = False            # true when signal is too weak to trust
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContestationMap:
    """The full result of ``crowd_check`` - a typed, agent-consumable contract."""

    claim: str
    consensus: float              # 0 = evenly split, 1 = one-sided agreement
    confidence: float             # 0 = insufficient signal, 1 = strong signal
    leaning: str                  # "supported" | "disputed" | "split"
    read: str                     # one-line human summary (deterministic template)
    mode: str = "live"            # "live" | "demo" - real search vs bundled sample evidence
    positions: list[Position] = field(default_factory=list)
    market_signal: MarketSignal | None = None
    coverage: Coverage = field(default_factory=Coverage)
    evidence: list[Evidence] = field(default_factory=list)

    def to_dict(self, include_evidence: bool = True) -> dict[str, Any]:
        d: dict[str, Any] = {
            "claim": self.claim,
            "mode": self.mode,
            "consensus": round(self.consensus, 3),
            "confidence": round(self.confidence, 3),
            "leaning": self.leaning,
            "read": self.read,
            "positions": [p.to_dict() for p in self.positions],
            "market_signal": self.market_signal.to_dict() if self.market_signal else None,
            "coverage": self.coverage.to_dict(),
        }
        if include_evidence:
            d["evidence"] = [e.to_dict() for e in self.evidence]
        return d

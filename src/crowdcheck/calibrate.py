"""The core IP: turn a pile of stance-labeled evidence into the two axes.

``consensus``  - how one-sided is the crowd?
``confidence`` - how much do we trust our own read?

These are deliberately kept separate. "We are confident this claim is
contested" is a different (and more useful) answer than "we are unsure."
Everything is deterministic and dependency-free so it is testable and auditable.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Iterable

from .schema import (
    ContestationMap,
    Coverage,
    Evidence,
    MarketSignal,
    Position,
    Stance,
)

# Raw engagement means different things per platform (a YouTube view is not a
# Reddit upvote). We log-compress and scale each platform onto a comparable axis.
_PLATFORM_SCALE = {
    "reddit": 1.0,
    "hackernews": 1.0,
    "x": 0.9,
    "twitter": 0.9,
    "bluesky": 0.8,
    "threads": 0.8,
    "youtube": 0.5,      # views are cheap; discount them
    "tiktok": 0.5,
    "instagram": 0.5,
    "web": 0.6,
    "polymarket": 1.0,
}
_DEFAULT_SCALE = 0.7

# Confidence blend weights (must sum to 1.0).
_W_VOLUME = 0.35
_W_DIVERSITY = 0.30
_W_RECENCY = 0.20
_W_INDEPENDENCE = 0.15

_RECENCY_HALFLIFE_DAYS = 30.0
_VOLUME_SATURATION = 6.0     # ~6 solid items => most of the volume score
_DIVERSITY_TARGET = 4.0      # ~4 distinct platforms => full diversity credit


def _parse_date(s: str) -> date | None:
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[: len(fmt) + 2], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s).date()
    except ValueError:
        return None


def _recency_weight(d: date | None, today: date) -> float:
    if d is None:
        return 0.6  # unknown date => mild discount, not zero
    age = max((today - d).days, 0)
    return 0.5 ** (age / _RECENCY_HALFLIFE_DAYS)


def _engagement_weight(item: Evidence) -> float:
    scale = _PLATFORM_SCALE.get(item.platform.lower(), _DEFAULT_SCALE)
    return math.log1p(max(item.engagement, 0.0)) * scale


def assign_weights(evidence: list[Evidence], today: date | None = None) -> None:
    """Fill ``Evidence.weight`` in place: engagement x recency, normalized to sum 1."""
    today = today or date.today()
    raw: list[float] = []
    for e in evidence:
        w = _engagement_weight(e) * _recency_weight(_parse_date(e.date), today)
        # weak floor so a zero-engagement item still counts a little
        raw.append(max(w, 0.05))
    total = sum(raw) or 1.0
    for e, r in zip(evidence, raw):
        e.weight = r / total


def _stance_shares(evidence: Iterable[Evidence]) -> dict[Stance, float]:
    shares = {s: 0.0 for s in Stance}
    for e in evidence:
        shares[e.stance] += e.weight
    return shares


def compute_consensus(evidence: list[Evidence]) -> tuple[float, str]:
    """How one-sided is the crowd, ignoring purely neutral mentions.

    Returns ``(consensus, leaning)``. ``consensus`` is 1.0 when everyone who
    took a position agrees, 0.0 when support and dispute are balanced. "qualify"
    (it-depends) weight dilutes consensus, which is the honest behavior.
    """
    shares = _stance_shares(evidence)
    s, d, q = shares[Stance.SUPPORT], shares[Stance.DISPUTE], shares[Stance.QUALIFY]
    positioned = s + d + q
    if positioned <= 0:
        return 0.0, "split"
    consensus = abs(s - d) / positioned
    if s > d and (s - d) / positioned > 0.15:
        leaning = "supported"
    elif d > s and (d - s) / positioned > 0.15:
        leaning = "disputed"
    else:
        leaning = "split"
    return consensus, leaning


def compute_confidence(evidence: list[Evidence], today: date | None = None) -> float:
    """How much signal do WE have to say anything at all.

    Blend of four independent drivers:
      volume       - are there enough items?
      diversity    - do multiple platforms corroborate?
      recency      - is the signal fresh?
      independence - is it more than one loud voice repeated?
    """
    today = today or date.today()
    n = len(evidence)
    if n == 0:
        return 0.0

    volume = 1.0 - math.exp(-n / _VOLUME_SATURATION)

    platforms = {e.platform.lower() for e in evidence}
    diversity = min(len(platforms) / _DIVERSITY_TARGET, 1.0)

    recency = sum(_recency_weight(_parse_date(e.date), today) for e in evidence) / n

    # Independence via Herfindahl concentration on per-author weight.
    author_weight: dict[str, float] = {}
    for e in evidence:
        key = (e.author or f"{e.platform}:{id(e)}").lower()
        author_weight[key] = author_weight.get(key, 0.0) + e.weight
    hhi = sum(w * w for w in author_weight.values())  # 1/k .. 1
    independence = 1.0 - hhi  # many independent voices => closer to 1

    conf = (
        _W_VOLUME * volume
        + _W_DIVERSITY * diversity
        + _W_RECENCY * recency
        + _W_INDEPENDENCE * independence
    )
    return max(0.0, min(conf, 1.0))


def build_positions(evidence: list[Evidence]) -> list[Position]:
    """Group evidence into stance camps, aggregate weight, pick the top quote."""
    by_stance: dict[Stance, list[Evidence]] = {}
    for e in evidence:
        if e.stance is Stance.NEUTRAL:
            continue
        by_stance.setdefault(e.stance, []).append(e)

    positions: list[Position] = []
    for stance, items in by_stance.items():
        items.sort(key=lambda e: e.weight, reverse=True)
        weight = sum(e.weight for e in items)
        top = items[0]
        sources = []
        for e in items[:5]:
            label = e.platform + (f" ({int(e.engagement):,})" if e.engagement else "")
            sources.append(label)
        positions.append(
            Position(
                stance=stance.value,
                weight=round(weight, 3),
                count=len(items),
                top_quote=top.text,
                who=", ".join(dict.fromkeys(sources)),
                sources=[e.url for e in items[:5] if e.url],
            )
        )
    positions.sort(key=lambda p: p.weight, reverse=True)
    return positions


def _level(x: float, low: float, high: float, labels: tuple[str, str, str]) -> str:
    return labels[0] if x < low else labels[2] if x >= high else labels[1]


def compose_read(
    claim: str,
    consensus: float,
    confidence: float,
    leaning: str,
    market: MarketSignal | None,
    thin: bool,
) -> str:
    """Deterministic one-line summary. No LLM needed - keeps the core auditable."""
    if thin or confidence < 0.35:
        base = "Insufficient signal - treat with caution"
    else:
        agree = _level(
            consensus, 0.34, 0.67,
            ("Highly contested", "Mixed", "Broad agreement"),
        )
        if leaning == "supported":
            base = f"{agree}, leaning toward the claim"
        elif leaning == "disputed":
            base = f"{agree}, leaning against the claim"
        else:
            base = f"{agree}, no clear side"
    if market is not None:
        base += f"; market puts it at {round(market.probability * 100)}%"
    sig = _level(confidence, 0.35, 0.67, ("thin", "moderate", "strong"))
    return f"{base}. Signal: {sig}."


def calibrate(
    claim: str,
    evidence: list[Evidence],
    market: MarketSignal | None = None,
    sources_hit: list[str] | None = None,
    today: date | None = None,
) -> ContestationMap:
    """End-to-end: weight evidence, compute both axes, assemble the map."""
    today = today or date.today()
    assign_weights(evidence, today)
    consensus, leaning = compute_consensus(evidence)
    confidence = compute_confidence(evidence, today)
    positions = build_positions(evidence)

    distinct_authors = len({(e.author or e.url or str(i)).lower()
                            for i, e in enumerate(evidence)})
    thin = confidence < 0.35 or len(evidence) < 3
    coverage = Coverage(
        sources_hit=sources_hit or sorted({e.platform.lower() for e in evidence}),
        item_count=len(evidence),
        distinct_authors=distinct_authors,
        thin=thin,
        notes=(["Low evidence volume - do not overclaim."] if thin else []),
    )
    read = compose_read(claim, consensus, confidence, leaning, market, thin)

    return ContestationMap(
        claim=claim,
        consensus=consensus,
        confidence=confidence,
        leaning=leaning,
        read=read,
        positions=positions,
        market_signal=market,
        coverage=coverage,
        evidence=sorted(evidence, key=lambda e: e.weight, reverse=True),
    )

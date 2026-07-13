"""The orchestrator: claim -> contestation map.

    decompose (normalize) -> search (provider) -> classify stance -> calibrate

This is the whole primitive. Everything else is an interface onto ``crowd_check``.
"""

from __future__ import annotations

from .calibrate import calibrate
from .evidence import DemoProvider, EvidenceProvider, make_provider
from .schema import ContestationMap
from .stance import StanceClassifier, label_evidence


def normalize_claim(claim: str) -> str:
    """Light normalization. (A future version can decompose compound claims.)"""
    return " ".join(claim.strip().split())


def crowd_check(
    claim: str,
    *,
    recency_days: int = 30,
    source: str = "auto",
    engine_dir: str | None = None,
    provider: EvidenceProvider | None = None,
    classifier: StanceClassifier | None = None,
    demo: bool = False,
) -> ContestationMap:
    """Map who agrees, who disputes, and how sure the signal is.

    Args:
        claim: the assertion to check, e.g. "AI agents will replace most junior dev jobs by 2027".
        recency_days: how far back the evidence window reaches.
        source: evidence source - "auto" (default), "native", "last30days", or "demo".
        engine_dir: path to a last30days install (else CROWDCHECK_LAST30DAYS_DIR).
        provider: an explicit provider instance (overrides ``source`` when given).
        classifier: stance labeler (defaults to the heuristic baseline).
        demo: shorthand for ``source="demo"`` (bundled offline evidence).

    Returns:
        A ``ContestationMap`` - a typed contract, never a true/false verdict.
    """
    claim = normalize_claim(claim)
    if provider is None:
        provider = make_provider(source, demo=demo, engine_dir=engine_dir)

    evidence, market = provider.fetch(claim, recency_days=recency_days)
    label_evidence(claim, evidence, classifier)
    cmap = calibrate(claim, evidence, market=market)
    # Honesty flag: mark output as demo whenever the (default or explicit) provider
    # is the bundled sample provider, so no one mistakes sample data for a live search.
    cmap.mode = "demo" if isinstance(provider, DemoProvider) else "live"
    return cmap

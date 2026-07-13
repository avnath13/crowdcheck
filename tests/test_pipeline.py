"""Smoke + calibration tests. Run: pytest -q"""

from __future__ import annotations

from datetime import date

from crowdcheck import crowd_check
from crowdcheck.calibrate import calibrate, compute_confidence, compute_consensus
from crowdcheck.schema import Evidence, Stance


def _ev(platform, stance, engagement, author="", d="2026-07-05"):
    return Evidence(platform=platform, text="x", author=author, date=d,
                    engagement=engagement, stance=stance, stance_confidence=0.9)


def test_demo_runs_end_to_end():
    cmap = crowd_check("AI agents will replace most junior developer jobs by 2027", demo=True)
    assert 0.0 <= cmap.consensus <= 1.0
    assert 0.0 <= cmap.confidence <= 1.0
    assert cmap.positions, "expected at least one position"
    assert cmap.leaning in {"supported", "disputed", "split"}
    assert cmap.read
    assert cmap.mode == "demo"  # demo runs must be labeled, never mistaken for live
    assert cmap.to_dict()["mode"] == "demo"


def test_unanimous_support_is_high_consensus():
    ev = [_ev("reddit", Stance.SUPPORT, 100, "a"),
          _ev("x", Stance.SUPPORT, 100, "b"),
          _ev("hackernews", Stance.SUPPORT, 100, "c")]
    from crowdcheck.calibrate import assign_weights
    assign_weights(ev, date(2026, 7, 10))
    consensus, leaning = compute_consensus(ev)
    assert consensus > 0.9
    assert leaning == "supported"


def test_balanced_is_low_consensus():
    ev = [_ev("reddit", Stance.SUPPORT, 100, "a"),
          _ev("x", Stance.DISPUTE, 100, "b")]
    from crowdcheck.calibrate import assign_weights
    assign_weights(ev, date(2026, 7, 10))
    consensus, leaning = compute_consensus(ev)
    assert consensus < 0.2
    assert leaning == "split"


def test_thin_evidence_flags_low_confidence():
    ev = [_ev("reddit", Stance.SUPPORT, 5, "a")]
    conf = compute_confidence(ev, date(2026, 7, 10))
    cmap = calibrate("c", ev, today=date(2026, 7, 10))
    assert conf < 0.5
    assert cmap.coverage.thin


def test_diversity_raises_confidence():
    single = [_ev("reddit", Stance.SUPPORT, 100, f"a{i}") for i in range(5)]
    diverse = [_ev(p, Stance.SUPPORT, 100, f"b{i}")
               for i, p in enumerate(["reddit", "x", "hackernews", "youtube", "bluesky"])]
    assert compute_confidence(diverse, date(2026, 7, 10)) > compute_confidence(single, date(2026, 7, 10))

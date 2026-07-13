"""Tests for the native keyless provider and the optional LLM stance classifier."""

from __future__ import annotations

import pytest

from crowdcheck import native
from crowdcheck.schema import Stance
from crowdcheck.stance import PromptedLLMClassifier

_REDDIT = {"data": {"children": [
    {"data": {"title": "Cursor is faster", "selftext": "", "ups": 1200,
              "permalink": "/r/x/comments/1", "author": "u/a",
              "created_utc": 1_770_000_000, "num_comments": 20, "subreddit": "programming"}},
]}}
_HN = {"hits": [
    {"title": "Agents reviewed", "points": 300, "objectID": "42", "author": "hnuser",
     "created_at": "2026-07-01T00:00:00Z", "num_comments": 5, "url": ""},
]}
_MARKET = [
    {"outcomeType": "BINARY", "probability": 0.34, "question": "Will X?",
     "volume": 5000, "url": "https://manifold.markets/x"},
    {"outcomeType": "BINARY", "probability": 0.9, "question": "Other?", "volume": 10, "url": "u2"},
    # resolved market with huge volume - must be ignored despite the volume
    {"outcomeType": "BINARY", "probability": 0.99, "question": "Resolved?",
     "volume": 999999, "isResolved": True, "url": "u3"},
]


def test_native_reddit_parse(monkeypatch):
    monkeypatch.setattr(native, "_get_json", lambda url, timeout=12: _REDDIT)
    ev = native.fetch_reddit("q")
    assert len(ev) == 1
    assert ev[0].platform == "reddit"
    assert ev[0].engagement == 1200
    assert ev[0].url.startswith("https://www.reddit.com/")
    assert ev[0].stance is Stance.NEUTRAL


_HN_COMMENTS = {"hits": [
    {"comment_text": "Cursor is much <b>faster</b> &amp; better in my experience",
     "author": "c1", "created_at": "2026-07-05T00:00:00Z", "objectID": "99"},
]}


def test_native_hn_parse(monkeypatch):
    # url-aware mock: stories for tags=story, comments for tags=comment
    monkeypatch.setattr(
        native, "_get_json",
        lambda url, timeout=12: _HN_COMMENTS if "tags=comment" in url else _HN,
    )
    ev = native.fetch_hackernews("q")
    story = next(e for e in ev if e.engagement == 300)
    assert story.platform == "hackernews" and story.date == "2026-07-01"
    # comment is included, HTML unescaped and tags stripped
    comment = next(e for e in ev if e.engagement == 0.0)
    assert "faster & better" in comment.text and "<b>" not in comment.text


def test_native_market_picks_highest_volume(monkeypatch):
    monkeypatch.setattr(native, "_get_json", lambda url, timeout=12: _MARKET)
    m = native.fetch_market("q")
    assert m is not None
    assert m.probability == 0.34  # highest-volume market wins, not highest prob
    assert m.source == "prediction market"


def test_native_provider_survives_dead_source(monkeypatch):
    def boom(url, timeout=12):
        raise OSError("network down")
    monkeypatch.setattr(native, "_get_json", boom)
    ev, market = native.NativeProvider().fetch("q")
    assert ev == [] and market is None  # degrades to empty, never crashes


def test_prompted_llm_classifier_parses():
    clf = PromptedLLMClassifier(lambda prompt: "dispute")
    stance, conf = clf.classify("claim", "text")
    assert stance is Stance.DISPUTE and conf > 0.5


def test_prompted_llm_classifier_falls_back_to_neutral():
    clf = PromptedLLMClassifier(lambda prompt: "banana")
    stance, _ = clf.classify("claim", "text")
    assert stance is Stance.NEUTRAL


def test_source_toggle_routes_providers():
    from crowdcheck.evidence import DemoProvider, LastThirtyDaysProvider, make_provider
    from crowdcheck.native import NativeProvider
    assert isinstance(make_provider("demo"), DemoProvider)
    assert isinstance(make_provider("native"), NativeProvider)
    assert isinstance(make_provider("auto"), NativeProvider)  # no engine configured here
    with pytest.raises(FileNotFoundError):
        make_provider("last30days")  # engine not installed -> clear error
    with pytest.raises(ValueError):
        make_provider("nonsense")


def test_live_hn_fetch_smoke():
    """Real network call; skips cleanly under CI, offline, or when rate-limited."""
    import os
    if os.environ.get("CI"):
        pytest.skip("skipping network test under CI")
    try:
        ev = native.fetch_hackernews("artificial intelligence")
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"network unavailable: {e}")
    assert isinstance(ev, list)

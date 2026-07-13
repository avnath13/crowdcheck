"""Stance classification: does this evidence support, dispute, or qualify the claim?

Two implementations behind one interface:

- ``HeuristicClassifier`` - zero-dependency lexicon baseline. Good enough for
  demos and offline use; not production-grade.
- ``CallableClassifier`` - wrap any function (typically an LLM call) that maps
  ``(claim, text) -> Stance``. This is the recommended path in production.

Stance labeling is the one step where an LLM meaningfully beats heuristics, so
it is deliberately pluggable rather than hard-coded.
"""

from __future__ import annotations

from typing import Callable, Protocol

from .schema import Evidence, Stance

_SUPPORT_CUES = {
    "better", "faster", "best", "love", "great", "amazing", "recommend",
    "worth it", "superior", "wins", "agree", "correct", "true", "confirmed",
    "beats", "outperforms", "improved", "solid", "reliable",
}
_DISPUTE_CUES = {
    "worse", "slower", "hate", "terrible", "overrated", "broken", "buggy",
    "disagree", "wrong", "false", "myth", "disappointing", "regret", "avoid",
    "inferior", "loses", "fails", "unreliable", "not worth",
}
_QUALIFY_CUES = {
    "depends", "it depends", "sometimes", "however", "but ", "mixed",
    "for some", "in some cases", "tradeoff", "trade-off", "caveat",
    "your mileage", "ymmv", "on the other hand",
}


class StanceClassifier(Protocol):
    def classify(self, claim: str, text: str) -> tuple[Stance, float]:
        """Return ``(stance, confidence 0..1)`` for one item vs the claim."""
        ...


class HeuristicClassifier:
    """Lexicon baseline. Deterministic, dependency-free, intentionally simple."""

    def classify(self, claim: str, text: str) -> tuple[Stance, float]:
        t = f" {text.lower()} "
        s = sum(1 for c in _SUPPORT_CUES if c in t)
        d = sum(1 for c in _DISPUTE_CUES if c in t)
        q = sum(1 for c in _QUALIFY_CUES if c in t)
        if q and abs(s - d) <= 1:
            return Stance.QUALIFY, 0.55
        if s > d:
            return Stance.SUPPORT, min(0.5 + 0.1 * (s - d), 0.9)
        if d > s:
            return Stance.DISPUTE, min(0.5 + 0.1 * (d - s), 0.9)
        return Stance.NEUTRAL, 0.4


class CallableClassifier:
    """Adapt any ``(claim, text) -> Stance | (Stance, float)`` callable (e.g. an LLM)."""

    def __init__(self, fn: Callable[[str, str], object]) -> None:
        self._fn = fn

    def classify(self, claim: str, text: str) -> tuple[Stance, float]:
        out = self._fn(claim, text)
        if isinstance(out, tuple):
            stance, conf = out
            return Stance(stance), float(conf)
        return Stance(out), 0.8


_STANCE_PROMPT = (
    "You label how a social-media item relates to a CLAIM.\n"
    "Reply with exactly one word: support, dispute, qualify, or neutral.\n"
    "- support: the item agrees the claim is true\n"
    "- dispute: the item argues the claim is false\n"
    "- qualify: it depends / conditional / mixed\n"
    "- neutral: mentions the topic without taking a side\n\n"
    'CLAIM: {claim}\nITEM: "{text}"\nLABEL:'
)


class PromptedLLMClassifier:
    """Reference LLM stance classifier - provider-agnostic.

    Pass any ``complete(prompt) -> str`` callable (OpenAI, Anthropic, a local
    model, anything). crowdcheck needs no key of its own; you supply the model.
    Unparseable replies fall back to NEUTRAL rather than guessing.
    """

    def __init__(self, complete: Callable[[str], str], prompt: str = _STANCE_PROMPT) -> None:
        self._complete = complete
        self._prompt = prompt

    def classify(self, claim: str, text: str) -> tuple[Stance, float]:
        reply = (self._complete(self._prompt.format(claim=claim, text=text)) or "").strip().lower()
        for stance in (Stance.SUPPORT, Stance.DISPUTE, Stance.QUALIFY, Stance.NEUTRAL):
            if stance.value in reply:
                conf = 0.4 if stance is Stance.NEUTRAL else 0.85
                return stance, conf
        return Stance.NEUTRAL, 0.4


def openai_compatible_complete(
    model: str,
    api_key: str,
    base_url: str = "https://api.openai.com/v1",
    temperature: float = 0.0,
):
    """Build a ``complete(prompt) -> str`` backed by any OpenAI-compatible chat API.

    BYO key/endpoint, stdlib only. Works with OpenAI, Groq, Together, or a local
    server (Ollama, LM Studio) that speaks the ``/chat/completions`` shape. Use
    with ``PromptedLLMClassifier`` for LLM-grade stance labels in headless runs.
    """
    import json
    import urllib.request

    def complete(prompt: str) -> str:
        body = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature,
                "max_tokens": 8,
            }
        ).encode()
        req = urllib.request.Request(
            base_url.rstrip("/") + "/chat/completions",
            data=body,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
            data = json.loads(r.read().decode())
        return data["choices"][0]["message"]["content"]

    return complete


def label_evidence(
    claim: str,
    evidence: list[Evidence],
    classifier: StanceClassifier | None = None,
    *,
    respect_existing: bool = True,
) -> list[Evidence]:
    """Label stances in place. Pre-labeled items are kept when ``respect_existing``."""
    clf = classifier or HeuristicClassifier()
    for e in evidence:
        if respect_existing and e.stance is not Stance.NEUTRAL and e.stance_confidence >= 0.6:
            continue
        stance, conf = clf.classify(claim, e.text)
        e.stance, e.stance_confidence = stance, conf
    return evidence

"""Evidence providers: where the raw, engagement-scored items come from.

``crowd_check`` owns the judgment layer and treats retrieval as pluggable.
Three providers ship in the box:

- ``LastThirtyDaysProvider`` (recommended) - shells out to the last30days engine
  (https://github.com/mvanhorn/last30days-skill), which does the hard part:
  parallel fan-out across Reddit/X/YouTube/HN/TikTok/prediction-markets and
  engagement scoring. crowdcheck consumes its ranked evidence.
- ``NativeProvider`` (zero-setup fallback, see ``native.py``) - keyless Hacker
  News + a prediction market, and best-effort Reddit. Lighter coverage, no setup.
- ``DemoProvider`` - bundled, pre-labeled sample evidence for ``--demo`` and tests.

Bring your own by implementing ``fetch(claim) -> (list[Evidence], MarketSignal | None)``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Protocol

from .schema import Evidence, MarketSignal, Stance


class EvidenceProvider(Protocol):
    def fetch(self, claim: str, recency_days: int = 30) -> tuple[list[Evidence], MarketSignal | None]:
        ...


# --------------------------------------------------------------------------- #
# Demo provider
# --------------------------------------------------------------------------- #
def _demo_path() -> Path:
    # examples/ sits next to the installed package or at the repo root.
    here = Path(__file__).resolve()
    for cand in (
        here.parent.parent.parent / "examples" / "demo_evidence.json",  # repo layout
        here.parent / "examples" / "demo_evidence.json",                # packaged
    ):
        if cand.exists():
            return cand
    raise FileNotFoundError("demo_evidence.json not found")


class DemoProvider:
    """Returns bundled sample evidence so the tool runs with zero configuration."""

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path else _demo_path()

    def fetch(self, claim: str, recency_days: int = 30) -> tuple[list[Evidence], MarketSignal | None]:
        data = json.loads(self._path.read_text())
        items = [
            Evidence(
                platform=r["platform"],
                text=r["text"],
                url=r.get("url", ""),
                author=r.get("author", ""),
                date=r.get("date", ""),
                engagement=float(r.get("engagement", 0)),
                stance=Stance(r.get("stance", "neutral")),
                stance_confidence=float(r.get("stance_confidence", 0.8)),
            )
            for r in data["evidence"]
        ]
        market = None
        if data.get("market_signal"):
            m = data["market_signal"]
            market = MarketSignal(
                question=m["question"],
                probability=float(m["probability"]),
                source=m.get("source", "prediction market"),
                url=m.get("url", ""),
            )
        return items, market


# --------------------------------------------------------------------------- #
# last30days engine adapter
# --------------------------------------------------------------------------- #
_CLUSTER_ITEM = re.compile(
    r"\[(?P<platform>\w+)\]\s*(?P<title>.+?)(?:\s*\((?P<meta>[^)]*)\))?$"
)
_ENGAGEMENT = re.compile(r"([\d,]+)\s*(?:up|upvotes|likes|views|points|pts)", re.I)


class LastThirtyDaysProvider:
    """Adapter around the last30days research engine.

    Set ``CROWDCHECK_LAST30DAYS_DIR`` to the skill directory, or pass ``engine_dir``.
    This is a best-effort parser of the engine's evidence block; stance labels
    are left NEUTRAL for the classifier to fill in downstream.
    """

    def __init__(self, engine_dir: str | Path | None = None, python: str = "python3") -> None:
        self._dir = self._resolve_dir(engine_dir)
        self._python = python

    @staticmethod
    def _resolve_dir(engine_dir: str | Path | None) -> Path:
        candidates = [engine_dir, os.environ.get("CROWDCHECK_LAST30DAYS_DIR")]
        candidates += [
            Path.home() / ".claude/skills/last30days",
            Path.home() / ".openclaw/skills/last30days",
        ]
        for c in candidates:
            if not c:
                continue
            p = Path(c)
            if (p / "scripts" / "last30days.py").exists():
                return p
        raise FileNotFoundError(
            "last30days engine not found. Install it "
            "(https://github.com/mvanhorn/last30days-skill) and set "
            "CROWDCHECK_LAST30DAYS_DIR, or use the demo provider."
        )

    def fetch(self, claim: str, recency_days: int = 30) -> tuple[list[Evidence], MarketSignal | None]:
        script = self._dir / "scripts" / "last30days.py"
        proc = subprocess.run(
            [self._python, str(script), claim, "--emit", "md"],
            cwd=str(self._dir),
            capture_output=True,
            text=True,
            timeout=600,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"last30days engine failed: {proc.stderr[-500:]}")
        return self._parse(proc.stdout), None

    @staticmethod
    def _parse(md: str) -> list[Evidence]:
        """Extract items from the engine's ranked-evidence block (best-effort)."""
        items: list[Evidence] = []
        for line in md.splitlines():
            line = line.strip().lstrip("-* ")
            m = _CLUSTER_ITEM.search(line)
            if not m:
                continue
            meta = m.group("meta") or ""
            eng = _ENGAGEMENT.search(meta)
            engagement = float(eng.group(1).replace(",", "")) if eng else 0.0
            items.append(
                Evidence(
                    platform=m.group("platform").lower(),
                    text=m.group("title").strip(),
                    engagement=engagement,
                )
            )
        return items


def make_provider(
    source: str = "auto",
    *,
    demo: bool = False,
    engine_dir: str | Path | None = None,
) -> EvidenceProvider:
    """Build an evidence provider by name - the one place the source toggle lives.

    ``source``:
      - ``"auto"``       (default) last30days if configured (``engine_dir`` or
                         ``CROWDCHECK_LAST30DAYS_DIR``), otherwise native keyless.
      - ``"native"``     Reddit + Hacker News + a prediction market. No keys.
      - ``"last30days"`` the last30days engine (raises ``FileNotFoundError`` if
                         it can't be found). Adds X, YouTube, TikTok, and more.
      - ``"demo"``       bundled offline sample evidence.
    """
    source = (source or "auto").lower()
    if demo or source == "demo":
        return DemoProvider()
    if source == "native":
        from .native import NativeProvider

        return NativeProvider()
    if source == "last30days":
        return LastThirtyDaysProvider(engine_dir)
    if source != "auto":
        raise ValueError(f"unknown source {source!r}; use auto|native|last30days|demo")
    # auto: last30days when the user has pointed us at it, else native keyless.
    if engine_dir or os.environ.get("CROWDCHECK_LAST30DAYS_DIR"):
        try:
            return LastThirtyDaysProvider(engine_dir)
        except FileNotFoundError:
            pass
    from .native import NativeProvider

    return NativeProvider()


def default_provider(demo: bool = False) -> EvidenceProvider:
    """Back-compat shim for the ``auto`` provider (or demo)."""
    return make_provider("auto", demo=demo)

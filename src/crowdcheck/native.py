"""Native keyless evidence provider.

Fetches directly from public, no-key endpoints so crowdcheck works end to end
with **no external tool and no API keys**:

  - Reddit       - public search JSON (engagement = upvotes)
  - Hacker News  - Algolia search API (engagement = points)
  - Manifold     - keyless prediction markets, for the market signal

stdlib only (urllib), so the core stays dependency-free. Each source is fetched
in parallel and fails independently: a dead or rate-limited source degrades
coverage but never crashes the run.
"""

from __future__ import annotations

import html
import json
import re
import ssl
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .schema import Evidence, MarketSignal, Stance

_UA = "crowdcheck/0.1 (+https://github.com/avnath13/crowdcheck)"
_TIMEOUT = 12

# On macOS a stock python.org interpreter often ships without a usable CA
# bundle, so every HTTPS call fails with CERTIFICATE_VERIFY_FAILED. Prefer
# certifi's bundle when it is installed; otherwise fall back to the system default.
try:  # pragma: no cover - environment dependent
    import certifi

    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:  # certifi not installed
    _SSL_CTX = ssl.create_default_context()


def _get_json(url: str, timeout: int = _TIMEOUT):
    req = urllib.request.Request(
        url, headers={"User-Agent": _UA, "Accept": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8", "replace"))


# Keyword search engines (Reddit, HN) return far better recall from the content
# words of a claim than from the whole sentence. Strip filler, keep the nouns.
_STOPWORDS = frozenset("""
a an the is are was were be been being do does did will would should could can
may might must of to in on for and or but than then that this these those it its
as at by with from into about most more less make makes made making really
actually vs versus who what when why how not no yes very just also only over
under out up down off your you they we our their he she his her them
""".split())


def _keywords(claim: str, limit: int = 6) -> str:
    """Reduce a claim to its content words for a keyword search API."""
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'+\-]*", claim)
    kept = [w for w in words if w.lower() not in _STOPWORDS and len(w) > 1]
    return " ".join((kept or words)[:limit])


def _iso_from_epoch(epoch) -> str:
    try:
        return datetime.fromtimestamp(float(epoch), tz=timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return ""


def fetch_reddit(query: str, limit: int = 25) -> list[Evidence]:
    """Reddit public search, sorted by top over the last month. No key."""
    q = urllib.parse.quote(_keywords(query))
    url = (
        f"https://www.reddit.com/search.json?q={q}"
        f"&sort=top&t=month&limit={limit}&raw_json=1"
    )
    data = _get_json(url)
    out: list[Evidence] = []
    for child in data.get("data", {}).get("children", []):
        d = child.get("data", {})
        title = (d.get("title") or "").strip()
        body = (d.get("selftext") or "").strip()
        if not title:
            continue
        text = title if not body else f"{title} - {body[:220]}"
        out.append(
            Evidence(
                platform="reddit",
                text=text,
                url="https://www.reddit.com" + d.get("permalink", ""),
                author=d.get("author", "") or "",
                date=_iso_from_epoch(d.get("created_utc")),
                engagement=float(d.get("ups", 0) or 0),
                stance=Stance.NEUTRAL,
            )
        )
    return out


def _hn_url(keywords: str, tag: str, limit: int) -> str:
    since = int((datetime.now(timezone.utc) - timedelta(days=30)).timestamp())
    q = urllib.parse.quote(keywords)
    return (
        f"https://hn.algolia.com/api/v1/search?query={q}&tags={tag}"
        f"&numericFilters=created_at_i>{since}&hitsPerPage={limit}"
        f"&removeWordsIfNoResults=lastWords"  # degrade gracefully for long claims
    )


def _clean_html(text: str | None) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_hackernews(query: str, limit: int = 30) -> list[Evidence]:
    """Hacker News stories + comments via the Algolia search API. No key.

    Comments are opinion-rich (better stance material than titles). HN does not
    expose per-comment scores, so comments carry no engagement weight of their own.
    """
    kw = _keywords(query)
    out: list[Evidence] = []

    for h in _get_json(_hn_url(kw, "story", limit)).get("hits", []):
        title = (h.get("title") or h.get("story_title") or "").strip()
        if not title:
            continue
        out.append(
            Evidence(
                platform="hackernews",
                text=title,
                url=h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                author=h.get("author", "") or "",
                date=(h.get("created_at") or "")[:10],
                engagement=float(h.get("points", 0) or 0),
                stance=Stance.NEUTRAL,
            )
        )

    try:  # comments are a bonus; never let them break the story results
        for h in _get_json(_hn_url(kw, "comment", limit)).get("hits", []):
            text = _clean_html(h.get("comment_text"))
            if not text:
                continue
            out.append(
                Evidence(
                    platform="hackernews",
                    text=text[:240],
                    url=f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                    author=h.get("author", "") or "",
                    date=(h.get("created_at") or "")[:10],
                    engagement=0.0,
                    stance=Stance.NEUTRAL,
                )
            )
    except Exception:  # noqa: BLE001
        pass

    return out


def fetch_market(query: str) -> MarketSignal | None:
    """Best-matching binary prediction market from Manifold. No key."""
    q = urllib.parse.quote(_keywords(query))
    url = f"https://api.manifold.markets/v0/search-markets?term={q}&limit=12"
    data = _get_json(url)
    best: tuple[float, dict] | None = None
    for m in data if isinstance(data, list) else []:
        # BINARY, has a live probability, and is NOT already resolved
        # (a resolved market's probability is the outcome, not a live bet).
        if (m.get("outcomeType") != "BINARY" or m.get("probability") is None
                or m.get("isResolved")):
            continue
        vol = float(m.get("volume", 0) or 0)
        if best is None or vol > best[0]:
            best = (vol, m)
    if best is None:
        return None
    m = best[1]
    return MarketSignal(
        question=m.get("question", ""),
        probability=float(m["probability"]),
        source="prediction market",
        url=m.get("url", ""),
    )


class NativeProvider:
    """Self-contained, keyless provider: Reddit + Hacker News + a prediction market.

    This is what makes crowdcheck work on its own with no external tool. Sources
    are fetched in parallel; any that fail are simply skipped.
    """

    def __init__(self, sources: tuple[str, ...] = ("reddit", "hackernews", "market")):
        self._sources = sources

    def fetch(self, claim: str, recency_days: int = 30) -> tuple[list[Evidence], MarketSignal | None]:
        tasks = {}
        with ThreadPoolExecutor(max_workers=3) as ex:
            if "reddit" in self._sources:
                tasks["reddit"] = ex.submit(fetch_reddit, claim)
            if "hackernews" in self._sources:
                tasks["hackernews"] = ex.submit(fetch_hackernews, claim)
            if "market" in self._sources:
                tasks["market"] = ex.submit(fetch_market, claim)

            evidence: list[Evidence] = []
            market: MarketSignal | None = None
            for name, fut in tasks.items():
                try:
                    result = fut.result(timeout=_TIMEOUT + 5)
                except Exception as e:  # noqa: BLE001 - surface why, never hide it
                    print(
                        f"crowdcheck: '{name}' source unavailable "
                        f"({type(e).__name__}: {e})",
                        file=sys.stderr,
                    )
                    continue
                if name == "market":
                    market = result
                elif result:
                    evidence.extend(result)
        return evidence, market

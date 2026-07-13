"""Render a ContestationMap for humans (CLI) and machines (JSON)."""

from __future__ import annotations

import json

from .schema import ContestationMap

_BAR_WIDTH = 24
_STANCE_GLYPH = {"support": "＋", "dispute": "－", "qualify": "≈", "neutral": "·"}


def to_json(cmap: ContestationMap, include_evidence: bool = True, indent: int = 2) -> str:
    return json.dumps(cmap.to_dict(include_evidence=include_evidence), indent=indent)


def _bar(value: float, width: int = _BAR_WIDTH) -> str:
    filled = int(round(value * width))
    return "█" * filled + "░" * (width - filled)


def to_text(cmap: ContestationMap, color: bool = True) -> str:
    """Compact terminal view of the contestation map."""
    def c(code: str, s: str) -> str:
        return f"\033[{code}m{s}\033[0m" if color else s

    lines: list[str] = []
    if cmap.mode == "demo":
        lines.append(c("33", "⚠ DEMO - bundled sample evidence, not a live search "
                             "(install a provider for real results)"))
        lines.append("")
    lines.append(c("1", f"claim  {cmap.claim}"))
    lines.append("")
    lines.append(f"  consensus   {_bar(cmap.consensus)}  {cmap.consensus:.2f}  "
                 f"({'contested' if cmap.consensus < 0.5 else 'agreeing'})")
    lines.append(f"  confidence  {_bar(cmap.confidence)}  {cmap.confidence:.2f}  "
                 f"({'thin' if cmap.confidence < 0.5 else 'solid'})")
    lines.append("")
    lines.append(c("1", f"  → {cmap.read}"))
    lines.append("")

    if cmap.market_signal:
        m = cmap.market_signal
        lines.append(c("36", f"  market  {m.source}: {round(m.probability * 100)}%  \"{m.question}\""))
        lines.append("")

    lines.append("  positions")
    for p in cmap.positions:
        glyph = _STANCE_GLYPH.get(p.stance, "·")
        head = f"    {glyph} {p.stance:<8} {int(p.weight * 100):>3}%  ({p.count})"
        lines.append(c("33" if p.stance == "dispute" else "32" if p.stance == "support" else "37", head))
        quote = p.top_quote if len(p.top_quote) <= 88 else p.top_quote[:85] + "..."
        lines.append(f"        “{quote}”")
        if p.who:
            lines.append(c("90", f"        {p.who}"))
    lines.append("")

    cov = cmap.coverage
    lines.append(c("90", f"  coverage  {cov.item_count} items · "
                          f"{len(cov.sources_hit)} sources ({', '.join(cov.sources_hit)}) · "
                          f"{cov.distinct_authors} authors"
                          + ("  ⚠ thin" if cov.thin else "")))
    return "\n".join(lines)

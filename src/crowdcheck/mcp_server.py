"""MCP server - the headline interface. Exposes one tool: ``crowd_check``.

Run it:

    pip install "crowdcheck[mcp]"
    crowdcheck-mcp                 # stdio transport

Register it with an MCP client (e.g. Claude Code / Claude Desktop):

    {
      "mcpServers": {
        "crowdcheck": { "command": "crowdcheck-mcp" }
      }
    }

The tool returns the contestation-map JSON contract so an agent can branch on
``consensus`` / ``confidence`` before it asserts or acts on a claim.
"""

from __future__ import annotations

import json

from .pipeline import crowd_check as _crowd_check

_INSTRUCTIONS = (
    "Call crowd_check before asserting a contestable claim to a user or acting "
    "on it. It returns a contestation map, NOT true/false. Interpret it as:\n"
    "- high confidence + high consensus  -> safe to state plainly\n"
    "- high confidence + low consensus   -> state the claim is contested; show both sides\n"
    "- low confidence (thin)             -> do not overclaim; flag uncertainty\n"
    "Use the `positions` array to represent each side and `market_signal` for odds.\n"
    "IMPORTANT: `consensus` means people AGREE, not that the claim is TRUE. Popular "
    "claims can be wrong. High consensus is 'widely believed', never 'correct'. For "
    "settled-fact questions, corroborate with an authoritative source; this tool maps "
    "the conversation, it does not verify facts."
)


def _run(claim: str, recency_days: int = 30, source: str = "auto", demo: bool = False) -> dict:
    cmap = _crowd_check(claim, recency_days=recency_days, source=source, demo=demo)
    return cmap.to_dict(include_evidence=True)


def build_server():
    """Construct the FastMCP server. Imported lazily so the core stays dep-free."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as e:  # pragma: no cover
        raise SystemExit(
            "The MCP extra is not installed. Run: pip install \"crowdcheck[mcp]\""
        ) from e

    mcp = FastMCP("crowdcheck", instructions=_INSTRUCTIONS)

    @mcp.tool()
    def crowd_check(
        claim: str, recency_days: int = 30, source: str = "auto", demo: bool = False
    ) -> str:
        """Map who agrees/disputes a claim and how sure the signal is.

        Args:
            claim: the assertion to check, e.g. "AI agents will replace most junior dev jobs by 2027".
            recency_days: evidence window in days (default 30).
            source: "auto" (default), "native" (Reddit+HN+market, no keys), or
                "last30days" for broader coverage (X, YouTube, TikTok) when that
                engine is installed.
            demo: use bundled offline sample evidence (no API keys needed).

        Returns:
            JSON contestation map: consensus, confidence, leaning, read,
            positions[], market_signal, coverage, evidence[]. NOT a verdict.
        """
        return json.dumps(_run(claim, recency_days=recency_days, source=source, demo=demo))

    return mcp


def main() -> None:
    build_server().run()


if __name__ == "__main__":
    main()

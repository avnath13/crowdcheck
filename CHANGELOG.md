# Changelog

All notable changes to this project are documented here.

## [0.1.0] - 2026-07-13

Initial release. `crowdcheck` is the contestation and calibration layer on top of
[last30days](https://github.com/mvanhorn/last30days-skill): last30days retrieves and
engagement-ranks the evidence, `crowdcheck` turns it into a consensus/confidence map
an agent can act on. Runs against last30days (recommended) or a keyless fallback.

- `crowd_check(claim)` primitive that returns a **contestation map** (not a
  true/false verdict): `consensus`, `confidence`, weighted `positions`,
  optional `market_signal`, and cited `evidence`.
- Two-axis calibration: **consensus** (do people agree?) vs **confidence**
  (do we have enough signal to say anything?).
- MCP server exposing the `crowd_check` tool (headline interface).
- CLI with a zero-config `--demo` mode, and a `mode` field (`live`/`demo`) on the
  contract plus a DEMO banner so sample data is never mistaken for a live search.
- **Native keyless provider** (default): Reddit + Hacker News + a prediction
  market (Manifold), fetched in parallel with no API keys and no external tool.
- Optional `PromptedLLMClassifier` (BYO model) + `openai_compatible_complete`
  helper for LLM-grade stance labels; heuristic stays the zero-key default.
- Live-search robustness: certifi-based SSL via the `[native]` extra (fixes
  macOS `CERTIFICATE_VERIFY_FAILED`), keyword extraction from claims for better
  recall, Hacker News stories **and** comments, graceful Algolia fallback for
  long queries, per-source error surfacing on stderr, and a thin-result hint
  that points to the last30days engine.
- `LastThirtyDaysProvider` retained as an optional booster for full
  multi-platform breadth, selectable with a one-flag toggle: `--source
  last30days` (CLI), `source="last30days"` (Python), or `source` on the MCP
  tool. `auto` uses the engine when `CROWDCHECK_LAST30DAYS_DIR` / `--last30days-dir`
  is set, else the native keyless provider.

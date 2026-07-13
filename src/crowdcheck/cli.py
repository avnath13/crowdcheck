"""crowdcheck CLI - a thin surface over ``crowd_check`` for demos and scripting.

    crowdcheck "AI agents will replace most junior developer jobs by 2027" --demo
    crowdcheck "self-hosting open models is cheaper than APIs at scale" --json
    echo "React Server Components are production ready" | crowdcheck --demo
"""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .pipeline import crowd_check
from .render import to_json, to_text


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="crowdcheck",
        description="Map who agrees, who disputes, and how sure the signal is "
                    "- engagement-weighted and cited, from the last 30 days.",
    )
    p.add_argument("claim", nargs="?", help="the claim to check (or pipe via stdin)")
    p.add_argument("--source", choices=["auto", "native", "last30days", "demo"], default="auto",
                   help="evidence source (default: auto). 'last30days' needs the engine installed")
    p.add_argument("--last30days-dir", metavar="PATH",
                   help="path to a last30days install (or set CROWDCHECK_LAST30DAYS_DIR)")
    p.add_argument("--demo", action="store_true",
                   help="shorthand for --source demo (bundled offline evidence, zero setup)")
    p.add_argument("--json", action="store_true", help="emit the raw JSON contract")
    p.add_argument("--no-evidence", action="store_true",
                   help="omit the evidence array from JSON output")
    p.add_argument("--recency-days", type=int, default=30,
                   help="evidence window in days (default: 30)")
    p.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    p.add_argument("--version", action="version", version=f"crowdcheck {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    claim = args.claim or (sys.stdin.read().strip() if not sys.stdin.isatty() else "")
    if not claim:
        build_parser().print_help()
        return 2

    source = "demo" if args.demo else args.source
    try:
        cmap = crowd_check(claim, recency_days=args.recency_days,
                           source=source, engine_dir=args.last30days_dir)
    except FileNotFoundError as e:
        print(f"error: {e}\nhint: use --source native (no setup) or --demo to try it.",
              file=sys.stderr)
        return 1

    if args.json:
        print(to_json(cmap, include_evidence=not args.no_evidence))
    else:
        print(to_text(cmap, color=not args.no_color))

    # Point users to the power mode exactly when the keyless default falls short.
    if (cmap.mode == "live" and cmap.coverage.thin and source in ("auto", "native")
            and not (args.last30days_dir or os.environ.get("CROWDCHECK_LAST30DAYS_DIR"))):
        print(
            "\ntip: thin result. Reddit is often blocked without keys - for fuller "
            "coverage install the last30days engine and set CROWDCHECK_LAST30DAYS_DIR "
            "(see the README), or run it inside an agent so it reasons over the quotes.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

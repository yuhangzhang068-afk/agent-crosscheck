"""Command-line interface: ``verify``, ``heuristic-baseline`` and ``bench``.

Each sub-command is a thin argument parser; the work lives in the module that
the handler imports (``verify.py``, ``heuristic.py``, ``bench.py``).
"""

import argparse

from . import __version__

COMMANDS = ("verify", "heuristic-baseline", "bench")


def build_parser():
    """Return the argument parser with the three sub-commands registered."""
    parser = argparse.ArgumentParser(
        prog="crosscheck",
        description="Cross-check an AI-written analysis report against its own data.",
    )
    parser.add_argument("--version", action="version", version=f"crosscheck {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    verify = sub.add_parser(
        "verify",
        help="deterministic check of every claim against the pack (numbers, counts, hashes)",
    )
    verify.add_argument("pack_dir", help="artifact pack directory")
    verify.add_argument("--out", help="write the JSON report to this file")

    heuristic = sub.add_parser(
        "heuristic-baseline",
        help="rule-based baseline (not an AI): causal wording and direction signs",
    )
    heuristic.add_argument("pack_dir", help="artifact pack directory")
    heuristic.add_argument("--out", help="write the JSON report to this file")

    bench = sub.add_parser(
        "bench",
        help="inject known errors into clean packs and score detection",
    )
    bench.add_argument("--seed", type=int, default=7, help="first RNG seed (default 7)")
    bench.add_argument("--n", type=int, default=20, help="clean packs per run (default 20)")
    bench.add_argument("--out", default="bench_out", help="output directory")

    return parser


def main(argv=None):
    """Parse ``argv`` and dispatch; returns the process exit code."""
    args = build_parser().parse_args(argv)
    print(f"not implemented: {args.command}")
    return 2

"""Command-line interface: ``verify``, ``heuristic-baseline`` and ``bench``.

Each sub-command is a thin argument parser; the work lives in the module that
the handler imports (``verify.py``, ``heuristic.py``, ``bench.py``).
"""

import argparse
import json
import sys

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


def write_report(path, report):
    """Write a JSON report with LF endings."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def run_verify(args):
    """``crosscheck verify``: deterministic check of every claim."""
    from .pack import PackError
    from .verify import exit_code, format_line, format_summary, verify_pack

    try:
        report = verify_pack(args.pack_dir)
    except PackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    for item in report["results"]:
        print(format_line(item))
    print(format_summary(report["summary"]))
    if args.out:
        write_report(args.out, report)
    return exit_code(report["results"])


def run_heuristic_baseline(args):
    """``crosscheck heuristic-baseline``: the two rule programs (not an AI)."""
    from .heuristic import exit_code, format_finding, run_heuristics
    from .pack import PackError

    try:
        report = run_heuristics(args.pack_dir)
    except PackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    print("heuristic-baseline (rule program, not an AI)")
    for item in report["findings"]:
        print(format_finding(item))
    print(f"{len(report['findings'])} finding(s)")
    if args.out:
        write_report(args.out, report)
    return exit_code(report["findings"])


def run_bench(args):
    """``crosscheck bench``: implant known errors and score both tools."""
    from .bench import BenchError, format_table
    from .bench import run_bench as build_and_score
    from .pack import PackError

    try:
        report = build_and_score(args.seed, args.n, args.out)
    except (BenchError, PackError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    print(format_table(report))
    print(f"\ntruth: {args.out}/truth.json    report: {args.out}/bench_report.json")
    return 0


HANDLERS = {"verify": run_verify, "heuristic-baseline": run_heuristic_baseline,
            "bench": run_bench}


def main(argv=None):
    """Parse ``argv`` and dispatch; returns the process exit code."""
    args = build_parser().parse_args(argv)
    handler = HANDLERS.get(args.command)
    if handler is None:
        print(f"not implemented: {args.command}")
        return 2
    return handler(args)

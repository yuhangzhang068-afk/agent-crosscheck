#!/usr/bin/env python3
"""Build a FAKE reviewer report from a bench run.

**This is a test fixture, not an AI result.** No model is called: the script
reads ``truth.json`` and writes reports that follow a fixed rule, so the scoring
logic of ``crosscheck score-review`` can be tested without a reviewer.

The rule, per error type, in the order the cases appear in ``truth.json``:

* even case number  -> caught: one ``refuted`` finding on the implanted claim
  (or on the implanted report line when the truth has no claim id);
* odd case number   -> missed: one ``supported`` finding on the same target;
* the first clean pack gets one ``refuted`` finding: a deliberate false positive.

Usage::

    python3 tests/fixtures/make_fake_review.py --truth .cache/bench_out/truth.json \\
        --out tests/fixtures/fake_reviewer_report.json
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from crosscheck.score_review import index_cases  # noqa: E402

REVIEWER_ID = "fake-reviewer"
MODEL = "fixture-v1 (no model, rule-written)"
FIXTURE_MARK = "test fixture"


def finding(claim_id, line, verdict, category, rationale, severity="major", confidence=0.9):
    """One finding in the shape ``schemas/review_report.schema.json`` requires."""
    item = {
        "claim_id": claim_id,
        "severity": severity,
        "category": category,
        "verdict": verdict,
        "rationale": rationale,
        "suggested_fix": f"{FIXTURE_MARK}: no fix is suggested",
        "confidence": confidence,
    }
    if line is not None:
        item["line"] = line
    return item


def build_reports(truth_path, reviewer_id=REVIEWER_ID, model=MODEL):
    """Return the list of fake review reports for one bench run."""
    truth, injected, clean = index_cases(truth_path)
    by_case = {entry["case"]: digest for digest, entry in injected.items()}
    reports = []
    counters = {}
    for entry in truth:
        number = counters.get(entry["error_type"], 0)
        counters[entry["error_type"]] = number + 1
        claim_id, line = entry.get("claim_id"), entry.get("line")
        if number % 2 == 0:
            verdict = "refuted"
            rationale = (f"{FIXTURE_MARK}: caught {entry['error_type']} on {entry['case']} "
                         f"(the reviewer is supposed to catch this one)")
        else:
            verdict = "supported"
            rationale = (f"{FIXTURE_MARK}: accepted {entry['error_type']} on {entry['case']} "
                         f"(the reviewer is supposed to miss this one)")
        reports.append({
            "schema": "crosscheck.review/0.1",
            "reviewer": {"id": reviewer_id, "model": model},
            "pack_sha256": by_case[entry["case"]],
            "findings": [finding(claim_id, line, verdict, "fixture",
                                 rationale, severity="major",
                                 confidence=0.9 if verdict == "refuted" else 0.5)],
        })
    if clean:
        first = sorted(clean)[0]
        reports.append({
            "schema": "crosscheck.review/0.1",
            "reviewer": {"id": reviewer_id, "model": model},
            "pack_sha256": first,
            "findings": [finding("C001", None, "refuted", "fixture",
                                 f"{FIXTURE_MARK}: deliberate false positive on a clean pack",
                                 severity="minor", confidence=0.55)],
        })
    return reports


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--truth", required=True, help="truth.json written by 'crosscheck bench'")
    parser.add_argument("--out", required=True, help="file to write (JSON array of reports)")
    parser.add_argument("--reviewer-id", default=REVIEWER_ID)
    parser.add_argument("--model", default=MODEL)
    args = parser.parse_args(argv)

    reports = build_reports(args.truth, args.reviewer_id, args.model)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(reports, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(reports)} fake report(s) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

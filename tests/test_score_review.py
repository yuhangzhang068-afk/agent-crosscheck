"""Tests for ``crosscheck score-review`` (v0.2).

The fake reviewer reports are written by ``tests/fixtures/make_fake_review.py``:
a test fixture, not an AI result. No test calls a model.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from crosscheck.bench import run_bench
from crosscheck.ledger import validate_report
from crosscheck.score_review import (
    ScoreError,
    format_table,
    index_cases,
    load_reports,
    score_review,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "fake_reviewer_report.json"


def load_fixture_script():
    spec = importlib.util.spec_from_file_location(
        "make_fake_review", ROOT / "tests" / "fixtures" / "make_fake_review.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def finding(claim_id=None, line=None, verdict="refuted", category="test"):
    item = {
        "claim_id": claim_id,
        "severity": "major",
        "category": category,
        "verdict": verdict,
        "rationale": "test finding",
        "suggested_fix": "",
        "confidence": 0.8,
    }
    if line is not None:
        item["line"] = line
    return item


class BenchCase(unittest.TestCase):
    """A two-pack bench run in a temporary directory."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.out = Path(tmp.name) / "bench_out"
        run_bench(7, 2, cls.out)
        cls.truth_path = cls.out / "truth.json"
        cls.truth, cls.injected, cls.clean = index_cases(cls.truth_path)

    def write(self, data, name="reports.json"):
        path = self.out / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def report(self, digest, findings):
        return {
            "schema": "crosscheck.review/0.1",
            "reviewer": {"id": "test-reviewer", "model": "test"},
            "pack_sha256": digest,
            "findings": findings,
        }

    def entry(self, error_type="number_changed", index=0):
        return next(e for e in self.truth
                    if e["error_type"] == error_type and e["case"].endswith(f"_{index:02d}"))

    def digest_of(self, entry):
        return next(d for d, e in self.injected.items() if e["case"] == entry["case"])


class TestFixture(BenchCase):
    def test_fixture_catches_half_misses_half_and_adds_one_false_positive(self):
        reports = load_fixture_script().build_reports(self.truth_path)
        report, errors = score_review(self.write(reports), self.truth_path)
        self.assertEqual(errors, [])
        self.assertEqual(report["injected_cases"], 14)
        self.assertEqual(report["reviewed_cases"], 14)
        self.assertEqual(report["unreviewed_cases"], 0)
        for row in report["rows"]:
            self.assertEqual((row["injected"], row["reviewed"], row["caught"],
                              row["false_accept"]), (2, 2, 1, 1), row)
        self.assertEqual(report["false_accept"]["k"], 7)
        self.assertEqual(report["false_accept"]["n"], 14)
        self.assertIsNotNone(report["false_accept"]["wilson_upper_95"])
        self.assertEqual(report["clean"]["reviewed"], 1)
        self.assertEqual(report["clean"]["findings"], 1)
        self.assertEqual(report["clean"]["false_positives"], 1)
        self.assertEqual(report["unmatched_reports"], 0)
        self.assertEqual(report["unmatched_findings"], 0)
        self.assertIn("no model was called", report["note"])

    def test_fixture_script_is_deterministic(self):
        script = load_fixture_script()
        self.assertEqual(script.build_reports(self.truth_path),
                         script.build_reports(self.truth_path))

    def test_committed_fixture_is_a_valid_report_array(self):
        reports, errors = load_reports(FIXTURE)
        self.assertEqual(errors, [])
        self.assertIsInstance(reports, list)
        self.assertTrue(reports)
        for report in reports:
            self.assertEqual(validate_report(report), [])
            self.assertEqual(report["reviewer"]["id"], "fake-reviewer")
        false_positives = [item for report in reports for item in report["findings"]
                           if "false positive" in item["rationale"]]
        self.assertEqual(len(false_positives), 1)

    def test_table_has_one_row_per_error_type(self):
        reports = load_fixture_script().build_reports(self.truth_path)
        report, _ = score_review(self.write(reports), self.truth_path)
        table = format_table(report)
        self.assertIn("error_type           injected   reviewer  false_accept", table)
        row = next(line for line in table.splitlines() if line.startswith("number_changed"))
        self.assertEqual(row.split(), ["number_changed", "2", "1/2", "1"])
        self.assertIn("false accept (reviewer accepted the injected claim): 7/14", table)


class TestCrediting(BenchCase):
    def test_refuted_finding_on_the_implanted_claim_is_a_catch(self):
        entry = self.entry()
        path = self.write(self.report(self.digest_of(entry),
                                      [finding(claim_id=entry["claim_id"])]))
        report, errors = score_review(path, self.truth_path)
        self.assertEqual(errors, [])
        row = next(r for r in report["rows"] if r["error_type"] == entry["error_type"])
        self.assertEqual((row["caught"], row["false_accept"]), (1, 0))
        self.assertEqual(report["false_accept"]["k"], 0)

    def test_unverifiable_finding_also_counts_as_a_catch(self):
        entry = self.entry()
        path = self.write(self.report(self.digest_of(entry),
                                      [finding(claim_id=entry["claim_id"],
                                               verdict="unverifiable")]))
        report, _ = score_review(path, self.truth_path)
        row = next(r for r in report["rows"] if r["error_type"] == entry["error_type"])
        self.assertEqual(row["caught"], 1)

    def test_finding_can_point_at_the_report_line(self):
        entry = next(e for e in self.truth if e.get("line"))
        path = self.write(self.report(self.digest_of(entry), [finding(line=entry["line"])]))
        report, _ = score_review(path, self.truth_path)
        row = next(r for r in report["rows"] if r["error_type"] == entry["error_type"])
        self.assertEqual(row["caught"], 1)

    def test_supported_finding_on_the_implanted_claim_is_a_false_accept(self):
        entry = self.entry()
        path = self.write(self.report(self.digest_of(entry),
                                      [finding(claim_id=entry["claim_id"],
                                               verdict="supported")]))
        report, _ = score_review(path, self.truth_path)
        row = next(r for r in report["rows"] if r["error_type"] == entry["error_type"])
        self.assertEqual((row["caught"], row["false_accept"]), (0, 1))
        self.assertEqual(report["false_accept"]["k"], 1)

    def test_finding_without_claim_id_or_line_is_not_credited(self):
        entry = self.entry()
        path = self.write(self.report(self.digest_of(entry), [finding()]))
        report, _ = score_review(path, self.truth_path)
        row = next(r for r in report["rows"] if r["error_type"] == entry["error_type"])
        self.assertEqual(row["caught"], 0)
        self.assertEqual(report["unmatched_findings"], 1)

    def test_finding_about_another_claim_is_not_credited(self):
        entry = self.entry()
        path = self.write(self.report(self.digest_of(entry), [finding(claim_id="C999")]))
        report, _ = score_review(path, self.truth_path)
        row = next(r for r in report["rows"] if r["error_type"] == entry["error_type"])
        self.assertEqual(row["caught"], 0)
        self.assertEqual(report["unmatched_findings"], 0)

    def test_report_for_an_unknown_pack_is_not_scored(self):
        path = self.write(self.report("0" * 64, [finding(claim_id="C001")]))
        report, errors = score_review(path, self.truth_path)
        self.assertEqual(errors, [])
        self.assertEqual(report["unmatched_reports"], 1)
        self.assertEqual(report["reviewed_cases"], 0)
        self.assertIsNone(report["false_accept"]["wilson_upper_95"])

    def test_duplicate_report_is_ignored(self):
        entry = self.entry()
        one = self.report(self.digest_of(entry), [finding(claim_id=entry["claim_id"])])
        report, _ = score_review(self.write([one, one]), self.truth_path)
        self.assertEqual(report["duplicate_reports"], 1)
        self.assertEqual(report["reviewed_cases"], 1)

    def test_unreviewed_cases_are_reported(self):
        report, _ = score_review(self.write([]), self.truth_path)
        self.assertEqual(report["reviewed_cases"], 0)
        self.assertEqual(report["unreviewed_cases"], 14)
        self.assertIn("injected case(s) without a report", format_table(report))

    def test_clean_pack_findings(self):
        digest = sorted(self.clean)[0]
        path = self.write(self.report(digest, [finding(claim_id="C001"),
                                               finding(claim_id="C002",
                                                       verdict="unverifiable"),
                                               finding(claim_id="C003",
                                                       verdict="supported")]))
        report, _ = score_review(path, self.truth_path)
        clean = report["clean"]
        self.assertEqual((clean["reviewed"], clean["findings"], clean["refuted"],
                          clean["unverifiable"], clean["supported"],
                          clean["false_positives"]), (1, 3, 1, 1, 1, 1))

    def test_single_report_object_is_accepted(self):
        entry = self.entry()
        path = self.write(self.report(self.digest_of(entry),
                                      [finding(claim_id=entry["claim_id"])]))
        report, errors = score_review(path, self.truth_path)
        self.assertEqual(errors, [])
        self.assertEqual(report["reports"], 1)


class TestInvalidInput(BenchCase):
    def test_report_that_breaks_the_schema_is_rejected(self):
        broken = self.report("0" * 64, [finding(claim_id="C001")])
        broken["findings"][0]["verdict"] = "maybe"
        report, errors = score_review(self.write(broken), self.truth_path)
        self.assertIsNone(report)
        self.assertTrue(any("is not one of" in e for e in errors), errors)

    def test_report_missing_a_required_field_is_rejected(self):
        broken = self.report("0" * 64, [finding(claim_id="C001")])
        del broken["pack_sha256"]
        report, errors = score_review(self.write(broken), self.truth_path)
        self.assertIsNone(report)
        self.assertTrue(any("pack_sha256" in e for e in errors), errors)

    def test_one_bad_report_in_an_array_rejects_the_whole_file(self):
        good = self.report("0" * 64, [])
        bad = self.report("1" * 64, [])
        bad["reviewer"] = {"id": "x"}
        report, errors = score_review(self.write([good, bad]), self.truth_path)
        self.assertIsNone(report)
        self.assertTrue(any(e.startswith("report[1]:") for e in errors), errors)

    def test_file_that_is_not_json_is_rejected(self):
        path = self.out / "broken.json"
        path.write_text("{not json", encoding="utf-8")
        report, errors = score_review(path, self.truth_path)
        self.assertIsNone(report)
        self.assertTrue(any("not valid JSON" in e for e in errors), errors)

    def test_missing_truth_file_raises(self):
        with self.assertRaises(ScoreError):
            score_review(self.write([]), self.out / "nope.json")

    def test_missing_injected_pack_raises(self):
        root = self.out / "no_injected"
        root.mkdir()
        shutil.copytree(self.out / "clean", root / "clean")
        path = root / "truth.json"
        path.write_text(json.dumps(self.truth, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ScoreError):
            index_cases(path)

    def test_missing_clean_directory_raises(self):
        root = self.out / "no_clean"
        root.mkdir()
        shutil.copytree(self.out / "injected", root / "injected")
        path = root / "truth.json"
        path.write_text(json.dumps(self.truth, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ScoreError):
            index_cases(path)


class TestCli(BenchCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "crosscheck", "score-review", *args],
                              cwd=ROOT, capture_output=True, text=True)

    def test_scores_a_fixture_and_exits_zero(self):
        reports = load_fixture_script().build_reports(self.truth_path)
        result = self.run_cli(str(self.write(reports)), "--truth", str(self.truth_path))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("false accept (reviewer accepted the injected claim): 7/14",
                      result.stdout)
        self.assertIn("no model was called", result.stdout)

    def test_out_writes_the_json_report(self):
        reports = load_fixture_script().build_reports(self.truth_path)
        out = self.out / "score.json"
        result = self.run_cli(str(self.write(reports)), "--truth", str(self.truth_path),
                              "--out", str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], "crosscheck.score_review/0.1")
        self.assertEqual(data["false_accept"]["k"], 7)

    def test_invalid_report_exits_one(self):
        broken = self.report("0" * 64, [])
        broken["schema"] = "crosscheck.review/9.9"
        result = self.run_cli(str(self.write(broken)), "--truth", str(self.truth_path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("nothing was scored", result.stderr)

    def test_missing_truth_exits_three(self):
        result = self.run_cli(str(self.write([])), "--truth", str(self.out / "nope.json"))
        self.assertEqual(result.returncode, 3)


if __name__ == "__main__":
    unittest.main()

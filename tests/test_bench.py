"""Tests for the implanted-error benchmark and the Wilson bound."""

import json
import tempfile
import unittest
from pathlib import Path

from crosscheck.bench import ERROR_TYPES, build_packs, format_table, run_bench
from crosscheck.stats import wilson_upper


class TestWilsonUpper(unittest.TestCase):
    def test_zero_of_one_hundred(self):
        self.assertAlmostEqual(wilson_upper(0, 100), 0.0370, places=4)

    def test_all_of_n_is_one(self):
        self.assertAlmostEqual(wilson_upper(100, 100), 1.0, places=9)

    def test_forty_of_one_hundred(self):
        self.assertAlmostEqual(wilson_upper(40, 100), 0.4980, places=4)

    def test_bound_shrinks_with_more_trials(self):
        self.assertLess(wilson_upper(0, 1000), wilson_upper(0, 100))

    def test_rejects_bad_arguments(self):
        for k, n in ((0, 0), (-1, 10), (11, 10), (1, 2.5)):
            with self.assertRaises(ValueError):
                wilson_upper(k, n)


class BenchTestCase(unittest.TestCase):
    def bench(self, seed, n):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name) / "bench_out"
        report = run_bench(seed, n, out)
        return out, report

    def row(self, report, error_type):
        return next(r for r in report["rows"] if r["error_type"] == error_type)


class TestInjection(BenchTestCase):
    def test_truth_has_one_hundred_entries(self):
        out, report = self.bench(7, 20)
        truth = json.loads((out / "truth.json").read_text(encoding="utf-8"))
        self.assertEqual(len(truth), 100)
        self.assertEqual(report["injected_packs"], 100)
        self.assertEqual(report["clean_packs"], 20)
        self.assertEqual({t["error_type"] for t in truth}, set(ERROR_TYPES))

    def test_every_injected_pack_differs_from_its_clean_source(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name) / "bench_out"
        clean, truth = build_packs(out, 7, 2)
        for entry in truth:
            index = int(entry["case"].rsplit("_", 1)[1])
            injected = out / "injected" / entry["case"]
            differs = any(
                (injected / name).read_bytes() != (clean[index] / name).read_bytes()
                for name in ("report.md", "claims.json")
            )
            self.assertTrue(differs, entry["case"])


class TestScoring(BenchTestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.out = Path(tmp.name) / "bench_out"
        cls.report = run_bench(7, 4, cls.out)

    def test_verify_catches_the_three_data_errors(self):
        for error_type in ("number_changed", "sample_n_wrong", "missing_reference"):
            self.assertEqual(self.row(self.report, error_type)["verify_detected"], 4, error_type)

    def test_heuristic_catches_the_two_wording_errors(self):
        for error_type in ("direction_flipped", "unsupported_causal"):
            self.assertEqual(self.row(self.report, error_type)["heuristic_detected"], 4, error_type)

    def test_tools_do_not_catch_each_others_errors(self):
        for error_type in ("number_changed", "sample_n_wrong", "missing_reference"):
            self.assertEqual(self.row(self.report, error_type)["heuristic_detected"], 0, error_type)
        for error_type in ("direction_flipped", "unsupported_causal"):
            self.assertEqual(self.row(self.report, error_type)["verify_detected"], 0, error_type)

    def test_clean_packs_have_no_false_positives(self):
        clean = self.report["clean"]
        self.assertEqual(clean["verify_non_verified"], 0)
        self.assertEqual(clean["heuristic_findings"], 0)

    def test_false_verified_is_reported_honestly(self):
        fv = self.report["false_verified"]
        self.assertEqual(fv["n"], 20)
        self.assertEqual(fv["k"], 8)  # direction_flipped + unsupported_causal
        self.assertAlmostEqual(fv["wilson_upper_95"], wilson_upper(8, 20), places=9)

    def test_ai_reviewer_column_is_not_a_number(self):
        self.assertIn("待 Claude Code 回填", self.report["ai_reviewer"])
        self.assertIn("TBD", format_table(self.report))


class TestReproducibility(BenchTestCase):
    def test_same_seed_gives_the_same_result(self):
        out_a, report_a = self.bench(11, 3)
        out_b, report_b = self.bench(11, 3)
        truth_a = json.loads((out_a / "truth.json").read_text(encoding="utf-8"))
        truth_b = json.loads((out_b / "truth.json").read_text(encoding="utf-8"))
        self.assertEqual(truth_a, truth_b)
        self.assertEqual(report_a["rows"], report_b["rows"])
        self.assertEqual(report_a["false_verified"], report_b["false_verified"])

    def test_different_seed_changes_the_packs(self):
        out_a, _ = self.bench(11, 1)
        out_b, _ = self.bench(12, 1)
        self.assertNotEqual(
            (out_a / "clean" / "seed_11" / "report.md").read_text(encoding="utf-8"),
            (out_b / "clean" / "seed_12" / "report.md").read_text(encoding="utf-8"),
        )


if __name__ == "__main__":
    unittest.main()

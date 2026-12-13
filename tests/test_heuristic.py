"""Tests for heuristic-baseline: H1 causal wording and H2 direction signs."""

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from crosscheck.heuristic import (
    ERROR,
    WARN,
    check_direction,
    exit_code,
    run_heuristics,
    scan_causal_wording,
)
from crosscheck.pack import Pack

ROOT = Path(__file__).resolve().parents[1]


def load_make_pack():
    """Import ``examples/synth_omics/make_pack.py`` by path."""
    spec = importlib.util.spec_from_file_location(
        "make_pack", ROOT / "examples" / "synth_omics" / "make_pack.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestH1CausalWording(unittest.TestCase):
    def rules(self, lines):
        return [item["rule"] for item in scan_causal_wording(lines)]

    def test_positive_chinese_causal_verb(self):
        findings = scan_causal_wording(["该处理导致丰度上升"])
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["rule"], "H1")
        self.assertEqual(findings[0]["severity"], WARN)
        self.assertEqual(findings[0]["line"], 1)

    def test_positive_english_causal_verb(self):
        findings = scan_causal_wording(["ok", "This proves the effect."])
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["line"], 2)

    def test_positive_results_in(self):
        self.assertEqual(self.rules(["The dose results in a higher value"]), ["H1"])

    def test_negative_when_hedged_as_correlation(self):
        self.assertEqual(self.rules(["该处理导致丰度上升，与剂量相关"]), [])

    def test_negative_when_only_correlation(self):
        self.assertEqual(self.rules(["该处理与剂量相关"]), [])

    def test_negative_when_english_correlation_present(self):
        self.assertEqual(self.rules(["The dose causes a shift, correlated with dose"]), [])

    def test_negative_for_unrelated_english_words(self):
        self.assertEqual(self.rules(["Samples are grouped by treatment group"]), [])


class TestH2Direction(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        (self.root / "data" / "de.csv").write_text(
            "feature,log2fc\nTaxon_01,1.5\nTaxon_02,-1.5\n", encoding="utf-8"
        )
        self.pack = Pack(self.root)

    def claim(self, feature, direction):
        item = {
            "id": "C001", "kind": "csv_cell", "locator": "report.md#L5",
            "params": {"file": "data/de.csv", "where": {"feature": feature},
                       "column": "log2fc", "expected": 0.0, "tol": 0.005},
        }
        if direction is not None:
            item["asserts_direction"] = direction
        return item

    def test_positive_asserts_direction_contradicts_data(self):
        findings = check_direction(self.pack, self.claim("Taxon_01", "down"), "与 B 组丰度上调相关")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["rule"], "H2")
        self.assertEqual(findings[0]["severity"], ERROR)
        self.assertEqual(findings[0]["claim_id"], "C001")
        self.assertEqual(findings[0]["line"], 5)

    def test_positive_line_says_opposite_direction(self):
        findings = check_direction(self.pack, self.claim("Taxon_01", "up"), "与 B 组丰度下调相关")
        self.assertEqual(len(findings), 1)
        self.assertIn("opposite direction", findings[0]["message"])

    def test_negative_when_consistent(self):
        findings = check_direction(self.pack, self.claim("Taxon_01", "up"), "与 B 组丰度上调相关")
        self.assertEqual(findings, [])

    def test_negative_when_line_has_both_directions(self):
        findings = check_direction(self.pack, self.claim("Taxon_01", "up"), "上调与下调并存")
        self.assertEqual(findings, [])

    def test_negative_without_asserts_direction(self):
        findings = check_direction(self.pack, self.claim("Taxon_01", None), "与 B 组丰度下调相关")
        self.assertEqual(findings, [])

    def test_negative_for_english_substring(self):
        findings = check_direction(self.pack, self.claim("Taxon_01", "up"), "group 的丰度上升")
        self.assertEqual(findings, [])

    def test_negative_when_cell_is_missing(self):
        findings = check_direction(self.pack, self.claim("Taxon_99", "up"), "与 B 组丰度上调相关")
        self.assertEqual(findings, [])


class TestExitCodes(unittest.TestCase):
    def test_no_finding_is_zero(self):
        self.assertEqual(exit_code([]), 0)

    def test_warning_only_is_two(self):
        self.assertEqual(exit_code([{"severity": WARN}]), 2)

    def test_error_is_one(self):
        self.assertEqual(exit_code([{"severity": WARN}, {"severity": ERROR}]), 1)


class TestPackIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.clean = Path(tmp.name) / "clean"
        load_make_pack().build_pack(7, cls.clean)

    def test_clean_pack_has_no_findings(self):
        report = run_heuristics(self.clean)
        self.assertEqual(report["tool"], "heuristic-baseline")
        self.assertIs(report["is_ai"], False)
        self.assertEqual(report["findings"], [])

    def mutated(self, edit):
        target = Path(tempfile.mkdtemp()) / "pack"
        self.addCleanup(shutil.rmtree, target.parent)
        shutil.copytree(self.clean, target)
        edit(target)
        return run_heuristics(target)

    def test_causal_rewrite_is_reported_with_claim_id(self):
        def edit(target):
            path = target / "report.md"
            lines = path.read_text(encoding="utf-8").splitlines()
            lines[4] = lines[4].replace("与 B 组丰度上调相关", "导致 B 组丰度上调")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        report = self.mutated(edit)
        self.assertEqual(len(report["findings"]), 1)
        self.assertEqual(report["findings"][0]["rule"], "H1")
        self.assertEqual(report["findings"][0]["line"], 5)
        self.assertEqual(report["findings"][0]["claim_id"], "C003")

    def test_direction_flip_is_reported(self):
        def edit(target):
            path = target / "claims.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            for claim in data["claims"]:
                if claim["id"] == "C003":
                    claim["asserts_direction"] = "down"
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

        report = self.mutated(edit)
        self.assertEqual([item["rule"] for item in report["findings"]], ["H2"])
        self.assertEqual(report["findings"][0]["severity"], ERROR)


if __name__ == "__main__":
    unittest.main()

"""Tests for heuristic-baseline: H1 causal wording, H2 direction, H3 groups, H4 units."""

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
    check_group_attribution,
    check_group_names,
    check_units,
    exit_code,
    extract_number_units,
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


class TestH3GroupNames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        (self.root / "data" / "samples.csv").write_text(
            "sample,group\nS01,A\nS02,B\n", encoding="utf-8"
        )
        self.pack = Pack(self.root)

    def test_positive_unknown_group_in_report(self):
        findings = check_group_names(self.pack, ["其中 A 组 10 例、B 组 10 例、C 组 10 例"], {})
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["rule"], "H3")
        self.assertEqual(findings[0]["severity"], WARN)
        self.assertEqual(findings[0]["line"], 1)
        self.assertIsNone(findings[0]["claim_id"])
        self.assertIn("'C'", findings[0]["message"])

    def test_positive_group_that_the_report_never_mentions(self):
        findings = check_group_names(self.pack, ["其中 A 组 10 例"], {})
        self.assertEqual(len(findings), 1)
        self.assertIsNone(findings[0]["line"])
        self.assertIn("B", findings[0]["message"])

    def test_negative_when_both_sets_match(self):
        self.assertEqual(check_group_names(self.pack, ["A 组 10 例", "B 组 10 例"], {}), [])

    def test_negative_when_the_report_names_no_group(self):
        self.assertEqual(check_group_names(self.pack, ["共 20 例样本"], {}), [])

    def test_negative_without_a_group_column(self):
        (self.root / "data" / "samples.csv").write_text("sample\nS01\n", encoding="utf-8")
        self.assertEqual(check_group_names(self.pack, ["C 组 10 例"], {}), [])

    def test_negative_without_the_samples_file(self):
        (self.root / "data" / "samples.csv").unlink()
        self.assertEqual(check_group_names(self.pack, ["C 组 10 例"], {}), [])

    def test_claim_id_is_attached(self):
        findings = check_group_names(self.pack, ["C 组 10 例"], {1: "C001"})
        self.assertEqual(findings[0]["claim_id"], "C001")


class TestH3Attribution(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "report.md").write_text("与 B 组丰度上调相关。\n与 B 组丰度下调相关。\n",
                                            encoding="utf-8")
        self.pack = Pack(self.root)
        self.claims = [
            {"id": "C003", "kind": "csv_cell", "locator": "report.md#L1",
             "asserts_direction": "up", "params": {}},
            {"id": "C005", "kind": "csv_cell", "locator": "report.md#L2",
             "asserts_direction": "down", "params": {}},
        ]

    def check(self, claims=None):
        return check_group_attribution(self.pack, claims or self.claims, {})

    def test_negative_when_every_sentence_uses_the_same_group(self):
        self.assertEqual(self.check(), [])

    def test_positive_when_sentences_use_different_groups(self):
        (self.root / "report.md").write_text("与 B 组丰度上调相关。\n与 A 组丰度下调相关。\n",
                                            encoding="utf-8")
        findings = self.check()
        self.assertEqual([item["rule"] for item in findings], ["H3", "H3"])
        self.assertEqual({item["line"] for item in findings}, {1, 2})
        self.assertEqual({item["claim_id"] for item in findings}, {"C003", "C005"})
        self.assertTrue(all(item["severity"] == WARN for item in findings))

    def test_negative_when_a_line_names_two_groups(self):
        (self.root / "report.md").write_text("与 B 组丰度上调相关。\n与 A 组、B 组丰度下调相关。\n",
                                            encoding="utf-8")
        self.assertEqual(self.check(), [])

    def test_negative_without_directional_claims(self):
        for claim in self.claims:
            claim.pop("asserts_direction")
        (self.root / "report.md").write_text("与 B 组丰度上调相关。\n与 A 组丰度下调相关。\n",
                                            encoding="utf-8")
        self.assertEqual(self.check(), [])

    def test_negative_when_the_locator_points_nowhere(self):
        self.claims[1]["locator"] = "report.md#L99"
        (self.root / "report.md").write_text("与 B 组丰度上调相关。\n与 A 组丰度下调相关。\n",
                                            encoding="utf-8")
        self.assertEqual(self.check(), [])


class TestH4Units(unittest.TestCase):
    def rules(self, lines, claim_at_line=None):
        return check_units(lines, claim_at_line or {})

    def test_positive_two_units_for_one_metric(self):
        findings = self.rules(["平均丰度为 11.815 mg。", "平均丰度为 10.346 g。"])
        self.assertEqual([item["rule"] for item in findings], ["H4", "H4"])
        self.assertEqual([item["line"] for item in findings], [1, 2])
        self.assertTrue(all(item["severity"] == WARN for item in findings))
        self.assertIn("g, mg", findings[0]["message"])

    def test_positive_across_three_lines(self):
        findings = self.rules(["平均丰度为 1 mg。", "平均丰度为 2 mg。", "平均丰度为 3 g。"])
        self.assertEqual([item["line"] for item in findings], [1, 2, 3])

    def test_negative_when_the_unit_is_the_same(self):
        self.assertEqual(self.rules(["平均丰度为 11.815 mg。", "平均丰度为 10.346 mg。"]), [])

    def test_negative_when_only_one_line_has_a_unit(self):
        self.assertEqual(self.rules(["平均丰度为 11.815 mg。", "平均丰度为 10.346。"]), [])

    def test_negative_for_different_metrics(self):
        self.assertEqual(self.rules(["平均丰度为 11.815 mg。", "样本数为 10.346 g。"]), [])

    def test_negative_for_a_number_inside_an_identifier(self):
        self.assertEqual(self.rules(["log2FC 为 1.315。", "log2FC 为 -1.434。"]), [])

    def test_claim_id_is_attached(self):
        findings = self.rules(["平均丰度为 1 mg。", "平均丰度为 2 g。"], {2: "C011"})
        self.assertEqual([item["claim_id"] for item in findings], [None, "C011"])

    def test_extract_number_units(self):
        found = extract_number_units("Taxon_01 在全部样本中的平均丰度为 11.815 mg。")
        self.assertEqual(len(found), 2)
        metric, number, unit, start, end = found[1]
        self.assertEqual(metric, "在全部样本中的平均丰度")
        self.assertEqual(number, "11.815")
        self.assertEqual(unit, "mg")
        self.assertEqual("Taxon_01 在全部样本中的平均丰度为 11.815 mg。"[start:end], "11.815")
        self.assertEqual(found[0][0], "")  # the "01" of Taxon_01 has no metric name

    def test_extract_number_units_with_a_count_unit(self):
        found = extract_number_units("共 20 例样本")
        self.assertEqual((found[0][1], found[0][2]), ("20", "例"))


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

    def test_group_swap_is_reported_by_h3(self):
        def edit(target):
            path = target / "report.md"
            lines = path.read_text(encoding="utf-8").splitlines()
            lines[5] = lines[5].replace("与 B 组丰度下调相关", "与 A 组丰度下调相关")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        report = self.mutated(edit)
        self.assertEqual({item["rule"] for item in report["findings"]}, {"H3"})
        self.assertEqual({item["line"] for item in report["findings"]}, {5, 6})
        self.assertTrue(all(item["severity"] == WARN for item in report["findings"]))

    def test_unit_mismatch_is_reported_by_h4(self):
        def edit(target):
            path = target / "report.md"
            lines = path.read_text(encoding="utf-8").splitlines()
            lines[7] = lines[7].replace("。", " mg。")
            lines[8] = lines[8].replace("。", " g。")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        report = self.mutated(edit)
        self.assertEqual({item["rule"] for item in report["findings"]}, {"H4"})
        self.assertEqual({item["line"] for item in report["findings"]}, {8, 9})
        self.assertEqual({item["claim_id"] for item in report["findings"]}, {"C009", "C011"})


if __name__ == "__main__":
    unittest.main()

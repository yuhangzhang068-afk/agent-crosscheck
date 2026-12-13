"""Tests for depends_on / INVALIDATED and observe / OBSERVED (v0.2)."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from crosscheck.pack import Pack
from crosscheck.verify import (
    INVALID,
    INVALIDATED,
    OBSERVED,
    REFUTED,
    UNVERIFIABLE,
    VERIFIED,
    apply_dependencies,
    check_claim,
    exit_code,
    format_line,
    format_summary,
    summarize,
    verify_pack,
)

ROOT = Path(__file__).resolve().parents[1]


def load_make_pack():
    spec = importlib.util.spec_from_file_location(
        "make_pack", ROOT / "examples" / "synth_omics" / "make_pack.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TinyPack(unittest.TestCase):
    """One CSV table and one text file, enough for every primitive."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pack = Pack(self.root)
        self.write_text("data/table.csv",
                        "feature,value,group\nTaxon_01,1.5,A\nTaxon_02,2.5,A\n"
                        "Taxon_03,3.5,B\nTaxon_04,4.5,B\n")
        self.write_text("report.md", "共 20 例样本\nTaxon_02 的 log2FC 为 1,234.5\n")

    def write_text(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def claim(self, cid, kind, params, **extra):
        item = {"id": cid, "kind": kind, "params": params}
        item.update(extra)
        return item

    def verify(self, claims):
        return apply_dependencies(claims, [check_claim(self.pack, c) for c in claims])

    def by_id(self, results):
        return {item["id"]: item for item in results}


class TestDependsOn(TinyPack):
    def good_n(self, cid="C001", expected=2):
        return self.claim(cid, "sample_n", {"file": "data/table.csv",
                                            "where": {"group": "A"}, "expected": expected})

    def good_mean(self, cid="C002", expected=3.0, depends_on=("C001",)):
        return self.claim(cid, "csv_column_mean",
                          {"file": "data/table.csv", "column": "value", "expected": expected},
                          depends_on=list(depends_on))

    def test_dependency_verified_keeps_the_claim(self):
        results = self.by_id(self.verify([self.good_n(), self.good_mean()]))
        self.assertEqual(results["C002"]["verdict"], VERIFIED)
        self.assertNotIn("verdict_before_invalidation", results["C002"])

    def test_refuted_dependency_invalidates(self):
        results = self.by_id(self.verify([self.good_n(expected=99), self.good_mean()]))
        self.assertEqual(results["C001"]["verdict"], REFUTED)
        self.assertEqual(results["C002"]["verdict"], INVALIDATED)
        self.assertEqual(results["C002"]["verdict_before_invalidation"], VERIFIED)
        self.assertIn("C001", results["C002"]["detail"])

    def test_invalid_dependency_invalidates(self):
        broken = self.claim("C001", "sql_query", {"file": "data/table.csv"})
        results = self.by_id(self.verify([broken, self.good_mean()]))
        self.assertEqual(results["C001"]["verdict"], INVALID)
        self.assertEqual(results["C002"]["verdict"], INVALIDATED)

    def test_unverifiable_dependency_does_not_invalidate(self):
        unverifiable = self.claim("C001", "text_number",
                                  {"file": "report.md", "quote": "不存在的句子", "value": 1})
        results = self.by_id(self.verify([unverifiable, self.good_mean()]))
        self.assertEqual(results["C001"]["verdict"], UNVERIFIABLE)
        self.assertEqual(results["C002"]["verdict"], VERIFIED)

    def test_invalidation_is_transitive(self):
        third = self.good_mean("C003", depends_on=("C002",))
        results = self.by_id(self.verify([self.good_n(expected=99), self.good_mean(), third]))
        self.assertEqual(results["C002"]["verdict"], INVALIDATED)
        self.assertEqual(results["C003"]["verdict"], INVALIDATED)
        self.assertEqual(results["C003"]["verdict_before_invalidation"], VERIFIED)

    def test_unknown_dependency_is_invalid(self):
        results = self.by_id(self.verify([self.good_mean(depends_on=("C999",))]))
        self.assertEqual(results["C002"]["verdict"], INVALID)
        self.assertIn("unknown claim C999", results["C002"]["detail"])

    def test_malformed_depends_on_is_invalid(self):
        for bad in ("C001", ["C001", 7], [""], {}):
            with self.subTest(bad=bad):
                claim = self.good_mean()
                claim["depends_on"] = bad
                results = self.by_id(self.verify([self.good_n(), claim]))
                self.assertEqual(results["C002"]["verdict"], INVALID)

    def test_ambiguous_dependency_id_is_invalid(self):
        first = self.good_n("C001")
        second = self.good_n("C001")
        results = self.by_id(self.verify([first, second, self.good_mean()]))
        self.assertEqual(results["C002"]["verdict"], INVALID)
        self.assertIn("ambiguous", results["C002"]["detail"])

    def test_self_dependency_is_a_cycle(self):
        claim = self.good_mean(depends_on=("C002",))
        results = self.by_id(self.verify([claim]))
        self.assertEqual(results["C002"]["verdict"], INVALID)
        self.assertIn("circular depends_on", results["C002"]["detail"])

    def test_two_node_cycle_marks_both(self):
        first = self.good_mean("C001", depends_on=("C002",))
        second = self.good_mean("C002", depends_on=("C001",))
        results = self.by_id(self.verify([first, second]))
        self.assertEqual(results["C001"]["verdict"], INVALID)
        self.assertEqual(results["C002"]["verdict"], INVALID)
        self.assertIn("C001 -> C002 -> C001", results["C001"]["detail"])

    def test_claim_that_depends_on_a_cycle_is_invalidated(self):
        first = self.good_mean("C001", depends_on=("C002",))
        second = self.good_mean("C002", depends_on=("C001",))
        third = self.good_mean("C003", depends_on=("C001",))
        results = self.by_id(self.verify([first, second, third]))
        self.assertEqual(results["C003"]["verdict"], INVALIDATED)

    def test_depends_on_is_kept_in_the_result(self):
        results = self.by_id(self.verify([self.good_n(), self.good_mean()]))
        self.assertEqual(results["C002"]["depends_on"], ["C001"])
        self.assertNotIn("depends_on", results["C001"])

    def test_invalidated_changes_the_exit_code(self):
        results = self.verify([self.good_n(expected=99), self.good_mean()])
        self.assertEqual(exit_code(results), 1)

    def test_terminal_line_of_an_invalidated_claim(self):
        results = self.by_id(self.verify([self.good_n(expected=99), self.good_mean()]))
        line = format_line(results["C002"])
        self.assertTrue(line.startswith("! C002 csv_column_mean INVALIDATED"))
        self.assertIn("was VERIFIED", line)


class TestObserve(TinyPack):
    def observe(self, kind, params):
        return check_claim(self.pack, self.claim("T001", kind, params, observe=True))

    def test_file_hash(self):
        result = self.observe("file_hash", {"file": "data/table.csv"})
        self.assertEqual(result["verdict"], OBSERVED)
        self.assertEqual(result["evidence"]["actual"], self.pack.sha256("data/table.csv"))
        self.assertIsNone(result["evidence"]["expected"])

    def test_csv_cell(self):
        result = self.observe("csv_cell", {"file": "data/table.csv",
                                           "where": {"feature": "Taxon_02"}, "column": "value"})
        self.assertEqual(result["verdict"], OBSERVED)
        self.assertEqual(result["evidence"]["actual"], 2.5)

    def test_csv_cell_keeps_text_when_not_numeric(self):
        result = self.observe("csv_cell", {"file": "data/table.csv",
                                           "where": {"feature": "Taxon_02"}, "column": "group"})
        self.assertEqual(result["evidence"]["actual"], "A")

    def test_csv_shape(self):
        result = self.observe("csv_shape", {"file": "data/table.csv"})
        self.assertEqual(result["verdict"], OBSERVED)
        self.assertEqual(result["evidence"]["actual"], {"rows": 4, "cols": 3})

    def test_csv_column_mean(self):
        result = self.observe("csv_column_mean", {"file": "data/table.csv", "column": "value"})
        self.assertEqual(result["verdict"], OBSERVED)
        self.assertAlmostEqual(result["evidence"]["actual"], 3.0)
        self.assertEqual(result["evidence"]["n"], 4)

    def test_sample_n(self):
        result = self.observe("sample_n", {"file": "data/table.csv", "where": {"group": "B"}})
        self.assertEqual(result["verdict"], OBSERVED)
        self.assertEqual(result["evidence"]["actual"], 2)

    def test_text_number(self):
        result = self.observe("text_number", {"file": "report.md", "quote": "共 20 例样本"})
        self.assertEqual(result["verdict"], OBSERVED)
        self.assertEqual(result["evidence"]["actual"], [20.0])

    def test_stating_an_expected_value_is_invalid(self):
        for kind, params in (
            ("sample_n", {"file": "data/table.csv", "expected": 2}),
            ("csv_shape", {"file": "data/table.csv", "rows": 4}),
            ("file_hash", {"file": "data/table.csv", "sha256": "0" * 64}),
            ("text_number", {"file": "report.md", "quote": "共 20 例样本", "value": 20}),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(self.observe(kind, params)["verdict"], INVALID)

    def test_missing_file_is_unverifiable(self):
        result = self.observe("csv_shape", {"file": "data/nope.csv"})
        self.assertEqual(result["verdict"], UNVERIFIABLE)

    def test_several_matching_rows_are_unverifiable(self):
        result = self.observe("csv_cell", {"file": "data/table.csv",
                                           "where": {"group": "A"}, "column": "value"})
        self.assertEqual(result["verdict"], UNVERIFIABLE)
        self.assertEqual(result["evidence"]["matched_rows"], 2)

    def test_quote_not_found_is_unverifiable(self):
        result = self.observe("text_number", {"file": "report.md", "quote": "没有这句话"})
        self.assertEqual(result["verdict"], UNVERIFIABLE)

    def test_observe_must_be_a_boolean(self):
        result = check_claim(self.pack, self.claim("T001", "csv_shape",
                                                   {"file": "data/table.csv"}, observe="yes"))
        self.assertEqual(result["verdict"], INVALID)

    def test_observed_does_not_change_the_exit_code(self):
        results = [self.observe("csv_shape", {"file": "data/table.csv"})]
        self.assertEqual(exit_code(results), 0)

    def test_terminal_line_of_an_observed_claim(self):
        line = format_line(self.observe("sample_n", {"file": "data/table.csv",
                                                     "where": {"group": "A"}}))
        self.assertTrue(line.startswith("· T001 sample_n OBSERVED"))
        self.assertIn("actual=2", line)


class TestSummary(unittest.TestCase):
    def test_new_counts_appear_only_when_non_zero(self):
        clean = summarize([{"verdict": VERIFIED}, {"verdict": VERIFIED}])
        self.assertEqual(format_summary(clean),
                         "2/2 VERIFIED, 0 REFUTED, 0 UNVERIFIABLE, 0 INVALID")
        mixed = summarize([{"verdict": VERIFIED}, {"verdict": INVALIDATED},
                           {"verdict": OBSERVED}])
        self.assertEqual(
            format_summary(mixed),
            "1/3 VERIFIED, 0 REFUTED, 0 UNVERIFIABLE, 0 INVALID, 1 INVALIDATED, 1 OBSERVED",
        )
        self.assertEqual(mixed["invalidated"], 1)
        self.assertEqual(mixed["observed"], 1)


class TestGeneratedPack(unittest.TestCase):
    """The synthetic pack: mean claims depend on the sample-size claim."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.pack_dir = Path(tmp.name) / "pack"
        load_make_pack().build_pack(7, cls.pack_dir)
        cls.report = verify_pack(cls.pack_dir)
        cls.by_id = {item["id"]: item for item in cls.report["results"]}

    def test_clean_pack_is_still_fully_verified(self):
        self.assertEqual(self.report["summary"]["verified"], 14)
        self.assertEqual(self.report["summary"]["invalidated"], 0)
        self.assertEqual(exit_code(self.report["results"]), 0)

    def test_mean_claims_declare_the_dependency(self):
        self.assertEqual(self.by_id["C009"]["depends_on"], ["C001"])
        self.assertEqual(self.by_id["C011"]["depends_on"], ["C001"])

    def test_wrong_sample_size_invalidates_the_means(self):
        path = self.pack_dir / "claims.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for claim in data["claims"]:
            if claim["id"] == "C001":
                claim["params"]["expected"] = 11
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        report = verify_pack(self.pack_dir)
        by_id = {item["id"]: item for item in report["results"]}
        self.assertEqual(by_id["C001"]["verdict"], REFUTED)
        self.assertEqual(by_id["C009"]["verdict"], INVALIDATED)
        self.assertEqual(by_id["C011"]["verdict"], INVALIDATED)
        self.assertEqual(by_id["C009"]["verdict_before_invalidation"], VERIFIED)
        self.assertEqual(exit_code(report["results"]), 1)
        self.assertIn("2 INVALIDATED", format_summary(report["summary"]))


if __name__ == "__main__":
    unittest.main()

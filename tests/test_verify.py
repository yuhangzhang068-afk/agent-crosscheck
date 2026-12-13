"""Tests for the six verification primitives (SPEC_V01 §4)."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from crosscheck.pack import Pack
from crosscheck.verify import (
    INVALID,
    REFUTED,
    UNVERIFIABLE,
    VERIFIED,
    check_claim,
    exit_code,
    format_line,
    verify_pack,
)

ROOT = Path(__file__).resolve().parents[1]


def load_make_pack():
    """Import ``examples/synth_omics/make_pack.py`` by path."""
    spec = importlib.util.spec_from_file_location(
        "make_pack", ROOT / "examples" / "synth_omics" / "make_pack.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PackTestCase(unittest.TestCase):
    """A tiny pack with one CSV table and one text file."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pack = Pack(self.root)
        self.write_csv(
            "data/table.csv",
            ["feature", "value", "group"],
            [["Taxon_01", "1.5", "A"], ["Taxon_02", "2.5", "A"],
             ["Taxon_03", "3.5", "B"], ["Taxon_04", "4.5", "B"]],
        )
        self.write_text("report.md", "共 20 例样本\nTaxon_02 的 log2FC 为 1,234.5\n")

    def write_text(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_bytes(self, rel, data):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def write_csv(self, rel, header, rows):
        lines = [",".join(header)] + [",".join(str(cell) for cell in row) for row in rows]
        return self.write_text(rel, "\n".join(lines) + "\n")

    def check(self, kind, params):
        return check_claim(self.pack, {"id": "T001", "kind": kind, "params": params})


class TestFileHash(PackTestCase):
    def test_verified(self):
        digest = self.pack.sha256("data/table.csv")
        result = self.check("file_hash", {"file": "data/table.csv", "sha256": digest})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_refuted_when_hash_differs(self):
        result = self.check("file_hash", {"file": "data/table.csv", "sha256": "0" * 64})
        self.assertEqual(result["verdict"], REFUTED)
        self.assertEqual(result["evidence"]["expected"], "0" * 64)
        self.assertIsNotNone(result["evidence"]["actual"])

    def test_refuted_when_file_missing(self):
        result = self.check("file_hash", {"file": "data/nope.csv", "sha256": "0" * 64})
        self.assertEqual(result["verdict"], REFUTED)
        self.assertIsNone(result["evidence"]["actual"])

    def test_unverifiable_when_not_a_regular_file(self):
        result = self.check("file_hash", {"file": "data", "sha256": "0" * 64})
        self.assertEqual(result["verdict"], UNVERIFIABLE)

    def test_invalid_without_sha256(self):
        result = self.check("file_hash", {"file": "data/table.csv"})
        self.assertEqual(result["verdict"], INVALID)


class TestCsvCell(PackTestCase):
    def test_verified_numeric(self):
        result = self.check("csv_cell", {
            "file": "data/table.csv", "where": {"feature": "Taxon_02"},
            "column": "value", "expected": 2.5})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_verified_within_tolerance(self):
        result = self.check("csv_cell", {
            "file": "data/table.csv", "where": {"feature": "Taxon_02"},
            "column": "value", "expected": 2.51, "tol": 0.02})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_verified_text_equality(self):
        result = self.check("csv_cell", {
            "file": "data/table.csv", "where": {"feature": "Taxon_02"},
            "column": "group", "expected": "A"})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_refuted_when_value_differs(self):
        result = self.check("csv_cell", {
            "file": "data/table.csv", "where": {"feature": "Taxon_02"},
            "column": "value", "expected": 2.6})
        self.assertEqual(result["verdict"], REFUTED)
        self.assertEqual(result["evidence"]["actual"], 2.5)

    def test_refuted_when_no_row_matches(self):
        result = self.check("csv_cell", {
            "file": "data/table.csv", "where": {"feature": "Taxon_99"},
            "column": "value", "expected": 1.0})
        self.assertEqual(result["verdict"], REFUTED)
        self.assertEqual(result["evidence"]["actual"], "no matching row")

    def test_refuted_when_column_missing(self):
        result = self.check("csv_cell", {
            "file": "data/table.csv", "where": {"feature": "Taxon_02"},
            "column": "nope", "expected": 1.0})
        self.assertEqual(result["verdict"], REFUTED)

    def test_refuted_when_file_missing(self):
        result = self.check("csv_cell", {
            "file": "data/nope.csv", "where": {"feature": "Taxon_02"},
            "column": "value", "expected": 1.0})
        self.assertEqual(result["verdict"], REFUTED)

    def test_unverifiable_when_several_rows_match(self):
        result = self.check("csv_cell", {
            "file": "data/table.csv", "where": {"group": "A"},
            "column": "value", "expected": 1.5})
        self.assertEqual(result["verdict"], UNVERIFIABLE)
        self.assertEqual(result["evidence"]["matched_rows"], 2)

    def test_invalid_when_expected_is_a_list(self):
        result = self.check("csv_cell", {
            "file": "data/table.csv", "where": {"feature": "Taxon_02"},
            "column": "value", "expected": [2.5]})
        self.assertEqual(result["verdict"], INVALID)


class TestCsvShape(PackTestCase):
    def test_verified(self):
        result = self.check("csv_shape", {"file": "data/table.csv", "rows": 4, "cols": 3})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_verified_rows_only(self):
        result = self.check("csv_shape", {"file": "data/table.csv", "rows": 4})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_refuted_when_rows_differ(self):
        result = self.check("csv_shape", {"file": "data/table.csv", "rows": 5, "cols": 3})
        self.assertEqual(result["verdict"], REFUTED)
        self.assertEqual(result["evidence"]["expected"], {"rows": 5, "cols": 3})
        self.assertEqual(result["evidence"]["actual"], {"rows": 4, "cols": 3})

    def test_unverifiable_when_file_is_not_utf8(self):
        self.write_bytes("data/binary.csv", b"\xff\xfe\x00bad")
        result = self.check("csv_shape", {"file": "data/binary.csv", "rows": 1})
        self.assertEqual(result["verdict"], UNVERIFIABLE)

    def test_invalid_without_rows_or_cols(self):
        result = self.check("csv_shape", {"file": "data/table.csv"})
        self.assertEqual(result["verdict"], INVALID)


class TestCsvColumnMean(PackTestCase):
    def test_verified(self):
        result = self.check("csv_column_mean", {
            "file": "data/table.csv", "column": "value",
            "where": {"group": "A"}, "expected": 2.0})
        self.assertEqual(result["verdict"], VERIFIED)
        self.assertEqual(result["evidence"]["n"], 2)

    def test_refuted_when_mean_differs(self):
        result = self.check("csv_column_mean", {
            "file": "data/table.csv", "column": "value",
            "where": {"group": "A"}, "expected": 2.1, "tol": 0.001})
        self.assertEqual(result["verdict"], REFUTED)

    def test_unverifiable_when_no_rows_match(self):
        result = self.check("csv_column_mean", {
            "file": "data/table.csv", "column": "value",
            "where": {"feature": "Taxon_99"}, "expected": 2.0})
        self.assertEqual(result["verdict"], UNVERIFIABLE)

    def test_unverifiable_when_cell_is_not_numeric(self):
        result = self.check("csv_column_mean", {
            "file": "data/table.csv", "column": "feature", "expected": 2.0})
        self.assertEqual(result["verdict"], UNVERIFIABLE)

    def test_refuted_when_column_missing(self):
        result = self.check("csv_column_mean", {
            "file": "data/table.csv", "column": "nope", "expected": 2.0})
        self.assertEqual(result["verdict"], REFUTED)


class TestSampleN(PackTestCase):
    def test_verified(self):
        result = self.check("sample_n", {
            "file": "data/table.csv", "where": {"group": "A"}, "expected": 2})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_verified_without_where(self):
        result = self.check("sample_n", {"file": "data/table.csv", "expected": 4})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_refuted_when_count_differs(self):
        result = self.check("sample_n", {
            "file": "data/table.csv", "where": {"group": "A"}, "expected": 3})
        self.assertEqual(result["verdict"], REFUTED)
        self.assertEqual(result["evidence"]["actual"], 2)

    def test_unverifiable_when_file_is_not_utf8(self):
        self.write_bytes("data/binary.csv", b"\xff\xfe\x00bad")
        result = self.check("sample_n", {"file": "data/binary.csv", "expected": 1})
        self.assertEqual(result["verdict"], UNVERIFIABLE)

    def test_invalid_when_expected_is_not_an_integer(self):
        result = self.check("sample_n", {"file": "data/table.csv", "expected": 2.5})
        self.assertEqual(result["verdict"], INVALID)


class TestTextNumber(PackTestCase):
    def test_verified(self):
        result = self.check("text_number", {
            "file": "report.md", "quote": "共 20 例样本", "value": 20})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_verified_with_thousands_separator(self):
        result = self.check("text_number", {
            "file": "report.md", "quote": "log2FC 为 1,234.5", "value": 1234.5})
        self.assertEqual(result["verdict"], VERIFIED)

    def test_refuted_when_number_differs(self):
        result = self.check("text_number", {
            "file": "report.md", "quote": "共 20 例样本", "value": 21})
        self.assertEqual(result["verdict"], REFUTED)
        self.assertEqual(result["evidence"]["actual"], [20])

    def test_unverifiable_when_quote_not_found(self):
        result = self.check("text_number", {
            "file": "report.md", "quote": "共 99 例样本", "value": 99})
        self.assertEqual(result["verdict"], UNVERIFIABLE)

    def test_refuted_when_file_missing(self):
        result = self.check("text_number", {
            "file": "nope.md", "quote": "共 20 例样本", "value": 20})
        self.assertEqual(result["verdict"], REFUTED)


class TestInvalidClaims(PackTestCase):
    def test_parent_traversal_is_invalid(self):
        result = self.check("csv_shape", {"file": "../outside.csv", "rows": 1})
        self.assertEqual(result["verdict"], INVALID)

    def test_absolute_path_is_invalid(self):
        result = self.check("csv_shape", {"file": "/etc/passwd", "rows": 1})
        self.assertEqual(result["verdict"], INVALID)

    def test_unknown_kind_is_invalid(self):
        result = self.check("sql_query", {"file": "data/table.csv"})
        self.assertEqual(result["verdict"], INVALID)

    def test_missing_params_is_invalid(self):
        result = check_claim(self.pack, {"id": "T001", "kind": "csv_shape"})
        self.assertEqual(result["verdict"], INVALID)

    def test_missing_id_is_invalid(self):
        result = check_claim(self.pack, {"kind": "csv_shape", "params": {"file": "x"}})
        self.assertEqual(result["verdict"], INVALID)

    def test_evidence_always_has_expected_and_actual(self):
        result = self.check("csv_shape", {"file": "../outside.csv", "rows": 1})
        self.assertIn("expected", result["evidence"])
        self.assertIn("actual", result["evidence"])


class TestExitCodes(PackTestCase):
    def results(self, *verdicts):
        return [{"verdict": verdict} for verdict in verdicts]

    def test_all_verified_is_zero(self):
        self.assertEqual(exit_code(self.results(VERIFIED, VERIFIED)), 0)

    def test_refuted_is_one(self):
        self.assertEqual(exit_code(self.results(VERIFIED, REFUTED)), 1)

    def test_invalid_is_one(self):
        self.assertEqual(exit_code(self.results(INVALID)), 1)

    def test_only_unverifiable_is_two(self):
        self.assertEqual(exit_code(self.results(VERIFIED, UNVERIFIABLE)), 2)


class TestCleanPack(unittest.TestCase):
    """The synthetic pack from C2 must verify cleanly."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.pack_dir = Path(cls._tmp.name) / "pack"
        load_make_pack().build_pack(7, cls.pack_dir)

    def test_all_claims_verified(self):
        report = verify_pack(self.pack_dir)
        self.assertEqual(report["summary"]["total"], 14)
        self.assertEqual(report["summary"]["verified"], 14)
        self.assertEqual(exit_code(report["results"]), 0)

    def test_report_has_receipt_and_pack_hash(self):
        report = verify_pack(self.pack_dir)
        self.assertEqual(len(report["pack_sha256"]), 64)
        self.assertIn("replay", report["receipt"])
        self.assertIn("generated", report["receipt"])

    def test_terminal_line_format(self):
        report = verify_pack(self.pack_dir)
        self.assertEqual(format_line(report["results"][0]), "✓ C001 sample_n VERIFIED")


if __name__ == "__main__":
    unittest.main()

"""Tests for the append-only ledger (SPEC_V01 §8, v0.2)."""

import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

from crosscheck import cli
from crosscheck.ledger import (
    LEDGER_FIELDS,
    LedgerError,
    TS_RE,
    append,
    ledger_entry_schema,
    manifest_pack_sha256,
    report_sha256,
    summarize,
    validate_report,
    verify_ledger,
)
from crosscheck.minischema import validate

ROOT = Path(__file__).resolve().parents[1]


def load_make_pack():
    spec = importlib.util.spec_from_file_location(
        "make_pack", ROOT / "examples" / "synth_omics" / "make_pack.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def valid_report(pack_sha256="0" * 64):
    return {
        "schema": "crosscheck.review/0.1",
        "reviewer": {"id": "codex", "model": "example-model"},
        "pack_sha256": pack_sha256,
        "findings": [
            {
                "claim_id": "C003",
                "severity": "major",
                "category": "wrong-direction",
                "verdict": "refuted",
                "rationale": "The sentence says 下调 but log2fc is positive.",
                "suggested_fix": "Change 下调 to 上调 in report.md#L5.",
                "confidence": 0.9,
            },
            {
                "claim_id": None,
                "severity": "info",
                "category": "missing-caveat",
                "verdict": "unverifiable",
                "rationale": "No claim covers the limitation paragraph.",
                "suggested_fix": "",
                "confidence": 0.3,
            },
        ],
    }


class LedgerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        cls.pack = cls.tmp / "pack"
        load_make_pack().build_pack(7, cls.pack)

    def setUp(self):
        self.ledger = self.tmp / "ledger.jsonl"
        if self.ledger.exists():
            self.ledger.unlink()
        self.report_path = self.tmp / "review_report.json"
        self.report_path.write_text(json.dumps(valid_report(), ensure_ascii=False),
                                    encoding="utf-8")

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(argv)
            except SystemExit as exc:  # argparse's --help and usage errors
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def write_report(self, report):
        self.report_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")


class TestAppend(LedgerTestCase):
    def test_valid_report_is_appended_with_all_fields(self):
        entry, errors = append(self.report_path, self.pack, self.ledger)
        self.assertEqual(errors, [])
        self.assertEqual(tuple(entry), LEDGER_FIELDS)
        self.assertTrue(TS_RE.match(entry["ts"]), entry["ts"])
        self.assertEqual(entry["reviewer_id"], "codex")
        self.assertEqual(entry["pack_sha256"], manifest_pack_sha256(self.pack))
        self.assertEqual(entry["report_sha256"], report_sha256(self.report_path))
        lines = self.ledger.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0]), entry)

    def test_written_line_matches_the_declared_entry_schema(self):
        append(self.report_path, self.pack, self.ledger)
        entry = json.loads(self.ledger.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(validate(entry, ledger_entry_schema()), [])

    def test_line_contains_no_path(self):
        append(self.report_path, self.pack, self.ledger)
        line = self.ledger.read_text(encoding="utf-8")
        self.assertNotIn("/", line)
        self.assertNotIn("\\", line)

    def test_summary_counts_the_verdicts(self):
        self.assertEqual(summarize(valid_report()),
                         "findings=2 refuted=1 unverifiable=1 supported=0")
        self.assertEqual(summarize({"findings": []}),
                         "findings=0 refuted=0 unverifiable=0 supported=0")

    def test_invalid_report_is_rejected_and_nothing_is_written(self):
        cases = {
            "missing reviewer.model": lambda r: r["reviewer"].pop("model"),
            "unknown severity": lambda r: r["findings"][0].update(severity="high"),
            "unknown verdict": lambda r: r["findings"][0].update(verdict="maybe"),
            "extra property": lambda r: r.update(next_steps=[]),
            "confidence out of range": lambda r: r["findings"][0].update(confidence=1.5),
            "bad pack hash": lambda r: r.update(pack_sha256="abc"),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                report = copy.deepcopy(valid_report())
                mutate(report)
                self.write_report(report)
                entry, errors = append(self.report_path, self.pack, self.ledger)
                self.assertIsNone(entry)
                self.assertTrue(errors)
                self.assertFalse(self.ledger.exists())

    def test_report_that_is_not_json_is_rejected(self):
        self.report_path.write_text("{not json", encoding="utf-8")
        entry, errors = append(self.report_path, self.pack, self.ledger)
        self.assertIsNone(entry)
        self.assertTrue(any("not valid JSON" in error for error in errors))
        self.assertFalse(self.ledger.exists())

    def test_schema_errors_are_reported_by_validate_report(self):
        report = valid_report()
        del report["findings"][0]["rationale"]
        errors = validate_report(report)
        self.assertTrue(any("missing required property 'rationale'" in e for e in errors))

    def test_duplicate_append_is_allowed_and_timestamps_differ(self):
        first, _ = append(self.report_path, self.pack, self.ledger)
        second, _ = append(self.report_path, self.pack, self.ledger)
        self.assertNotEqual(first["ts"], second["ts"])
        self.assertLess(first["ts"], second["ts"])
        lines = self.ledger.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["report_sha256"],
                         json.loads(lines[1])["report_sha256"])
        self.assertEqual(verify_ledger(self.ledger), (2, []))

    def test_explicit_timestamp_is_used_verbatim(self):
        entry, errors = append(self.report_path, self.pack, self.ledger,
                               ts="2026-12-13T08:00:00.000000Z")
        self.assertEqual(errors, [])
        self.assertEqual(entry["ts"], "2026-12-13T08:00:00.000000Z")

    def test_missing_pack_is_a_ledger_error(self):
        with self.assertRaises(LedgerError):
            append(self.report_path, self.tmp / "no_such_pack", self.ledger)

    def test_missing_report_is_a_ledger_error(self):
        with self.assertRaises(LedgerError):
            append(self.tmp / "no_such_report.json", self.pack, self.ledger)


class TestManifestPackHash(LedgerTestCase):
    def test_hash_covers_only_the_files_the_manifest_names(self):
        before = manifest_pack_sha256(self.pack)
        (self.pack / "extra.txt").write_text("not in the manifest\n", encoding="utf-8")
        self.assertEqual(manifest_pack_sha256(self.pack), before)

    def test_hash_changes_when_the_manifest_changes(self):
        before = manifest_pack_sha256(self.pack)
        manifest_path = self.pack / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"]["report.md"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assertNotEqual(manifest_pack_sha256(self.pack), before)

    def test_hash_is_the_sha256_of_the_sorted_listing(self):
        manifest = json.loads((self.pack / "manifest.json").read_text(encoding="utf-8"))
        listing = "".join(f"{rel} {manifest['files'][rel]}\n" for rel in sorted(manifest["files"]))
        self.assertEqual(manifest_pack_sha256(self.pack),
                         hashlib.sha256(listing.encode("utf-8")).hexdigest())

    def test_pack_without_manifest_is_an_error(self):
        empty = self.tmp / "empty_pack"
        empty.mkdir(exist_ok=True)
        with self.assertRaises(LedgerError):
            manifest_pack_sha256(empty)


class TestVerify(LedgerTestCase):
    def two_lines(self):
        append(self.report_path, self.pack, self.ledger)
        append(self.report_path, self.pack, self.ledger)
        return self.ledger.read_text(encoding="utf-8").splitlines()

    def test_sound_ledger_has_no_problems(self):
        self.two_lines()
        self.assertEqual(verify_ledger(self.ledger), (2, []))

    def test_tampered_hash_is_reported(self):
        lines = self.two_lines()
        entry = json.loads(lines[1])
        entry["report_sha256"] = "z" * 64
        lines[1] = json.dumps(entry, ensure_ascii=False)
        self.ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")
        count, problems = verify_ledger(self.ledger)
        self.assertEqual(count, 2)
        self.assertTrue(any("line 2" in problem for problem in problems), problems)
        self.assertTrue(any("report_sha256" in problem for problem in problems), problems)

    def test_missing_field_is_reported(self):
        lines = self.two_lines()
        entry = json.loads(lines[0])
        del entry["summary"]
        lines[0] = json.dumps(entry, ensure_ascii=False)
        self.ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")
        _, problems = verify_ledger(self.ledger)
        self.assertTrue(any("line 1" in p and "summary" in p for p in problems), problems)

    def test_broken_json_line_is_reported(self):
        lines = self.two_lines()
        lines[1] = lines[1][:20]
        self.ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")
        _, problems = verify_ledger(self.ledger)
        self.assertTrue(any("line 2" in p and "not valid JSON" in p for p in problems), problems)

    def test_bad_timestamp_is_reported(self):
        lines = self.two_lines()
        entry = json.loads(lines[0])
        entry["ts"] = "13/12/2026 08:00"
        lines[0] = json.dumps(entry, ensure_ascii=False)
        self.ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")
        _, problems = verify_ledger(self.ledger)
        self.assertTrue(any("UTC ISO-8601" in p for p in problems), problems)

    def test_empty_line_is_reported(self):
        lines = self.two_lines()
        self.ledger.write_text("\n".join(lines) + "\n\n", encoding="utf-8")
        _, problems = verify_ledger(self.ledger)
        self.assertTrue(any("empty line" in p for p in problems), problems)

    def test_missing_ledger_file_is_a_ledger_error(self):
        with self.assertRaises(LedgerError):
            verify_ledger(self.tmp / "no_such_ledger.jsonl")


class TestLedgerCli(LedgerTestCase):
    def test_append_then_verify(self):
        code, out, _ = self.run_cli(["ledger", "append", str(self.report_path),
                                     "--pack", str(self.pack), "--ledger", str(self.ledger)])
        self.assertEqual(code, 0, out)
        self.assertIn("pack_sha256", out)
        code, out, _ = self.run_cli(["ledger", "verify", str(self.ledger)])
        self.assertEqual(code, 0, out)
        self.assertIn("OK: 1 line(s)", out)

    def test_invalid_report_exits_1_and_writes_nothing(self):
        report = valid_report()
        report["findings"][0]["severity"] = "high"
        self.write_report(report)
        code, _, err = self.run_cli(["ledger", "append", str(self.report_path),
                                     "--pack", str(self.pack), "--ledger", str(self.ledger)])
        self.assertEqual(code, 1)
        self.assertIn("nothing was written", err)
        self.assertFalse(self.ledger.exists())

    def test_tampered_ledger_exits_1(self):
        append(self.report_path, self.pack, self.ledger)
        entry = json.loads(self.ledger.read_text(encoding="utf-8").splitlines()[0])
        entry["pack_sha256"] = "not-a-hash"
        self.ledger.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")
        code, out, err = self.run_cli(["ledger", "verify", str(self.ledger)])
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)
        self.assertIn("pack_sha256", err)

    def test_missing_pack_exits_3(self):
        code, _, err = self.run_cli(["ledger", "append", str(self.report_path),
                                     "--pack", str(self.tmp / "nope"),
                                     "--ledger", str(self.ledger)])
        self.assertEqual(code, 3)
        self.assertIn("error:", err)

    def test_help_lists_the_ledger_command(self):
        code, out, _ = self.run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("ledger", out)


if __name__ == "__main__":
    unittest.main()

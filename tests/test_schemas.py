"""Schema tests: the two JSON Schemas plus a stdlib-only subset validator."""

import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from crosscheck.minischema import validate

ROOT = Path(__file__).resolve().parents[1]


def load_schema(name):
    return json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))


def load_make_pack():
    """Import ``examples/synth_omics/make_pack.py`` by path."""
    spec = importlib.util.spec_from_file_location(
        "make_pack", ROOT / "examples" / "synth_omics" / "make_pack.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CLAIMS_SCHEMA = load_schema("claims.schema.json")
REVIEW_SCHEMA = load_schema("review_report.schema.json")


class TestClaimsSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.pack_dir = Path(tmp.name) / "pack"
        load_make_pack().build_pack(7, cls.pack_dir)
        cls.claims = json.loads((cls.pack_dir / "claims.json").read_text(encoding="utf-8"))

    def errors(self, document):
        return validate(document, CLAIMS_SCHEMA)

    def test_generated_claims_are_valid(self):
        self.assertEqual(self.errors(self.claims), [])

    def test_every_kind_in_the_pack_is_declared(self):
        kinds = {claim["kind"] for claim in self.claims["claims"]}
        declared = set(CLAIMS_SCHEMA["$defs"]["claim"]["properties"]["kind"]["enum"])
        self.assertTrue(kinds <= declared, kinds - declared)

    def test_missing_required_field_is_rejected(self):
        document = copy.deepcopy(self.claims)
        del document["claims"][0]["locator"]
        self.assertTrue(any("missing required property 'locator'" in e for e in self.errors(document)))

    def test_unexpected_property_is_rejected(self):
        document = copy.deepcopy(self.claims)
        document["claims"][0]["surprise"] = 1
        self.assertTrue(any("unexpected property 'surprise'" in e for e in self.errors(document)))

    def test_unknown_kind_is_rejected(self):
        document = copy.deepcopy(self.claims)
        document["claims"][0]["kind"] = "sql_query"
        self.assertTrue(any("is not one of" in e for e in self.errors(document)))

    def test_bad_locator_is_rejected(self):
        document = copy.deepcopy(self.claims)
        document["claims"][0]["locator"] = "report.md#12"
        self.assertTrue(any("does not match" in e for e in self.errors(document)))

    def test_bad_id_is_rejected(self):
        document = copy.deepcopy(self.claims)
        document["claims"][0]["id"] = "C1"
        self.assertTrue(any("does not match" in e for e in self.errors(document)))

    def test_parent_traversal_in_params_is_rejected(self):
        document = copy.deepcopy(self.claims)
        document["claims"][0]["params"]["file"] = "../outside.csv"
        self.assertTrue(any("does not match" in e for e in self.errors(document)))

    def test_params_are_checked_per_kind(self):
        document = copy.deepcopy(self.claims)
        claim = next(c for c in document["claims"] if c["kind"] == "file_hash")
        del claim["params"]["sha256"]
        self.assertTrue(any("missing required property 'sha256'" in e for e in self.errors(document)))

    def test_wrong_params_type_is_rejected(self):
        document = copy.deepcopy(self.claims)
        claim = next(c for c in document["claims"] if c["kind"] == "sample_n")
        claim["params"]["expected"] = "ten"
        self.assertTrue(any("expected type integer" in e for e in self.errors(document)))


class TestReviewReportSchema(unittest.TestCase):
    def setUp(self):
        self.report = {
            "schema": "crosscheck.review/0.1",
            "reviewer": {"id": "codex", "model": "example-model"},
            "pack_sha256": "0" * 64,
            "findings": [
                {
                    "claim_id": "C003",
                    "severity": "major",
                    "category": "wrong-direction",
                    "verdict": "refuted",
                    "rationale": "The data show a positive fold change.",
                    "suggested_fix": "Rewrite the sentence as 上调.",
                    "confidence": 0.8,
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

    def errors(self, document):
        return validate(document, REVIEW_SCHEMA)

    def test_valid_report(self):
        self.assertEqual(self.errors(self.report), [])

    def test_unexpected_top_level_property_is_rejected(self):
        document = copy.deepcopy(self.report)
        document["next_steps"] = []
        self.assertTrue(any("unexpected property 'next_steps'" in e for e in self.errors(document)))

    def test_unknown_severity_is_rejected(self):
        document = copy.deepcopy(self.report)
        document["findings"][0]["severity"] = "high"
        self.assertTrue(any("is not one of" in e for e in self.errors(document)))

    def test_unknown_verdict_is_rejected(self):
        document = copy.deepcopy(self.report)
        document["findings"][0]["verdict"] = "unknown"
        self.assertTrue(any("is not one of" in e for e in self.errors(document)))

    def test_confidence_out_of_range_is_rejected(self):
        document = copy.deepcopy(self.report)
        document["findings"][0]["confidence"] = 1.5
        self.assertTrue(any("above maximum" in e for e in self.errors(document)))

    def test_missing_finding_field_is_rejected(self):
        document = copy.deepcopy(self.report)
        del document["findings"][1]["rationale"]
        self.assertTrue(any("missing required property 'rationale'" in e for e in self.errors(document)))

    def test_reviewer_needs_id_and_model(self):
        document = copy.deepcopy(self.report)
        document["reviewer"] = {"id": "codex"}
        self.assertTrue(any("missing required property 'model'" in e for e in self.errors(document)))

    def test_ledger_entry_format_is_declared(self):
        entry = {
            "ts": "2026-12-13T08:00:00Z",
            "reviewer_id": "codex",
            "pack_sha256": "0" * 64,
            "report_sha256": "1" * 64,
            "summary": "1 refuted, 1 unverifiable",
        }
        self.assertEqual(validate(entry, REVIEW_SCHEMA["$defs"]["ledger_entry"]), [])


class TestMiniSchema(unittest.TestCase):
    def test_unknown_keyword_is_ignored(self):
        self.assertEqual(validate({"a": 1}, {"type": "object", "description": "x"}), [])

    def test_type_list(self):
        self.assertEqual(validate(None, {"type": ["string", "null"]}), [])
        self.assertTrue(validate(1, {"type": ["string", "null"]}))

    def test_boolean_is_not_a_number(self):
        self.assertTrue(validate(True, {"type": "number"}))

    def test_unsupported_ref_raises(self):
        with self.assertRaises(ValueError):
            validate({}, {"$ref": "https://example.com/schema"})


if __name__ == "__main__":
    unittest.main()

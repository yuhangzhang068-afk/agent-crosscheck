"""Guards for the files that tell agents and CI what to do (v0.2, step C15)."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestAgentsMd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")

    def test_reviewer_role_points_at_the_contract_and_the_schema(self):
        for needle in ("prompts/reviewer.md", "schemas/review_report.schema.json",
                       "docs/PROTOCOL.md", "pack_sha256"):
            self.assertIn(needle, self.text)

    def test_reviewer_is_told_not_to_touch_the_pack(self):
        self.assertIn("Do not modify the pack", self.text)

    def test_reviewer_is_told_that_an_invalid_report_is_not_a_review(self):
        self.assertIn("An invalid report is not a review", self.text)

    def test_fixture_is_marked_as_not_an_ai_result(self):
        self.assertIn("not an AI result", self.text)

    def test_commit_gate_is_written_down(self):
        self.assertIn("python3 tools/scan_secrets.py && python3 -m unittest discover -s tests",
                      self.text)


class TestCiWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = ROOT / ".github" / "workflows" / "ci.yml"
        cls.text = cls.path.read_text(encoding="utf-8")

    def test_runs_on_ubuntu_with_both_python_versions(self):
        self.assertIn("runs-on: ubuntu-latest", self.text)
        self.assertIn('python-version: ["3.12", "3.13"]', self.text)

    def test_runs_the_secret_scan_and_every_test(self):
        self.assertIn("run: python3 tools/scan_secrets.py", self.text)
        self.assertIn("run: python3 -m unittest discover -s tests", self.text)

    def test_has_no_deploy_or_release_step(self):
        for forbidden in ("deploy", "release", "pypi", "twine"):
            self.assertNotIn(forbidden, self.text.lower())


if __name__ == "__main__":
    unittest.main()

"""Tests for the command-line surface."""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestCliHelp(unittest.TestCase):
    def run_help(self):
        result = subprocess.run(
            [sys.executable, "-m", "crosscheck", "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_help_lists_every_subcommand(self):
        out = self.run_help()
        for command in ("verify", "heuristic-baseline", "bench", "ledger", "score-review"):
            self.assertIn(command, out)

    def test_unknown_command_is_rejected(self):
        result = subprocess.run(
            [sys.executable, "-m", "crosscheck", "nope"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()

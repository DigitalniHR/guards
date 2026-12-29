"""Tests of pr_checks.py: one failed check fails the entry script and is named. Run: python3 pr_checks.test.py"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / "pr_checks.py").read_text()
NAMES = ("house_rules", "duplicate_rules", "pr_guard", "lint_changed", "risk_check")


def entry(failing=()):
    """The entry script next to stub checks, run from another folder, as in a repository that clones the guards."""
    with tempfile.TemporaryDirectory() as checks, tempfile.TemporaryDirectory() as repo:
        (Path(checks) / "pr_checks.py").write_text(SOURCE)
        for name in NAMES:
            (Path(checks) / f"{name}.py").write_text(f"print('ran {name}')\nraise SystemExit({int(name in failing)})\n")
        r = subprocess.run([sys.executable, "-I", f"{checks}/pr_checks.py"], cwd=repo, capture_output=True, text=True)
        return r.returncode, r.stdout


class PrChecks(unittest.TestCase):
    def test_all_pass(self):
        code, out = entry()
        self.assertEqual(code, 0, out)
        for name in NAMES:
            self.assertIn(f"ran {name}", out)
            self.assertIn(f"  {name}: pass", out)

    def test_one_failure_is_named_and_the_others_still_run(self):
        code, out = entry(failing=("duplicate_rules",))
        self.assertEqual(code, 1, out)
        self.assertIn("shared checks failed: duplicate_rules\n", out)
        self.assertIn("ran lint_changed", out)
        self.assertNotIn("ran risk_check", out)

    def test_second_check_failure(self):
        code, out = entry(failing=("risk_check",))
        self.assertEqual(code, 1, out)
        self.assertIn("shared checks failed: risk_check\n", out)


if __name__ == "__main__":
    unittest.main()

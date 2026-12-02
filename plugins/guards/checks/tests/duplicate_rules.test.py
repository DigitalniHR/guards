"""Cases of duplicate_rules.py: file selection, normalizing, duplicate detection, the threshold, the ignore list and the report."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import duplicate_rules as d  # noqa: E402

RULE = "Every open issue has a Done when line in the body, so the engineer knows when the work is finished and can close it."


class Selection(unittest.TestCase):
    def test_rule_files(self):
        for p in ("CLAUDE.md", "dhr/AGENTS.md", ".agents/skills/x/SKILL.md", "skills/github/SKILL.md", "standards/code.md", "routines/a/SKILL.md"):
            self.assertTrue(d.is_rule_file(p), p)

    def test_other_files_and_archives(self):
        for p in ("README.md", "content/post.md", "archive/CLAUDE.md", "x/legacy/skills/a.md", "skills/node_modules/a/README.md"):
            self.assertFalse(d.is_rule_file(p), p)


class Detection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_same_rule_in_two_files_is_one_duplicate(self):
        a = self.write("CLAUDE.md", f"- {RULE}\n")
        b = self.write("skills/x/SKILL.md", f"1. `{RULE}`\n")
        dups = d.duplicates([a, b], self.root)
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0][1], ["CLAUDE.md", "skills/x/SKILL.md"])

    def test_short_lines_headings_and_code_pass(self):
        a = self.write("CLAUDE.md", f"Short rule.\n# {RULE}\n```\n{RULE}\n```\n")
        b = self.write("AGENTS.md", f"Short rule.\n# {RULE}\n```\n{RULE}\n```\n")
        self.assertEqual(d.duplicates([a, b], self.root), [])

    def test_ignore_file_and_exit_code(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write("CLAUDE.md", RULE + "\n")
        self.write("standards/a.md", RULE + "\n")
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)
        script = os.path.join(os.path.dirname(HERE), "duplicate_rules.py")
        run = lambda: subprocess.run([sys.executable, "-I", script], cwd=self.root, capture_output=True, text=True)
        r = run()
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stdout.startswith("Duplicate rules: 1 "))
        self.write(d.IGNORE_FILE, "# a comment\n" + d.normalize(RULE)[: d.KEY_CHARS] + "\n")
        self.assertEqual(run().returncode, 0)

    def test_report_caps_the_list(self):
        dups = [(f"rule {i}", ["a.md", "b.md"]) for i in range(d.MAX_LISTED + 5)]
        text = d.report(dups)
        self.assertIn("... and 5 more", text)
        self.assertEqual(d.report([]).splitlines()[0], "Duplicate rules: 0 duplicate rule lines.")


if __name__ == "__main__":
    unittest.main()

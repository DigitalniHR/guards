"""Cases of risk_check.py: the risk signs, the gate with a fake second Claude, the rounds of one pull request."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import risk_check as r  # noqa: E402


def add(path, *lines):
    return [(path, "+", x) for x in lines]


def gone(path, *lines):
    return [(path, "-", x) for x in lines]


def finding(blocks=True, where="a.py:1"):
    return {"blocks": blocks, "where": where, "failure": "it fails", "fix": "repair it"}


class Signs(unittest.TestCase):
    def hard(self, lines):
        return r.signs(lines)[0]

    def test_hard_signs(self):
        for name, lines in {
            "delete": add("a.py", "shutil.rmtree(folder)"),
            "timer": gone("railway.json", '  "cronSchedule": "5 4 * * *",'),
            "money limit": gone("a.py", "DAY_LIMIT_USD = 10") + add("a.py", "DAY_LIMIT_USD = 50"),
            "access": add(".github/workflows/a.yml", "  contents: write"),
            "alarm or check cut down": gone("core/alarms.py", *[f"line {i}" for i in range(12)]),
            "migration": add("core/migrations/030.sql", "ALTER TABLE x ADD y int;"),
        }.items():
            self.assertEqual(self.hard(lines), [name])

    def test_no_risk(self):
        for lines in (
            add("a.py", "x = 1"),
            add("README.md", "DROP TABLE x"),
            add("a.py", "# shutil.rmtree(folder)"),
            add("a.py", "NEW_LIMIT_USD = 5"),
            add("tests/test_a.py", "shutil.rmtree(tmp)"),
            gone("a.py", "shutil.rmtree(x)") + add("b.py", "shutil.rmtree(x)"),
        ):
            self.assertEqual(self.hard(lines), [], lines)

    def test_soft_signs_add_up(self):
        lines = gone("tests/test_a.py", "assert x") + add("core/run.py", "except Exception:")
        hard, soft = r.signs(lines)
        self.assertEqual((hard, soft), ([], ["error may be hidden", "test weaker"]))
        self.assertTrue(r.risky(hard, soft))
        self.assertFalse(r.risky([], ["critical path"]))
        self.assertIn("critical path", r.signs(lines, ["^core/"])[1])


class Gate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo, self.cache = Path(tmp.name, "repo"), Path(tmp.name, "cache")
        self.repo.mkdir()
        event = Path(tmp.name, "event.json")
        event.write_text(json.dumps({"pull_request": {"number": 7, "title": "T {x}", "body": "B"}}))
        env = {
            "GITHUB_EVENT_PATH": str(event),
            "GITHUB_REPOSITORY": "o/r",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@t",
        }
        for p in (
            mock.patch.dict(os.environ, env),
            mock.patch.object(r, "CACHE", self.cache),
            mock.patch.object(r, "status"),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.old = os.getcwd()
        self.addCleanup(lambda: os.chdir(self.old))
        os.chdir(self.repo)
        self.git("init", "-q", "-b", "main")
        self.commit("a.py", "x = 1\n", "start")
        self.git("checkout", "-q", "-b", "work")

    def git(self, *a):
        subprocess.run(["git", *a], check=True, capture_output=True)

    def commit(self, name, text, message):
        Path(name).write_text(text)
        self.git("add", ".")
        self.git("commit", "-q", "-m", message)

    def gate(self, *findings):
        self.prompts = []

        def ask(prompt, folder):
            self.prompts.append(prompt)
            return {"findings": list(findings), "hardest_to_undo": "h", "not_checked": "n"}

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = r.main(["main"], ask=ask)
        return code, out.getvalue()

    def test_a_small_change_asks_nobody(self):
        self.commit("a.py", "x = 2\n", "small")
        self.assertEqual(self.gate(finding())[0], 0)
        self.assertEqual(self.prompts, [])

    def test_a_finding_stops_and_the_same_change_is_judged_once(self):
        self.commit("a.py", "shutil.rmtree(x)\n", "risk")
        code, out = self.gate(finding(), finding(False))
        self.assertEqual(code, 1)
        self.assertIn("STOPS THE MERGE", out)
        self.assertEqual(self.gate()[0], 1)
        self.assertEqual(self.prompts, [])

    def test_moved_lines_are_judged_again(self):
        self.commit("a.py", "shutil.rmtree(x)\nif dry:\n", "risk")
        self.gate()
        self.commit("a.py", "if dry:\nshutil.rmtree(x)\n", "order")
        self.gate()
        self.assertEqual(len(self.prompts), 1)

    def test_at_most_three_stop(self):
        self.commit("a.py", "shutil.rmtree(x)\n", "risk")
        self.assertEqual(self.gate(*[finding() for _ in range(6)])[1].count("STOPS THE MERGE"), 3)

    def test_the_next_round_knows_the_last_one(self):
        self.commit("a.py", "shutil.rmtree(x)\n", "risk")
        self.gate(finding(where="a.py:77"))
        self.assertIn("first round", self.prompts[0])
        self.commit("a.py", "shutil.rmtree(y)\n", "repair\n\nSecond-check-answer: y is a temp folder")
        self.assertEqual(self.gate(finding(False))[0], 0)
        self.assertIn("a.py:77", self.prompts[0])
        self.assertIn("y is a temp folder", self.prompts[0])

    def test_no_answer_of_claude_stops(self):
        self.commit("a.py", "shutil.rmtree(x)\n", "risk")

        def ask(prompt, folder):
            raise RuntimeError("no sign-in")

        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(r.main(["main"], ask=ask), 1)
        self.assertIn("could not run", out.getvalue())


class Ask(unittest.TestCase):
    def test_reads_only_and_never_an_api_key(self):
        seen = {}

        def call(cmd, **k):
            seen.update(cmd=cmd, env=k["env"])
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"structured_output": {"findings": []}}), "")

        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k", "GH_TOKEN": "g"}):
            r.ask("p", "/tmp", call)
        self.assertEqual(seen["cmd"][seen["cmd"].index("--tools") + 1], "Read,Grep,Glob")
        self.assertFalse({"ANTHROPIC_API_KEY", "GH_TOKEN"} & set(seen["env"]))

    def test_an_error_is_no_pass(self):
        with self.assertRaises(RuntimeError):
            r.ask(
                "p",
                "/tmp",
                lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, '{"is_error": true, "result": "limit"}', ""),
            )


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Test of lint_changed.py on a temporary git repository with a real ruff. Run: python3 <this file>"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

CHECKS = Path(__file__).resolve().parents[1]
SCRIPT = CHECKS / "lint_changed.py"

with tempfile.TemporaryDirectory() as tmp:
    repo = Path(tmp) / "repo"
    repo.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                       capture_output=True)

    def commit(files):
        for name, text in files.items():
            (repo / name).write_text(text)
        git("add", "-A")
        git("commit", "-qm", "c")

    def lint():
        return subprocess.run([sys.executable, str(SCRIPT), "HEAD^"], cwd=repo, capture_output=True, text=True)

    git("init", "-q")
    commit({"ruff.toml": (CHECKS / "ruff.toml").read_text(), "old.py": "import os\n"})
    commit({"old.py": "import os\nx = 1\n"})
    r = lint()
    assert r.returncode == 0, r.stdout + r.stderr  # an old finding in a changed file passes
    commit({"old.py": "import os\nimport re\n"})
    r = lint()
    assert r.returncode == 1 and "F401: 2 findings, 1 at the base" in r.stdout, r.stdout + r.stderr
    commit({"new.py": f"x = '{'a' * 130}'\n"})
    r = lint()
    assert r.returncode == 1 and "E501" in r.stdout, r.stdout + r.stderr
    commit({"ruff.toml": "line-length = 500\n"})
    r = lint()
    assert r.returncode == 1 and "must equal" in r.stdout, r.stdout + r.stderr
    commit({"ruff.toml": (CHECKS / "ruff.toml").read_text()})
    # system#1836: the function `signs` of system#1789, 40 in the report; ruff C901 let it pass
    signs = (Path(__file__).parent / "signs_1789.txt").read_text()
    commit({"a.py": signs})
    r = lint()
    assert r.returncode == 1 and "signs new -> 40" in r.stdout, r.stdout + r.stderr
    # a move to another file and a new name are no change of an old function
    commit({"a.py": "x = 1\n", "b.py": signs})
    r = lint()
    assert r.returncode == 0, r.stdout + r.stderr
    commit({"b.py": signs.replace("def signs(", "def marks(")})
    r = lint()
    assert r.returncode == 0, r.stdout + r.stderr
    # an old function must not rise, also with a second function of the same name in the file
    marks = (repo / "b.py").read_text()
    commit({"b.py": marks + "    if lines and critical:\n        return None\n"})
    r = lint()
    assert r.returncode == 1 and "marks 40 -> 42" in r.stdout, r.stdout + r.stderr
    commit({"b.py": (repo / "b.py").read_text() + "\n\nclass C:\n    def marks(self):\n        return 1\n"})
    r = lint()
    assert r.returncode == 0, r.stdout + r.stderr
tools = CHECKS.parents[2] / "skills/officer-cto/scripts/requirements-tools.txt"  # not in the public copy
assert not tools.is_file() or f'lizard=={re.search(r'LIZARD = "([^"]+)"', SCRIPT.read_text())[1]}' in tools.read_text()
print("ok lint_changed")

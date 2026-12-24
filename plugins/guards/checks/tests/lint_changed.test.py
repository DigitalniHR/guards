#!/usr/bin/env python3
"""Test of lint_changed.py on a temporary git repository with a real ruff. Run: python3 <this file>"""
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
print("ok lint_changed")

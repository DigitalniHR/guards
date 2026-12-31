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
            (repo / name).parent.mkdir(exist_ok=True)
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
    # system#1900: the same measure for TypeScript, PHP and JavaScript
    def ifs(n, pad="  "):
        return "".join(f"{pad}if (x === {i}) {{ y() }}\n" for i in range(n - 1))

    def ts(n, name="card"):
        return f"function {name}(x: number) {{\n{ifs(n)}}}\n"

    def php(n, name="check"):
        return f"<?php\nfunction {name}($x) {{\n" + ifs(n).replace("x ===", "$x ===").replace("y() ", "y(); ") + "}\n"

    def anon(n):
        return f"items.forEach(function (x) {{\n{ifs(n)}}});\n"

    commit({"card.ts": ts(36)})
    r = lint()
    assert r.returncode == 1 and "card new -> 36" in r.stdout, r.stdout + r.stderr
    commit({"check.php": php(17)})
    commit({"check.php": php(19)})
    r = lint()
    assert r.returncode == 1 and "check 17 -> 19" in r.stdout, r.stdout + r.stderr
    commit({"a.js": anon(20), "page.php": php(20, "page")})
    commit({"a.js": anon(20) + "// more\n", "page.php": php(20, "page") + "// more\n"})  # unchanged old functions
    r = lint()
    assert r.returncode == 0, r.stdout + r.stderr
    commit({"a.js": "var z = 1;\n", "moved.js": anon(20), "page.php": "<?php\n", "lib.php": php(20, "page")})  # moved
    r = lint()
    assert r.returncode == 0, r.stdout + r.stderr
    commit({"lib.php": php(20, "render")})  # renamed
    r = lint()
    assert r.returncode == 0, r.stdout + r.stderr
    commit({"moved.js": anon(3) + anon(20)})  # a new small function before an old one with no name
    r = lint()
    assert r.returncode == 0, r.stdout + r.stderr
    commit({"moved.js": anon(3) + anon(22)})
    r = lint()
    assert r.returncode == 1 and "(anonymous) 20 -> 22" in r.stdout, r.stdout + r.stderr
    commit({"other.js": anon(18).replace("y()", "w()")})  # a new function with no name, not one that left
    r = lint()
    assert r.returncode == 1 and "(anonymous) new -> 18" in r.stdout, r.stdout + r.stderr
    # tests, built and foreign code are not measured, as in the report
    commit({"card.test.ts": ts(30), "dist/a.js": anon(30), "vendor/a.php": php(30), "a.min.js": anon(30)})
    r = lint()
    assert r.returncode == 0, r.stdout + r.stderr
report = CHECKS.parents[2] / "skills/officer-cto/scripts"
if (report / "code_tools.py").is_file():  # not in the public copy
    sys.path[:0] = [str(report), str(CHECKS)]
    import code_tools
    import lint_changed
    assert lint_changed.LANGS == code_tools.LANGS
    for path in ("a.py", "a.cjs", "a.css", "a.sh", "src/a.tsx", "x/a.php", "a.test.ts", "Tests/a.php", "dist/a.js",
                 "a/dist/b.mjs", "vendor/a.php", "node_modules/a.js", "data/a.py", "fixtures/a.py", "a.min.js",
                 "redist/a.js"):
        assert lint_changed.measured(path) == code_tools.measured(path), path
tools = CHECKS.parents[2] / "skills/officer-cto/scripts/requirements-tools.txt"  # not in the public copy
assert not tools.is_file() or f'lizard=={re.search(r'LIZARD = "([^"]+)"', SCRIPT.read_text())[1]}' in tools.read_text()
print("ok lint_changed")

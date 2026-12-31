"""The one linter check of the changed files of a pull request, for every repository (system#1681).

A new Python file must be clean. A changed file must have no more findings of a rule than it had at the base: old dense
code stays until it is changed for another reason, but no change may add to it. Complexity is not a ruff rule: it is the
measure of the Code base report (lizard, system#1836), over the same languages and files (Python, JavaScript,
TypeScript, PHP; no tests, no built or foreign code; system#1900), by function: a new function is at or below LIMIT, an
old one over LIMIT does not rise; a function that moved or got a new name keeps its old value; a function with no name
is known by its body. The setting is ruff.toml next to this file; the ruff.toml at the root of the checked repository
must equal it (editors and `ruff check` read that copy).
Usage: python3 -I lint_changed.py <base ref> [head ref]   (in the root of the checkout; head default HEAD).
RUFF=<path> uses an installed ruff; lizard must then be installed for this Python. LINT_TOOLS=<folder> keeps the two
tools there for the next run (the hook push-lint.mjs); without it each run installs them in a temporary folder."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

VERSION = "0.17.8"
LIZARD = "1.26.2"  # the version of skills/officer-cto/scripts/requirements-tools.txt
LIMIT = 15
# What the complexity measure reads: a copy of measured() of skills/officer-cto/scripts/code_tools.py, which the public
# copy of the guards does not hold; the test holds the two equal.
LANGS = (".py", ".js", ".mjs", ".ts", ".tsx", ".php")
UNMEASURED = re.compile(r"(^|/)(vendor|node_modules|fixtures|data|dist)/|\.min\.")
NO_NAME = "(anonymous)"  # the name lizard gives to every function with no name
CONFIG = Path(__file__).resolve().parent / "ruff.toml"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, errors="replace", check=True).stdout


def measured(path: str) -> bool:
    return path.endswith(LANGS) and "test" not in path.lower() and not UNMEASURED.search(path)


def python(path: str) -> bool:
    return path.endswith(".py")


def changed(base: str, head: str = "HEAD", wanted=python):
    """(path at the base or None, path now or None) of every added, changed, renamed or deleted file that is wanted."""
    parts = git("diff", "--name-status", "-z", "-M", "--diff-filter=AMRD", base, head).split("\0")
    i = 0
    while i < len(parts) - 1:
        status = parts[i]
        old, new = (parts[i + 1], parts[i + 2]) if status.startswith("R") else (parts[i + 1], parts[i + 1])
        i += 3 if status.startswith("R") else 2
        was = old if status != "A" and wanted(old) else None
        now = new if status != "D" and wanted(new) else None
        if was or now:
            yield was, now


def findings(ruff: str, path: str, source: str) -> list:
    r = subprocess.run([ruff, "check", "--no-cache", "--config", str(CONFIG), "--output-format", "json",
                        "--stdin-filename", path, "-"], input=source, capture_output=True, text=True)
    if r.returncode not in (0, 1):
        raise SystemExit(f"ruff failed on {path}: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout)


def functions(ref: str, path: str) -> dict:
    """{name: [(complexity, first line, body without the first line)]} of one version of a file."""
    import lizard
    source = git("show", f"{ref}:{path}")
    lines = source.splitlines()
    out = defaultdict(list)
    for f in lizard.analyze_file.analyze_source_code(path, source).function_list:
        # without the first line, which holds the name; a function of one line has only that line
        body = tuple(x.strip() for x in lines[f.start_line:f.end_line] or lines[f.start_line - 1:f.end_line])
        out[f.name].append((f.cyclomatic_complexity, f.start_line, body))
    return out


def pair(now: list, before: list):
    """The functions of one name in one file, at the head and at the base: an unchanged one pairs first, then
    an equal value, then the highest.
    Returns the head ones that are new or rose, each with its old value or None, and the base ones with no partner."""
    now, before = sorted(now, reverse=True), sorted(before, reverse=True)
    for part in (lambda f: (f[0], f[2]), lambda f: f[0]):
        for f in list(now):
            same = next((b for b in before if part(b) == part(f)), None)
            if same:
                now.remove(f)
                before.remove(same)
    risen = [(f, before[i][0] if i < len(before) else None) for i, f in enumerate(now)]
    return [(f, was) for f, was in risen if was is None or f[0] > was], before[len(now):]


def complexity(base: str, files: list, head: str = "HEAD") -> list:
    """(path, line, name, old value or None, value) of every function that the change made too complex."""
    over, gone = [], []
    for old, new in files:
        now = functions(head, new) if new else {}
        before = functions(base, old) if old else {}
        for name in set(now) | set(before):
            risen, left = pair(now.get(name, []), before.get(name, []))
            over += [(new, name, f, was) for f, was in risen if f[0] > LIMIT]
            gone += [(name, b) for b in left]
    bad = []
    for path, name, (value, line, body), was in over:
        # moved: the same name left another place with this value or more; renamed or with no name: the same body left
        same_name = name != NO_NAME
        source = next((g for g in gone if (same_name and g[0] == name and g[1][0] >= value) or g[1][2] == body), None)
        if source:
            gone.remove(source)
        else:
            bad.append((path, line, name, was, value))
    return sorted(bad)


def report_complexity(base: str, files: list, head: str) -> int:
    found = complexity(base, files, head)
    for path, line, name, was, value in found:
        print(f"::error file={path},line={line}::complexity: {name} {was or 'new'} -> {value}, the limit is {LIMIT}")
    return len(found)


def check(ruff: str, base: str, head: str = "HEAD") -> int:
    bad = 0
    if not Path("ruff.toml").is_file() or Path("ruff.toml").read_text() != CONFIG.read_text():
        print("::error file=ruff.toml::ruff.toml must equal plugins/guards/checks/ruff.toml of DigitalniHR/system")
        bad += 1
    code = list(changed(base, head, measured))
    bad += report_complexity(base, code, head)
    files = [(old, new) for old, new in changed(base, head) if new]
    for old, new in files:
        now = findings(ruff, new, git("show", f"{head}:{new}"))
        before = Counter(f["code"] for f in findings(ruff, old, git("show", f"{base}:{old}"))) if old else Counter()
        for code, count in sorted(Counter(f["code"] for f in now).items()):
            if count > before[code]:
                bad += 1
                print(f"::error file={new}::{code}: {count} findings, {before[code]} at the base")
                for f in now:
                    if f["code"] == code:
                        print(f"  {new}:{f['location']['row']}: {code} {f['message']}")
    print(f"linter: {len(files)} changed Python files, complexity of {len(code)} code files by lizard {LIZARD},"
          f" {bad} failures")
    return 1 if bad else 0


def install(folder: str) -> None:
    subprocess.run([sys.executable, "-m", "venv", folder], check=True)
    pip = [f"{folder}/bin/python", "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    subprocess.run([*pip, f"ruff=={VERSION}", f"lizard=={LIZARD}"], check=True)


def run_with(folder: str, base: str, head: str) -> int:
    sys.path.append(f"{folder}/lib/python{sys.version_info[0]}.{sys.version_info[1]}/site-packages")
    return check(f"{folder}/bin/ruff", base, head)


def main(base: str, head: str = "HEAD") -> int:
    if os.environ.get("RUFF"):
        return check(os.environ["RUFF"], base, head)
    if os.environ.get("LINT_TOOLS"):
        name = f"ruff-{VERSION}-lizard-{LIZARD}-py{sys.version_info[0]}.{sys.version_info[1]}"
        kept = Path(os.environ["LINT_TOOLS"]) / name
        if not (kept / "ready").is_file():
            shutil.rmtree(kept, ignore_errors=True)
            kept.parent.mkdir(parents=True, exist_ok=True)
            install(str(kept))
            (kept / "ready").touch()
        return run_with(str(kept), base, head)
    with tempfile.TemporaryDirectory() as tmp:
        install(tmp)
        return run_with(tmp, base, head)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))

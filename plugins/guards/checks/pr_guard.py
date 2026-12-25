"""PR guard: a pull request may not weaken the tests or put a secret in git. One copy for every repository (Boss, 17 Dec 2026).

The agents merge their own PRs on green and nobody reads them, so a check must stop the one shortcut that turns a red
PR green without a fix: delete, skip or switch off a test. The hard rule "no key in git" (CLAUDE.md, Safety) is held here
too, before the merge. Pure diff reading, no model call.

Fails on:
T1 a deleted test file, unless the same PR deletes the code it tests: a non-test file whose stem is in its stem, or
   a non-test file of the unit (the folder above its tests/ folder, else its own folder) that the test names, or the
   whole unit. Another deleted file of the same folder is no reason. A rename is no delete.
T2 an added skip or only marker in a test file (pytest/unittest skip, xfail, it.skip, describe.only, xit, t.Skip ...).
   A conditional skip (skipIf, skipUnless, skipif: a tool or OS the runner lacks) passes.
T3 fewer test lines in a CI workflow than before, or an added `continue-on-error: true`, `|| true`
   on a test line, `if: false`, or a pytest `--ignore`/`--deselect`. A removed test line passes when the same PR
   deletes the code it tests: the whole folder of its step (`working-directory`, `cd`), else every path it names.
S1 an added `.env` file (`.env.example`, `.env.sample`, `.env.template` are allowed) or an added private key block.
Fix: make the test pass for real. A test that is wrong is fixed in the same PR, not removed.
Usage: python3 -I pr_guard.py [base]   (from the root of the git checkout; base default origin/main; in CI on the PR merge commit: HEAD^1). Exit 1 on a finding.
"""
import re
import subprocess
import sys
from pathlib import PurePosixPath

TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]+\.py$|_test\.(py|go)$|\.(test|spec)\.[cm]?[jt]sx?$")
SKIP = re.compile(r"@pytest\.mark\.(skip|xfail)\b|\bpytest\.skip\(|@unittest\.skip\(|\.skipTest\(|\bunittest\.skip\("
                  r"|\b(it|test|describe)\.(skip|only|todo)\(|\b(xit|xdescribe|xtest|fit|fdescribe)\(|\bt\.Skip(Now|f)?\(")
TEST_CMD = re.compile(r"\b(pytest|unittest|npm (run )?test|yarn test|go test|cargo test|node --test|run_tests)\b|\.test\.\w+|\btests?/")
OFF = re.compile(r"continue-on-error:\s*true|^\s*if:\s*(false|\$\{\{\s*false\s*\}\})\s*$|--ignore(-glob)?=|--deselect\b")
STEP = re.compile(r"^\s*- |^ {0,2}[\w-]+:\s*$")  # a step or a job of a workflow starts here
FOLDER = re.compile(r"^\s*(?:-\s+)?working-directory:\s*['\"]?([^'\"#\s]+)|(?:^|[\s;&|])cd\s+['\"]?([^'\";&|\s]+)")
HUNK = "\0"  # between two hunks of the removed lines: they are not one step
ENV_OK = (".env.example", ".env.sample", ".env.template")
KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")


def is_test(path):
    return bool(TEST_PATH.search(path))


def stem(path):
    s = PurePosixPath(path).name.split(".")[0]
    return re.sub(r"^test_|_test$", "", s)


def unit(path):
    parts = path.split("/")
    for i, p in enumerate(parts[:-1]):
        if p in ("tests", "test", "__tests__", "spec"):
            return "/".join(parts[:i])
    return "/".join(parts[:-1])


def code_gone_at(path, deleted, left):
    """True when the PR deletes the code that a test step tests at this file or folder."""
    path = path.removeprefix("./").rstrip("/")
    if path in deleted:
        return not is_test(path) or any(not is_test(c) and stem(c) in stem(path) for c in deleted)
    folder = unit(path + "/x")
    under = folder + "/"
    return bool(folder) and any(p.startswith(under) for p in deleted) and not any(p.startswith(under) for p in left)


def lost_runs(lines, deleted, left):
    """The removed test lines of a workflow whose code is not deleted with them."""
    steps = [[]]
    for line in lines:
        if line == HUNK or STEP.search(line):
            steps.append([])
        steps[-1].append(line)
    out = []
    for step in steps:
        folders = [a or b for l in step for a, b in FOLDER.findall(l)]
        for line in runs(step):
            paths = folders or [w for w in re.split(r"[\s'\";&|]+", line) if "/" in w and w[0] not in "-$"]
            if not paths or not all(code_gone_at(p, deleted, left) for p in paths):
                out.append(line)
    return out


def tested_code_gone(test, code_gone, text, left):
    """True when the PR deletes the code of this deleted test: by name, by a mention in the test, or the whole unit."""
    folder = unit(test) + "/"
    near = [c for c in code_gone if folder != "/" and c.startswith(folder)]
    if any(stem(c) in stem(test) for c in code_gone):
        return True
    if any(re.search(rf"\b{re.escape(stem(c))}\b", line) for c in near for line in text):
        return True
    return bool(near) and not any(p.startswith(folder) for p in left)


def runs(lines):
    return [l for l in lines if TEST_CMD.search(l) and not l.strip().startswith("#")]


def check(status, added, removed, left=()):
    """Pure. status: [(code, path)] from `git diff --name-status -M`; added/removed: {path: [line, ...]};
    left: the files the PR does not delete (the files of HEAD and the old names of the renamed ones)."""
    out = []
    deleted = [p for c, p in status if c == "D"]
    code_gone = [p for p in deleted if not is_test(p)]
    for p in deleted:
        if not is_test(p):
            continue
        if not tested_code_gone(p, code_gone, removed.get(p, []), left):
            out.append(f"T1 {p}: test file deleted, its code stays")
    for p, lines in added.items():
        if is_test(p):
            out += [f"T2 {p}: skip marker added: {l.strip()[:80]}" for l in lines if SKIP.search(l)]
        if p.startswith(".github/workflows/"):
            out += [f"T3 {p}: test switched off: {l.strip()[:80]}" for l in lines
                    if OFF.search(l) or (TEST_CMD.search(l) and re.search(r"\|\|\s*true\b", l))]
        name = PurePosixPath(p).name
        if name.startswith(".env") and name not in ENV_OK and ("A", p) in status:
            out.append(f"S1 {p}: .env file added to git")
        if any(KEY.search(l) for l in lines):
            out.append(f"S1 {p}: private key added to git")
    for p, lines in removed.items():
        if p.startswith(".github/workflows/"):
            gone, kept = lost_runs(lines, set(deleted), left), runs(added.get(p, []))
            if len(gone) > len(kept):
                out.append(f"T3 {p}: {len(gone) - len(kept)} test steps removed: {gone[0].strip()[:80]}")
    return out


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def diff(base):
    status, moved = [], []
    for line in git("diff", "--name-status", "-M", f"{base}...HEAD").splitlines():
        f = line.split("\t")
        status.append((f[0][0], f[-1]))
        if f[0][0] == "R":
            moved.append(f[1])
    added, removed, old, new = {}, {}, None, None
    for line in git("diff", "-M", "-U0", f"{base}...HEAD").splitlines():
        if line.startswith("--- "):
            old = line[6:] if line.startswith("--- a/") else None
        elif line.startswith("+++ "):
            new = line[6:] if line.startswith("+++ b/") else None
        elif old and line.startswith("@@"):
            removed.setdefault(old, []).append(HUNK)
        elif new and line.startswith("+"):
            added.setdefault(new, []).append(line[1:])
        elif old and line.startswith("-"):
            removed.setdefault(old, []).append(line[1:])
    left = git("ls-tree", "-r", "-z", "--name-only", "HEAD").split("\0") + moved
    return status, added, removed, left


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    found = check(*diff(base))
    print(f"PR guard: {len(found)} findings against {base}")
    for f in found:
        print(f"- {f}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())

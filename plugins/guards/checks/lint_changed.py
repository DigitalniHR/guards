"""The one linter check of the changed Python files of a pull request, for every repository (system#1681).

A new file must be clean. A changed file must have no more findings of a rule than it had at the base: old dense code
stays until it is changed for another reason, but no change may add to it. The setting is ruff.toml next to this file;
the ruff.toml at the root of the checked repository must equal it (editors and `ruff check` read that copy).
Usage: python3 -I lint_changed.py <base ref>   (in the root of the checkout). RUFF=<path> uses an installed ruff."""
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

VERSION = "0.17.8"
CONFIG = Path(__file__).resolve().parent / "ruff.toml"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def changed(base: str):
    """(path at the base or None, path now) of every added, changed or renamed Python file."""
    parts = git("diff", "--name-status", "-z", "-M", "--diff-filter=AMR", base, "HEAD").split("\0")
    i = 0
    while i < len(parts) - 1:
        status = parts[i]
        old, new = (parts[i + 1], parts[i + 2]) if status.startswith("R") else (parts[i + 1], parts[i + 1])
        i += 3 if status.startswith("R") else 2
        if new.endswith(".py"):
            yield None if status == "A" else old, new


def findings(ruff: str, path: str, source: str) -> list:
    r = subprocess.run([ruff, "check", "--no-cache", "--config", str(CONFIG), "--output-format", "json",
                        "--stdin-filename", path, "-"], input=source, capture_output=True, text=True)
    if r.returncode not in (0, 1):
        raise SystemExit(f"ruff failed on {path}: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout)


def check(ruff: str, base: str) -> int:
    bad = 0
    if not Path("ruff.toml").is_file() or Path("ruff.toml").read_text() != CONFIG.read_text():
        print("::error file=ruff.toml::ruff.toml must equal plugins/guards/checks/ruff.toml of DigitalniHR/system")
        bad += 1
    files = list(changed(base))
    for old, new in files:
        now = findings(ruff, new, git("show", f"HEAD:{new}"))
        before = Counter(f["code"] for f in findings(ruff, old, git("show", f"{base}:{old}"))) if old else Counter()
        for code, count in sorted(Counter(f["code"] for f in now).items()):
            if count > before[code]:
                bad += 1
                print(f"::error file={new}::{code}: {count} findings, {before[code]} at the base")
                for f in now:
                    if f["code"] == code:
                        print(f"  {new}:{f['location']['row']}: {code} {f['message']}")
    print(f"linter: {len(files)} changed Python files, {bad} failures")
    return 1 if bad else 0


def main(base: str) -> int:
    if os.environ.get("RUFF"):
        return check(os.environ["RUFF"], base)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-m", "venv", tmp], check=True)
        pip = [f"{tmp}/bin/pip", "install", "-q", "--disable-pip-version-check"]
        subprocess.run([*pip, f"ruff=={VERSION}"], check=True)
        return check(f"{tmp}/bin/ruff", base)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

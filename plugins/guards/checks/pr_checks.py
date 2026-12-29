"""The one entry of the shared pull request checks, for the test script of every repository (system#1867).

A repository calls this file only, so a new shared check reaches all of them with no change there. Each check runs
and shows its own result, also after a failed one. The second check (risk_check) costs a model run, so it starts only
when all the others passed. trial_start is not here: it needs the services of its repository.
Usage: python3 -I pr_checks.py [base]   (in the root of the checkout; base default HEAD^1, the CI merge commit).
Exit 1: a check failed; the last lines name it.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DIR = Path(__file__).resolve().parent
# (name, takes the base ref)
CHECKS = (("house_rules", False), ("duplicate_rules", False), ("pr_guard", True), ("lint_changed", True))
SECOND = "risk_check"


def run(name: str, path: Path, args: list) -> str:
    print(f"::group::{name}", flush=True)
    code = subprocess.run([sys.executable, "-I", str(path), *args]).returncode
    print("::endgroup::", flush=True)
    if code:
        print(f"::error::shared check failed: {name}", flush=True)
    return "FAIL" if code else "pass"


def second_check(base: str, folder: Path) -> str:
    """In the repository that holds the checks, the version of the base judges: a PR cannot loosen its own check."""
    if not folder.is_relative_to(Path.cwd().resolve()):
        return run(SECOND, folder / f"{SECOND}.py", [base])
    if os.environ.get("RUNNER_OS") == "Linux":
        return "not run (no Claude sign-in on a GitHub server)"
    with tempfile.TemporaryDirectory() as tmp:
        for name in (f"{SECOND}.py", "second_check.md"):
            old = subprocess.run(["git", "show", f"{base}:{(folder / name).relative_to(Path.cwd().resolve())}"],
                                 capture_output=True)
            (Path(tmp) / name).write_bytes(old.stdout if old.returncode == 0 else (folder / name).read_bytes())
        return run(SECOND, Path(tmp) / f"{SECOND}.py", [base])


def main(base: str = "HEAD^1", folder: Path = DIR) -> int:
    results = {name: run(name, folder / f"{name}.py", [base] if with_base else []) for name, with_base in CHECKS}
    failed = "FAIL" in results.values()
    results[SECOND] = "not run (another check failed)" if failed else second_check(base, folder)
    print("shared checks:")
    for name, result in results.items():
        print(f"  {name}: {result}")
    bad = [name for name, result in results.items() if result == "FAIL"]
    if bad:
        print(f"shared checks failed: {', '.join(bad)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))

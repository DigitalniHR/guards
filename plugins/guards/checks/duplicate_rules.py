"""Duplicate rules check, one copy for every repository (studio#246 item 4, studio#597; moved from studio/auditors on 2 Dec 2026).

A rule sentence that stands in two files goes stale in one when the other changes. This check finds the same rule line
(MIN_CHARS or more characters after normalizing) in two or more tracked Markdown files that steer agents (NAMES, PREFIXES).
Fix: keep one copy and link it from the other places. A finding that is no defect (for example a guard that each model
step file must repeat, because each file goes to a model alone) goes into IGNORE_FILE of that repository: the first
KEY_CHARS characters of the normalized rule, one per line; lines that start with # are comments.

Owner: CCO. Thresholds: MIN_CHARS 80 (studio#246: shorter lines are headings and labels; tuned on the first run,
studio#249), MAX_LISTED 40 (the report stays readable), KEY_CHARS 120 (identifies a rule in the ignore list).
Prints a Markdown report whose first line is the summary; exit 1 on a duplicate, so the PR shows a red check.
Usage: python3 -I duplicate_rules.py   (from the root of the git checkout to check)
"""
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

NAMES = ("AGENTS.md", "CLAUDE.md", "REVIEW.md")
PREFIXES = (".agents/skills/", ".claude/agents/", ".claude/commands/", "standards/", "skills/", "agents/", "routines/", "commands/")
SKIP = ("archive/", "legacy/", "vendor/", "node_modules/")
IGNORE_FILE = ".github/duplicate-rules-ignore.txt"
MIN_CHARS = 80
MAX_LISTED = 40
KEY_CHARS = 120
FENCE = re.compile(r"^\s*(```|~~~)")


def is_rule_file(path: str) -> bool:
    """Pure: does this tracked path steer agents?"""
    if any(f"/{s}" in f"/{path}" for s in SKIP):
        return False
    return path.rsplit("/", 1)[-1] in NAMES or path.startswith(PREFIXES)


def rule_files(root: Path) -> list[Path]:
    out = subprocess.run(["git", "ls-files", "*.md"], cwd=root, capture_output=True, text=True, check=True).stdout
    return [root / p for p in out.splitlines() if is_rule_file(p)]


def normalize(line: str) -> str:
    line = re.sub(r"^\s*([-*+]|\d+[.)]|>|\|)\s*", "", line)
    line = re.sub(r"[`*_]", "", line)
    return re.sub(r"\s+", " ", line).strip().lower()


def duplicates(files: list[Path], root: Path) -> list[tuple[str, list[str]]]:
    seen: dict[str, set[str]] = defaultdict(set)
    for f in files:
        in_code = False
        for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            if FENCE.match(line):
                in_code = not in_code
                continue
            if in_code or line.lstrip().startswith(("#", "|---", "---")):
                continue
            n = normalize(line)
            if len(n) >= MIN_CHARS:
                seen[n].add(f.relative_to(root).as_posix())
    return sorted(((n, sorted(fs)) for n, fs in seen.items() if len(fs) > 1), key=lambda x: (-len(x[1]), x[0]))


def ignored(root: Path) -> set[str]:
    f = root / IGNORE_FILE
    if not f.exists():
        return set()
    return {l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}


def report(dups: list[tuple[str, list[str]]]) -> str:
    """Pure: the Markdown report; its first line is the summary."""
    out = [f"Duplicate rules: {len(dups)} duplicate rule lines.\n"]
    if dups:
        out.append("## Duplicate rule lines (keep one copy, link it from the others)")
        out += [f"- {', '.join(f'`{f}`' for f in fs)}: \"{n[:160]}\"" for n, fs in dups[:MAX_LISTED]]
        if len(dups) > MAX_LISTED:
            out.append(f"- ... and {len(dups) - MAX_LISTED} more")
        out.append(f"\nA finding that is no defect: add the first {KEY_CHARS} characters of the rule to `{IGNORE_FILE}`.")
    return "\n".join(out)


def main() -> int:
    root = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip())
    skip = ignored(root)
    dups = [(n, fs) for n, fs in duplicates(rule_files(root), root) if n[:KEY_CHARS].strip() not in skip]
    print(report(dups))
    return 1 if dups else 0


if __name__ == "__main__":
    sys.exit(main())

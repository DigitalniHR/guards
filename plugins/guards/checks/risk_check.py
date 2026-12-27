"""Risk check: a second Claude that did not do the work tries to break a risky pull request before the merge.

One copy for every repository. It runs in the CI of the pull request, so an engineer on the Mac, a cloud thread and
a session of Boss all pass here, and no agent can skip it or write its own pass. Most changes have no risk sign: they
end here at once, with no model call. The weekly review of 24 Dec 2026 read 56 merged changes and found a problem in
10, all after the merge and with green tests.

A change is risky with one hard sign, or with soft signs of SCORE points or more (`signs`):
  hard  delete (data or files), timer, money limit, access, alarm or check cut down, migration
  soft  critical path (.github/risk.json of the repository), test weaker, error may be hidden, retry or limit,
        large, setup

The second Claude reads the diff and the repository, runs nothing and changes nothing (prompt: second_check.md). A
finding with a concrete failure stops the merge, at most STOPS a round. Two ways on: fix it, or, when the finding is
wrong, say why in the message of the last commit, on a line `Second-check-answer: <why>`. From the second round of a
pull request only an open earlier finding or a failure in the new commits can stop it, so the rounds end.
The result is also the commit status `second-check` of the head: the weekly report of the CTO names each risky change
that was merged without a passed one.

Usage: python3 risk_check.py [base]             root of the checkout; in CI the base is HEAD^1
       python3 risk_check.py [base] --signs     only print the signs
Exit 1: a finding stops the merge, or the second Claude could not run.
Sign-in: the Claude subscription of the Mac runner (~/.claude/engineer-token), never an API key.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

SCORE = 7  # 16 % of the changes of 13 to 27 Dec 2026
# this model found the real failure of system#1537 in a blind test, as the larger one did
MODEL, EFFORT = "claude-sonnet-5-6", "medium"
STOPS = 3  # the worst ones; the rest are notes
LIMIT_S, TURNS = 480, 40
DIFF_MAX = 400_000  # characters; a longer diff is cut and the prompt says so
CONFIG = ".github/risk.json"

CODE = (".py", ".js", ".mjs", ".ts", ".tsx", ".php", ".css", ".sh", ".sql", ".html")
SETTINGS = (".json", ".yml", ".yaml", ".toml", ".ini", ".cfg")
SKIP = re.compile(
    r"(^|/)(vendor|node_modules|fixtures|data)/|\.min\.|(^|/)(package-lock\.json|yarn\.lock|poetry\.lock)$"
)
TEST = re.compile(r"(^|/)(tests?|__tests__|spec|evals?)/|\.(test|spec)\.|(^|/)test_|_test\.")
HIDE = re.compile(
    r"except\s*(Exception|BaseException)?\s*(as \w+)?:|catch\s*(\([^)]*\))?\s*\{\s*\}"
    r"|\|\|\s*true\b|continue-on-error:\s*true|contextlib\.suppress|2>/dev/null"
)
RETRY = re.compile(r"\bretr(y|ies)\b|\bbackoff\b|timeout[_\w]*\s*=\s*\d|timeout-minutes:", re.I)
SKIPPED = re.compile(r"@(unittest\.)?skip|pytest\.mark\.(skip|xfail)|\.skip\(|\bxit\(")
ASSERT = re.compile(r"\bassert\w*\b|\bcheck \"|expect\(")
SETUP = re.compile(
    r"(^|/)(requirements[\w.-]*\.txt|package\.json|pyproject\.toml|worker[\w.-]*\.json|railway[\w.-]*\.(json|toml)|Dockerfile|docker-compose\.yml)$|^\.github/workflows/"
)
HARD = {
    "delete": re.compile(
        r"\b(DROP (TABLE|COLUMN|SCHEMA|DATABASE)|TRUNCATE( TABLE)? \w|DELETE FROM)\b"
        r"|shutil\.rmtree\(|wp_delete_(post|term|user|attachment)\("
        r"|\bwp (post|user|term|db) (delete|drop|reset)|-X DELETE|method=.DELETE"
        r"|\brm -rf? (?!\"?\$\{?(RUNNER_TEMP|TMP|tmp))",
        re.I,
    ),
    "timer": re.compile(
        r"^\s*-?\s*\"?(cron|cronSchedule|schedule|StartInterval|StartCalendarInterval)\"?\s*[:=]|wp_schedule_(event|single_event)\(|add_job\(|crontab\b",
        re.I,
    ),
    "money limit": re.compile(
        r"\b\w*(budget|cap|limit|max|price|spend)\w*_?(usd|czk|eur)\b|\b(usd|czk)_?(cap|limit|budget|max)\w*\b|max-budget-usd|\bdaily_budget",
        re.I,
    ),
    "access": re.compile(
        r"^\s*permissions:|^\s*[a-z-]+: write\s*$|--dangerously-skip|bypass_actors|\bGRANT \w|\bREVOKE \w|add_cap\(",
        re.I,
    ),
}
WATCH = re.compile(
    r"(^|/)[^/]*(alarm|alert|audit|check|guard|gate|watch|monitor|registry|verify)[^/]*\.(py|mjs|js|sh|json|php|yml)$|/(alarms?|checks?|guards?|audits?)/",
    re.I,
)
SOFT = {"critical path": 3, "test weaker": 4, "error may be hidden": 3, "retry or limit": 2, "large": 2, "setup": 1}
COMMENT = ("#", "//", "*", "/*", "<!--")


def is_code(path):
    return path.endswith(CODE + SETTINGS) and not SKIP.search(path) and not TEST.search(path)


def signs(lines, critical=()):
    """Pure. lines: [(path, "+" or "-", text)] of the diff -> (hard, soft): sorted names. critical: patterns of the
    repository."""
    live = [
        (p, s, " ".join(t.split()))
        for p, s, t in lines
        if is_code(p) and t.strip() and not t.strip().startswith(COMMENT)
    ]
    hard, soft = set(), set()
    for name, rx in HARD.items():
        new = Counter(t for _, s, t in live if s == "+" and rx.search(t))
        old = Counter(t for _, s, t in live if s == "-" and rx.search(t))
        added, gone = new - old, old - new  # a moved line is no change
        # a new limit in new code is good; a limit that changed or went away is the risk
        if gone if name == "money limit" else (added or gone) if name in ("access", "timer") else added:
            hard.add(name)
    watch = Counter(s for p, s, _ in live if WATCH.search(p))
    if watch["-"] >= 10 and watch["-"] >= watch["+"]:
        hard.add("alarm or check cut down")
    if any("migrations/" in p and s == "+" for p, s, _ in live):
        hard.add("migration")
    n = lambda rx, sign, want: sum(1 for p, s, t in lines if s == sign and want(p) and rx.search(t))  # noqa: E731
    test = lambda p: bool(TEST.search(p))  # noqa: E731
    if any(re.search(c, p) for p, _, _ in live for c in critical):
        soft.add("critical path")
    if n(ASSERT, "-", test) > n(ASSERT, "+", test) or n(SKIPPED, "+", test) > n(SKIPPED, "-", test):
        soft.add("test weaker")
    if n(HIDE, "+", is_code) > n(HIDE, "-", is_code):
        soft.add("error may be hidden")
    if n(RETRY, "+", is_code) and n(RETRY, "+", is_code) >= n(RETRY, "-", is_code):
        soft.add("retry or limit")
    size = Counter(s for p, s, _ in live if p.endswith(CODE))
    if abs(size["+"] - size["-"]) >= 1000:
        soft.add("large")
    if any(SETUP.search(p) for p, _, _ in lines):
        soft.add("setup")
    return sorted(hard), sorted(soft)


def risky(hard, soft):
    return bool(hard) or sum(SOFT[s] for s in soft) >= SCORE


def git(*args):
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", *args], capture_output=True, text=True, errors="replace", check=True
    ).stdout


def parse(diff):
    """[(path, sign, text)] of a `git diff -U0`."""
    out, path, header = [], "", False
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            header = True
        elif header and line.startswith(("--- a/", "+++ b/")):
            path = line[6:].rstrip("\t")
        elif line.startswith("@@"):
            header = False
        elif not header and line[:1] in ("+", "-"):
            out.append((path, line[0], line[1:2000]))
    return out


def critical_of(text):
    return json.loads(text).get("critical", []) if text else []


def earlier(pr):
    """(findings that stopped the last round, file of the diff they were about) of this pull request on this runner."""
    number, repo = pr.get("number"), os.environ.get("GITHUB_REPOSITORY", "").replace("/", "-")
    return (CACHE / f"{repo}-{number}.json", CACHE / f"{repo}-{number}.diff") if number and repo else (None, None)


def judge(ask, diff, found, pr, reply):
    """The answer of the second Claude to this diff; it knows its own last round."""
    last, last_diff = earlier(pr)
    stops, before = [], "This is the first round."
    if last and last.exists() and last_diff.exists():
        stops = json.loads(last.read_text(encoding="utf-8"))
        before = (
            f"You judged an earlier state of this pull request ({last_diff}). "
            f"These findings stopped it: {json.dumps(stops)}. "
            "Now `blocks` is true only for one of them that is still open, or "
            "for a failure in lines that changed since then. All else is a note."
        )
    with tempfile.TemporaryDirectory() as tmp:
        now = Path(tmp, "change.diff")
        now.write_text(diff[:DIFF_MAX], encoding="utf-8")
        old = Path(tmp, "earlier.diff")
        if stops:
            old.write_text(last_diff.read_text(encoding="utf-8"), encoding="utf-8")
            before = before.replace(str(last_diff), str(old))
        answer = ask(
            PROMPT.read_text(encoding="utf-8").format(
                signs=found,
                diff=now,
                cut="The diff is cut at its end: say so in not_checked." if len(diff) > DIFF_MAX else "",
                before=before,
                title=pr.get("title") or "",
                body=(pr.get("body") or "")[:8000],
                reply=reply or "none",
            ),
            tmp,
        )
    for f in [f for f in answer["findings"] if f["blocks"]][STOPS:]:
        f["blocks"] = False
    if last:
        CACHE.mkdir(parents=True, exist_ok=True)
        last.write_text(json.dumps([f for f in answer["findings"] if f["blocks"]]), encoding="utf-8")
        last_diff.write_text(diff[:DIFF_MAX], encoding="utf-8")
    return answer


def fingerprint(diff, extra=""):
    """The same change after an update from main has the same fingerprint: no second model run for it. The lines around
    the change count (a delete that moved behind a guard is a new change), the line numbers do not."""
    body = [x for x in diff.split("\n") if not x.startswith(("index ", "@@ "))]
    return hashlib.sha256(
        json.dumps([body, extra, MODEL, PROMPT.read_text(encoding="utf-8")]).encode()
    ).hexdigest()[:24]


PROMPT = Path(__file__).with_name("second_check.md")
CACHE = Path.home() / ".cache" / "second-check"
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["findings", "hardest_to_undo", "not_checked"],
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["blocks", "where", "failure", "fix"],
                "properties": {
                    "blocks": {"type": "boolean"},
                    "where": {"type": "string"},
                    "failure": {"type": "string"},
                    "fix": {"type": "string"},
                },
            },
        },
        "hardest_to_undo": {"type": "string"},
        "not_checked": {"type": "string"},
    },
}


def ask(prompt, folder, call=subprocess.run):
    """The answer of the second Claude, or RuntimeError. It may read the checkout and the diff file, nothing else."""
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "GH_TOKEN", "GITHUB_TOKEN")}
    token = Path.home() / ".claude" / "engineer-token"
    if not env.get("CLAUDE_CODE_OAUTH_TOKEN") and token.exists() and token.stat().st_mode & 0o777 == 0o600:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = "".join(token.read_text().split())
    own = Path.home() / ".local" / "bin" / "claude"
    cmd = [
        str(own) if own.exists() else "claude",
        "-p",
        "--model",
        MODEL,
        "--effort",
        EFFORT,
        "--max-turns",
        str(TURNS),
        "--tools",
        "Read,Grep,Glob",
        "--add-dir",
        str(folder),
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers":{}}',
        "--disable-slash-commands",
        "--no-session-persistence",
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(SCHEMA),
    ]
    try:
        r = call(cmd, input=prompt, capture_output=True, text=True, timeout=LIMIT_S, env=env)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise RuntimeError(type(err).__name__) from None
    try:
        out = json.loads(r.stdout)
        answer = out.get("structured_output")
        if out.get("is_error") or not isinstance(answer, dict):
            raise ValueError(str(out.get("result") or out.get("subtype"))[:200])
        return answer
    except ValueError as err:
        raise RuntimeError(f"exit {r.returncode}: {str(err)[:200]} {r.stderr.strip()[-200:]}") from None


def status(state, text):
    """The commit status `second-check` on the head of the PR. Without a token or a right the check itself still
    counts."""
    head, repo = event().get("pull_request", {}).get("head", {}).get("sha"), os.environ.get("GITHUB_REPOSITORY")
    if not head or not repo:
        return
    r = subprocess.run(
        [
            "gh",
            "api",
            "-X",
            "POST",
            f"repos/{repo}/statuses/{head}",
            "-f",
            f"state={state}",
            "-f",
            "context=second-check",
            "-f",
            f"description={text[:130]}",
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode:
        print(f"::warning::status second-check not written: {r.stderr.strip()[:160]}")


def event():
    f = os.environ.get("GITHUB_EVENT_PATH")
    return json.loads(Path(f).read_text(encoding="utf-8")) if f and Path(f).exists() else {}


def main(argv, ask=ask):
    base = next((a for a in argv if not a.startswith("--")), "origin/main")
    lines = parse(git("diff", "--no-color", "--no-ext-diff", "-M", "-U0", f"{base}...HEAD"))
    try:  # the list of main counts: a PR cannot take its own file off it
        config = git("show", f"{base}:{CONFIG}")
    except subprocess.CalledProcessError:
        config = ""
    hard, soft = signs(lines, critical_of(config))
    found = ", ".join(hard + soft) or "none"
    if "--signs" in argv or not risky(hard, soft):
        print(f"risk check: signs: {found}; {'risky' if risky(hard, soft) else 'no second check needed'}")
        return 0
    pr = event().get("pull_request", {})
    try:
        last = git(
            "log", "-1", "--format=%B", "HEAD^2"
        )  # CI checks the merge commit; its second parent is the head of the PR
    except subprocess.CalledProcessError:
        last = git("log", "-1", "--format=%B")
    reply = " ".join(re.findall(r"^Second-check-answer:\s*(.+)$", last, re.M))
    diff = git("diff", "--no-color", "--no-ext-diff", "-M", f"{base}...HEAD")
    kept = CACHE / f"{fingerprint(diff, reply)}.json"
    try:
        if kept.exists():
            answer = json.loads(kept.read_text(encoding="utf-8"))
            print("risk check: this change was judged before, the result stands")
        else:
            answer = judge(ask, diff, found, pr, reply)
            CACHE.mkdir(parents=True, exist_ok=True)
            kept.write_text(json.dumps(answer), encoding="utf-8")
            for old in CACHE.glob("*"):
                if old.stat().st_mtime < time.time() - 30 * 86400:
                    old.unlink()
    except RuntimeError as err:
        print(
            f"::error title=Second check::The second Claude could not run ({err}). Risk signs: {found}. "
            f"Run the failed job again; the merge waits."
        )
        status("error", f"could not run; signs: {found}")
        return 1
    stop = [f for f in answer["findings"] if f["blocks"]]
    print(
        f"risk check: signs: {found}\nhardest to undo: {answer['hardest_to_undo']}\n"
        f"not checked: {answer['not_checked']}"
    )
    for f in answer["findings"]:
        print(
            f"{'STOPS THE MERGE' if f['blocks'] else 'note'}: {f['where']}\n"
            f"  failure: {f['failure']}\n  fix: {f['fix']}"
        )
    if stop:
        print(
            "::error title=Second check::A second Claude found a way this change fails (above). "
            "Fix it and push. When the finding is wrong, "
            "say why in the message of the last commit, on a line `Second-check-answer: <why>`, and push."
        )
    status(
        "failure" if stop else "success",
        f"{len(stop)} stop, {len(answer['findings']) - len(stop)} notes; signs: {found}",
    )
    return 1 if stop else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

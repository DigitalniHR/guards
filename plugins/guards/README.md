# guards

The guards of the DigitalniHR system for Claude Code: blocked destructive commands and patterns (`forbidden-commands`, `forbidden-patterns`), a permission gate, an output guard (`output-guard`: a whole read of a file over 15,000 characters, and a long command run a third time, are blocked; a blocked command sent again gets a stop message; system#1067), a mail guard (`mail-guard`: no browser tool opens a mail, calendar or contacts web app, because Chrome has the sign-ins of Boss; system#1129), a publish guard (`publish-guard`: a post goes live on our webs only through the publish gate of studio, `wordpress-publish/gate.py`; a WordPress publish by API, wp-cli, SQL, a connector, a script or a browser click is blocked), a send guard (`send-guard`: on the Mac a person says yes before a connector sends an e-mail or a message or publishes a post; a run with no person is refused; a message between Claude sessions passes), a push lint (`push-lint`: a `git push` that adds a linter finding stops before it goes out, with the check `checks/lint_changed.py` of the pull request; system#1929), an event log, a claim guard (one engineer per issue: it keeps the engineer lock on Status In progress) and `refresh`. One set for the Mac and for every cloud session. One entry for the pull request checks of the CI of every repository: `checks/pr_checks.py <base>` (checkout with `fetch-depth: 2`, base `HEAD^1`). A repository calls only this file, run from this public copy with `rm -rf "$RUNNER_TEMP/guards" && git clone -q --depth 1 https://github.com/DigitalniHR/guards "$RUNNER_TEMP/guards" && python3 -I "$RUNNER_TEMP/guards/plugins/guards/checks/pr_checks.py" HEAD^1`. It runs these checks, shows the result of each and names the failed one; a new shared check is added there, not in a repository:

- `checks/house_rules.py`: the code rules.
- `checks/duplicate_rules.py`: the same rule sentence in two agent files fails; findings that are no defect go into `.github/duplicate-rules-ignore.txt` of that repository.
- `checks/pr_guard.py <base>`: a deleted, skipped or switched-off test (unless the code it tests is deleted too), an added `.env` file or private key fails.
- `checks/lint_changed.py <base>` with `checks/ruff.toml`: a changed Python file must not gain a finding (unused import or variable, long line); a new function has complexity 15 or less and an old one over 15 does not rise, counted by lizard over the same languages and files as the Code base report: Python, JavaScript, TypeScript and PHP, no tests and no built or foreign code (system#1836, system#1900). The repository holds an equal `ruff.toml` at its root (system#1681).
- `checks/risk_check.py <base>` (below), only when the four above passed.

Two checks of a real run, for the CI of every repository:

| Check | What it does | When it stops the merge |
|---|---|---|
| `checks/risk_check.py <base>` with `checks/second_check.md` | A second Claude that did not do the work reads a risky change (about one in six) and tries to break it. Risk signs: the head of the script; the critical files of a repository: its `.github/risk.json`, key `critical`. Runs on the Mac runner with the Claude subscription | A concrete failure, at most 3 a round. Fix it, or write `Second-check-answer: <why it is wrong>` in the last commit message |
| `checks/trial_start.py <name> <port> -- <command>` | Starts a web service for real on a test database, calls its pages and lists its MCP tools | The service does not start, or a page answers 500 |


This public repository is a read-only copy of `plugins/guards` of the private system repository, pushed by its workflow `Guards sync`. Do not edit it here.

Install into a settings file:

    node plugins/guards/install.mjs ~/.claude/settings.json

Cloud: the setup script of every environment clones this repository to /opt/guards and runs the same line; if the clone fails it installs one hook that blocks every tool ("guards missing"), so a session never runs without guards.
The installer also sets `claudeMdExcludes` (`excludes.mjs`): when `~/.claude/CLAUDE.md` is a symlink to a checkout (the Mac), the copies of that file in the worktrees of the same repository do not load again. With no symlink (the cloud) it sets no pattern.
It caps `autoCompactWindow` at 200,000 tokens, and sets `env.CLAUDE_CODE_SUBAGENT_MODEL` to `sonnet` when the settings have none (or `inherit`); the cloud ignores this variable from settings.
The hook `refresh.mjs` pulls and reinstalls at every session start.

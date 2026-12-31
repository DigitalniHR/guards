// PreToolUse hook for Bash (system#1929): a `git push` with a new lint or complexity finding stops here, not minutes later in
// the pull request checks (18 of 24 red runs on 31 Dec 2026). It runs the check of the pull request, checks/lint_changed.py,
// on the commit that goes out; the rules and the numbers live only there. In `git commit … && git push` the commit does not
// exist yet, so the files of the folder are checked as they are now.
// Exit 2 blocks, only on a finding. A missing tool, no network, no base or a slow run never stops a push: CI still checks.
import fs, { readFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { commandText } from './forbidden-patterns.mjs';

const CHECKS = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'checks');
const ARG = String.raw`(?:"[^"]*"|'[^']*'|(?:\\\s|[^\s;&|])+)`;
const PUSH = new RegExp(String.raw`\bgit((?:\s+-[Cc]\s+${ARG})*)\s+push\b([^\n;&|]*)`);
const plain = (s) => s.replace(/^(["'])(.*)\1$/, '$2').replace(/\\ /g, ' ')
  .replace(/^~(?=\/|$)/, os.homedir()).replace(/\$\{?HOME\}?/g, os.homedir());

// {dir, ref, commits} of the push in a command, or null: the folder it runs in, the branch it names, a commit before it.
export function pushOf(command, cwd) {
  const m = PUSH.exec(command);
  if (!m || /\s(--delete|-d|--tags|--dry-run|-n)\b/.test(m[2])) return null;
  const before = command.slice(0, m.index);
  let dir = cwd;
  for (const cd of before.matchAll(new RegExp(String.raw`(?:^|[;&|(\n])\s*cd\s+(${ARG})`, 'g'))) dir = path.resolve(dir, plain(cd[1]));
  for (const c of m[1].matchAll(new RegExp(String.raw`-C\s+(${ARG})`, 'g'))) dir = path.resolve(dir, plain(c[1]));
  const names = m[2].replace(/\d*>.*/, '').trim().split(/\s+/).filter((x) => x && !x.startsWith('-')).map(plain);
  const ref = (names[1] || '').replace(/^\+/, '').split(':');
  if (ref.length > 1 && !ref[0]) return null;   // `git push origin :branch` deletes
  return { dir, ref: ref[0], commits: /\bgit\b[^\n;&|]*\scommit\b/.test(before) };
}

function git(dir, args, env = {}) {
  const r = spawnSync('git', ['-C', dir, ...args], { encoding: 'utf8', env: { ...process.env, ...env } });
  return r.status === 0 ? r.stdout.trim() : null;
}

// The files of the folder as a commit that no branch holds; the index and the branch of the agent stay as they are.
function snapshot(dir) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'push-lint-'));
  try {
    const env = { GIT_INDEX_FILE: path.join(tmp, 'index') };
    if (git(dir, ['read-tree', 'HEAD'], env) === null || git(dir, ['add', '-A'], env) === null) return null;
    const tree = git(dir, ['write-tree'], env);
    const who = ['-c', 'user.name=push-lint', '-c', 'user.email=push-lint@localhost'];
    return tree && git(dir, [...who, 'commit-tree', tree, '-p', 'HEAD', '-m', 'push-lint']);
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
}

// The findings that the push adds, or '' when it may go.
export function findings(push) {
  const root = git(push.dir, ['rev-parse', '--show-toplevel']);
  if (!root) return '';
  const own = path.join(root, 'ruff.toml');   // a repository with another setting is not checked here
  if (!fs.existsSync(own) || readFileSync(own, 'utf8') !== readFileSync(path.join(CHECKS, 'ruff.toml'), 'utf8')) return '';
  const named = push.ref && push.ref !== 'HEAD' && push.ref !== git(root, ['branch', '--show-current']);
  const head = named ? git(root, ['rev-parse', '--verify', '-q', `${push.ref}^{commit}`]) : push.commits ? snapshot(root) : 'HEAD';
  const base = head && git(root, ['merge-base', 'origin/main', head]);
  if (!base || !git(root, ['diff', '--name-only', base, head, '--',
    '*.py', '*.js', '*.mjs', '*.ts', '*.tsx', '*.php'])) return '';
  const python = ['python3.12', 'python3'].find((p) => spawnSync(p, ['--version']).status === 0);
  if (!python) return '';
  const cache = process.env.LINT_TOOLS || path.join(os.homedir(), '.cache', 'guards-lint');
  const r = spawnSync(python, ['-I', path.join(CHECKS, 'lint_changed.py'), base, head],
    { cwd: root, encoding: 'utf8', timeout: 60000, env: { ...process.env, LINT_TOOLS: cache } });
  return r.status === 1 && /^linter: .* [1-9]\d* failures$/m.test(r.stdout) ? r.stdout.trim() : '';
}

try {
  const input = JSON.parse(readFileSync(0, 'utf8') || '{}');
  const push = input.tool_name === 'Bash' && pushOf(commandText(String(input.tool_input?.command || '')), input.cwd || process.cwd());
  const found = push ? findings(push) : '';
  if (found) {
    console.error(`Push stopped: the pull request check would be red (plugins/guards/checks/lint_changed.py).\n${found.slice(0, 4000)}\n`
      + 'Fix these, commit and push again. A file that is not yours to commit: run git commit and git push as two commands.');
    process.exit(2);
  }
} catch { /* the check in the pull request still runs */ }
process.exit(0);

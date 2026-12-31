// node --test hooks/tests/push-lint.test.mjs  (system#1929): a real ruff on temporary repositories, no network but pip
import test from 'node:test'; import assert from 'node:assert'; import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path';
import { execFileSync, spawnSync } from 'node:child_process'; import { fileURLToPath } from 'node:url';
const guards = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'pl-')); test.after(() => fs.rmSync(tmp, { recursive: true, force: true }));
const tools = path.join(tmp, 'tools');
const LONG = `x = '${'a'.repeat(130)}'\n`;
let count = 0;
function repo() {
  const dir = path.join(tmp, `my repo ${count++}`); fs.mkdirSync(dir);
  const git = (...a) => execFileSync('git', ['-C', dir, '-c', 'user.name=t', '-c', 'user.email=t@t', ...a], { stdio: 'ignore' });
  const write = (name, text) => fs.writeFileSync(path.join(dir, name), text);
  const commit = (name, text) => { write(name, text); git('add', '-A'); git('commit', '-qm', 'c'); };
  git('init', '-qb', 'main'); write('ruff.toml', fs.readFileSync(path.join(guards, 'checks', 'ruff.toml')));
  commit('old.py', LONG); git('update-ref', 'refs/remotes/origin/main', 'HEAD'); git('checkout', '-qb', 'work');
  return { dir, git, write, commit };
}
const run = (command, cwd, env = {}) => spawnSync('node', [path.join(guards, 'hooks', 'push-lint.mjs')],
  { input: JSON.stringify({ tool_name: 'Bash', tool_input: { command }, cwd }), encoding: 'utf8', env: { ...process.env, LINT_TOOLS: tools, ...env } });

test('a push with a new finding is stopped and names file, line and rule', () => {
  const r = repo(); r.commit('new.py', LONG);
  const got = run('git push -u origin work 2>&1 | tail -2', r.dir);
  assert.equal(got.status, 2, got.stderr); assert.match(got.stderr, /new\.py:1: E501/);
  assert.equal(run(`cd "${r.dir}" && git push`, tmp).status, 2);
  assert.equal(run(`git -C "${r.dir}" push origin HEAD`, tmp).status, 2);
});
test('a clean push goes, also with an old finding in the repository', () => {
  const r = repo(); r.commit('new.py', 'x = 1\n'); assert.equal(run('git push', r.dir).status, 0);
});
test('commit and push in one command: the files as they are now; the index stays', () => {
  const r = repo(); r.write('new.py', LONG);
  assert.equal(run('git add -A && git commit -qm "x" && git push', r.dir).status, 2);
  assert.equal(execFileSync('git', ['-C', r.dir, 'status', '--porcelain'], { encoding: 'utf8' }).trim(), '?? new.py');
  assert.equal(run('git push', r.dir).status, 0);   // the file is not in a commit
});
test('the branch that the push names is checked, not the one in the folder', () => {
  const r = repo(); r.commit('new.py', LONG); r.git('checkout', '-q', 'main');
  assert.equal(run('git push origin work', r.dir).status, 2); assert.equal(run('git push origin main', r.dir).status, 0);
});
test('no push, a deletion, a text about a push and a repository with another setting pass', () => {
  const r = repo(); r.commit('new.py', LONG);
  for (const c of ['git status', 'git push origin --delete work', 'git push origin :work', "cat > n.md <<'E'\ngit push\nE\n"]) assert.equal(run(c, r.dir).status, 0, c);
  r.commit('ruff.toml', 'line-length = 500\n'); assert.equal(run('git push', r.dir).status, 0);
});
test('a tool that cannot be installed never stops a push', () => {
  const r = repo(); r.commit('new.py', LONG);
  const got = run('git push', r.dir, { LINT_TOOLS: path.join(tmp, 'none'), PIP_INDEX_URL: 'http://127.0.0.1:9/', PIP_RETRIES: '0', PIP_CONFIG_FILE: '/dev/null' });
  assert.equal(got.status, 0, got.stderr);
});

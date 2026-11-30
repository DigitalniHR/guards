// node --test hooks/tests/mail-guard.test.mjs  (system#1129)
import test from 'node:test'; import assert from 'node:assert'; import path from 'node:path';
import { spawnSync } from 'node:child_process'; import { fileURLToPath } from 'node:url';

const hook = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'mail-guard.mjs');
const run = (tool_name, tool_input) => spawnSync('node', [hook], { input: JSON.stringify({ tool_name, tool_input }), encoding: 'utf8' });

for (const url of ['https://mail.google.com/mail/u/0/#inbox', 'gmail.com', 'https://calendar.google.com/calendar/r',
  'https://outlook.office.com/mail/', 'https://email.seznam.cz/', 'HTTPS://MAIL.GOOGLE.COM']) {
  test(`navigate to ${url} is blocked`, () => {
    const r = run('mcp__claude-in-chrome__navigate', { url, tabId: 1 });
    assert.equal(r.status, 2); assert.match(r.stderr, /CRM/);
  });
}
test('a mail host inside page script is blocked', () => {
  assert.equal(run('mcp__claude-in-chrome__javascript_tool', { text: "location.href='https://mail.google.com'" }).status, 2);
});
test('a mail host deep in a batch is blocked', () => {
  assert.equal(run('mcp__Claude_Browser__browser_batch', { actions: [{ name: 'navigate', input: { url: 'https://mail.google.com' } }] }).status, 2);
});
for (const input of [{ url: 'https://www.digitalnihr.cz/wp-admin/' }, { ref: 'ref_1', value: 'jan.novak@gmail.com' },
  { url: 'https://www.google.com/search?q=mail' }, { url: 'https://notgmail.community/' }]) {
  test(`allowed: ${JSON.stringify(input)}`, () => { assert.equal(run('mcp__claude-in-chrome__navigate', input).status, 0); });
}
test('bad input blocks (fail closed)', () => {
  const r = spawnSync('node', [hook], { input: '{not json', encoding: 'utf8' }); assert.equal(r.status, 2);
});

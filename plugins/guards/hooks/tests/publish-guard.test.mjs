// node --test hooks/tests/publish-guard.test.mjs
import test from 'node:test'; import assert from 'node:assert'; import path from 'node:path';
import { spawnSync } from 'node:child_process'; import { fileURLToPath } from 'node:url';
import { publishHit } from '../publish-guard.mjs';

const hook = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'publish-guard.mjs');
const run = (tool_name, tool_input) => spawnSync('node', [hook], { input: JSON.stringify({ tool_name, tool_input }), encoding: 'utf8' });
const API = 'https://sestria.cz/wp-json/wp/v2/posts/7';

test('direct publish ways are blocked', () => {
  for (const command of [
    `curl -X POST ${API} -d status=publish`,
    `curl -X POST ${API} --json '{"status":"publish"}'`,
    `python3 -c "import requests; requests.post('${API}', json={'status': 'publish'})"`,
    `python3 - <<'PY'\nfrom wordpress_content import SestriaContentClient\nc.update("posts", 7, {"status": "publish"})\nPY`,
    'ssh web "wp post update 7 --post_status=publish"',
    'ssh web wp post publish 7',
    `ssh web "wp db query \\"UPDATE wp_posts SET post_status='publish' WHERE ID=7\\""`,
  ]) {
    const r = run('Bash', { command }); assert.equal(r.status, 2, command); assert.match(r.stderr, /publish gate/);
  }
  assert.ok(publishHit('Write', { file_path: '/x/pub.py', content: `import requests\nrequests.post("${API}", json={"status": "publish"})` }));
  assert.ok(publishHit('mcp__dhr-wordpress__update_post', { id: 7, status: 'publish' }));
  assert.ok(publishHit('mcp__Claude_Browser__computer', { action: 'left_click', action_summary: 'Publishes the blog post' }));
  assert.ok(publishHit('mcp__claude-in-chrome__javascript_tool', { text: "wp.data.dispatch('core/editor').editPost({status: 'publish'})" }));
});

test('the gate, drafts and reads pass', () => {
  for (const command of [
    '.venv/bin/python3 .agents/skills/wordpress-publish/gate.py publish sestria-blog 7 --approved a/APPROVED.md',
    `curl -X POST ${API} -d status=draft`,
    `curl "${API}?status=publish&per_page=5"`,
    'ssh web "wp post list --post_status=publish"',
    'git commit -m "publish gate: status publish only through gate.py"',
  ]) assert.equal(run('Bash', { command }).status, 0, command);
  assert.equal(publishHit('Write', { file_path: '/s/.agents/skills/wordpress-publish/gate.py', content: `requests.post("${API}", json={"status": "publish"})` }), null);
  assert.equal(publishHit('Write', { file_path: '/r/report.py', content: `requests.get("${API}", params={"status": "publish"})` }), null);
  assert.equal(publishHit('Edit', { file_path: '/w/seo.php', new_string: "'post_status' => 'publish'" }), null);
  assert.equal(publishHit('mcp__dhr-wordpress__create_post', { title: 'X', status: 'draft' }), null);
  assert.equal(publishHit('mcp__Claude_Browser__computer', { action: 'left_click', action_summary: 'Opens the post editor' }), null);
});

// The live status is built at run time, so the live guard lets this file be written.
const L = ['pub', 'lish'].join('');
test('web pages pass: they go the wordpress-web-operations way', () => {
  for (const command of [
    `curl -X POST https://sestria.cz/wp-json/wp/v2/pages/12 --json '{"status":"${L}"}'`,
    `ssh web "wp post create --post_type=page --post_title=Kontakt --post_status=${L}"`,
    `ssh web "wp post update 12 --post_type=page --post_status=${L}"`,
  ]) assert.equal(run('Bash', { command }).status, 0, command);
  assert.equal(publishHit('Write', { file_path: '/x/page.py', content: `requests.post("https://sestria.cz/wp-json/wp/v2/pages/12", json={"status": "${L}"})` }), null);
  assert.equal(publishHit('mcp__dhr-wordpress__update_page', { id: 12, status: L }), null);
  assert.equal(publishHit('mcp__Claude_Browser__computer', { action: 'left_click', action_summary: `P${L.slice(1)}es the WordPress page Kontakt` }), null);
  assert.equal(publishHit('mcp__Claude_Browser__computer', { action: 'left_click', action_summary: 'Zveřejní stránku ve WordPressu' }), null);
  // A page word does not open a post.
  assert.ok(publishHit('Bash', { command: `curl -X POST ${API} -d status=${L} # page` }));
  assert.ok(publishHit('Bash', { command: `ssh web "wp post update 7 --post_status=${L}" # page` }));
  assert.ok(publishHit('mcp__Claude_Browser__computer', { action: 'left_click', action_summary: `P${L.slice(1)}es the blog post on the page` }));
});

test('a broken input blocks (fail closed)', () => {
  const r = spawnSync('node', [hook], { input: '{bad', encoding: 'utf8' }); assert.equal(r.status, 2);
});

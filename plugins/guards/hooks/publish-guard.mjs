// PreToolUse hook: a post goes live on our webs (Sestria blog, DHR blog) only through the publish gate of studio
// (.agents/skills/wordpress-publish/gate.py; Boss, 2 Dec 2026). It blocks (exit 2) a tool call that sets
// a WordPress post live by another way: a REST call or a WordPress client in Bash, wp-cli or SQL over SSH, a script
// written with Write or Edit, a WordPress connector call, a Publish click in the browser. Any error blocks (fail closed).
// The gate itself passes: its command line holds no status change, and its own files are exempt.
import { readFileSync } from 'node:fs';

const LIVE = String.raw`(?:publish|future)`;
// A WordPress write target in the same text.
const WP = /wp-json|wp\/v2|rest_route=|SestriaContentClient|wordpress_content|xmlrpc\.php|wp\.editPost|wp\.newPost/i;
// A status set to live: JSON or a dict ("status": "publish"), a keyword argument (status="publish"),
// a form field (-d status=publish, -F status=publish, --data-urlencode status=publish). A read (?status=publish) passes.
const SET = new RegExp([
  String.raw`["']status["']\s*[:=]\s*["']${LIVE}\b`,
  String.raw`\bstatus\s*=\s*["']${LIVE}["']`,
  String.raw`(?:\s-d|\s-F|--data(?:-\w+)?|--form(?:-string)?)[\s=]+["']?(?:[^\s"']*&)?status=${LIVE}\b`,
].join('|'), 'i');
// wp-cli and SQL: create or update with a live status, or `wp post publish`.
const CLI = new RegExp([
  String.raw`\bwp\s+post\s+(?:create|update)\b[^\n;&|]*--post_status=["']?${LIVE}\b`,
  String.raw`\bwp\s+post\s+publish\b`,
  String.raw`\bUPDATE\b[^\n;]*\bpost_status\s*=\s*["']${LIVE}["']`,
  String.raw`\bwp_publish_post\b`,
  String.raw`\bwp_(?:update|insert)_post\b[^\n;]*["']post_status["']\s*=>\s*["']${LIVE}["']`,
].join('|'), 'i');
// The browser: a click or a script that publishes a post.
const CLICK = /\b(?:publish(?:es|ing)?|publikov\w*|zveřejn\w*)\b/i;
const POSTISH = /\b(?:post|article|blog|wordpress|wp|článek|článku|příspěv\w*)\b/i;

// A write call near the live status (a file may read published posts with "status": "publish" as a GET filter).
const WRITE = /requests\.(?:post|put|patch)\b|\.(?:post|put|patch|update|create)\(|method\s*[=:]\s*["'](?:POST|PUT|PATCH)|-X\s*(?:POST|PUT|PATCH)|--request\s+(?:POST|PUT|PATCH)|fetch\(/i;
const writesLive = (c) => {
  const re = new RegExp(SET.source, 'gi'); let m;
  while ((m = re.exec(c))) if (WRITE.test(c.slice(Math.max(0, m.index - 400), m.index + 400))) return true;
  return false;
};
// Web pages are not blog posts: a page change goes the wordpress-web-operations way, and the server lock is for posts only.
// A call that targets pages by its API path or post type, and no blog post, passes. The browser takes the words.
const PAGE_API = /wp\/v2\/pages|post_type["']?\s*(?:=>|[:=])\s*["']?page\b|["']type["']\s*:\s*["']page["']/i;
const POST_API = /wp\/v2\/posts|["']posts["']|post_type["']?\s*(?:=>|[:=])\s*["']?post\b|["']type["']\s*:\s*["']post["']/i;
const pageCall = (c) => PAGE_API.test(c) && !POST_API.test(c);
const PAGE_WORD = /\b(?:page|pages|stránk\w*)\b/i;
const POST_WORD = /\b(?:post|posts|article|blog|článek|článku|příspěv\w*)\b/i;
const text = (v) => (typeof v === 'string' ? v : JSON.stringify(v ?? ''));

export function publishHit(tool, input = {}) {
  if (tool === 'Bash' || tool === 'Monitor') {
    const c = String(input.command || '');
    if (pageCall(c)) return null;
    if (CLI.test(c)) return 'wp-cli or SQL sets a post live';
    if (WP.test(c) && SET.test(c)) return 'a WordPress API call sets a post live';
    return null;
  }
  if (tool === 'Write' || tool === 'Edit' || tool === 'MultiEdit') {
    // The gate's own files, and server code (PHP, HTML) that only reads published posts, pass.
    if (/skills\/wordpress-publish\/|\.(?:php|html?)$/.test(String(input.file_path || ''))) return null;
    const c = text(input.content ?? input.new_string ?? input.edits);
    if (pageCall(c)) return null;
    if (CLI.test(c)) return 'a file with a wp-cli or SQL publish';
    if (WP.test(c) && writesLive(c)) return 'a script that sets a WordPress post live';
    return null;
  }
  if (/wordpress/i.test(tool)) return /page/i.test(tool) || pageCall(text(input)) ? null : SET.test(text(input)) || CLI.test(text(input)) ? 'a WordPress connector sets a post live' : null;
  if (/^mcp__(?:claude-in-chrome|Claude_Browser|remote-devices__Claude_Browser)__/.test(tool)) {
    const words = [input.action_summary, input.text, input.query].filter(Boolean).join(' ');
    if (CLICK.test(words) && POSTISH.test(words) && !(PAGE_WORD.test(words) && !POST_WORD.test(words))) return 'a Publish click on a post in the browser';
    const code = String(input.text || '');
    if (/javascript_tool$/.test(tool) && (SET.test(code) || /editPost\(\s*\{[^}]*status/i.test(code))) return 'a page script sets a post live';
    return null;
  }
  return null;
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].split('/').pop())) {
  try {
    const input = JSON.parse(readFileSync(0, 'utf8') || '{}');
    const hit = publishHit(String(input.tool_name || ''), input.tool_input || {});
    if (hit) {
      console.error(`Blocked by Boss policy: ${hit}. A post goes live only through the publish gate: `
        + 'the studio skill wordpress-publish (.agents/skills/wordpress-publish/SKILL.md). Do not retry another way.');
      process.exit(2);
    }
  } catch (e) {
    console.error(`Blocked: publish-guard hook error (${e.message}).`);
    process.exit(2);
  }
}

// PreToolUse hook for Read and Bash (system#1067): two sources of wasted context.
// 1. Read of a whole file over 15,000 characters (no offset, no limit): blocked; read a part or search it.
// 2. A long command (over 300 characters, for example a heredoc script) that one session runs a third time: blocked;
//    keep the first result or put the script in a file.
// Exit 2 blocks. A failure of the hook itself never stops a session (it only saves tokens, it is no safety guard).
import fs, { readFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash } from 'node:crypto';

export const MAX_CHARS = 15000;
const BINARY = /\.(png|jpe?g|gif|webp|pdf|ipynb)$/i;

try {
  const input = JSON.parse(readFileSync(0, 'utf8') || '{}');
  const tool = input.tool_name || '';
  const ti = input.tool_input || {};
  if (tool === 'Read' && ti.file_path && ti.offset == null && ti.limit == null && !ti.pages && !BINARY.test(ti.file_path)) {
    const size = fs.statSync(ti.file_path).size;
    if (size > MAX_CHARS) {
      console.error(`Blocked: ${ti.file_path} has ${size} bytes (more than ${MAX_CHARS}); a whole read keeps it in the context for the rest of the session. Read the part you need with offset and limit, or search it with grep first.`);
      process.exit(2);
    }
  }
  const command = String(ti.command || '');
  if (tool === 'Bash' && command.length > 300 && input.session_id) {
    const file = path.join(process.env.GUARDS_STATE_DIR || os.tmpdir(), `guards-repeat-${String(input.session_id).replace(/[^\w-]/g, '')}.json`);
    let seen = {};
    try { seen = JSON.parse(readFileSync(file, 'utf8')); } catch { /* first command */ }
    const key = createHash('sha256').update(command).digest('hex').slice(0, 16);
    seen[key] = (seen[key] || 0) + 1;
    fs.writeFileSync(file, JSON.stringify(seen));
    if (seen[key] > 2) {
      console.error(`Blocked: this long command already ran ${seen[key] - 1} times in this session. Use the result of the first run, or save the script in a file and change it before you run it again.`);
      process.exit(2);
    }
  }
} catch (e) {
  if (e && e.code === 'ENOENT') process.exit(0);
  process.exit(0);
}

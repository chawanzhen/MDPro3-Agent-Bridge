// Offline, per-player coaching notes. No dependency on a duel, client or model API.
import fs from 'node:fs';
import { parseSections } from '../headless/studio/ydk.mjs';
import path from 'node:path';
import { homedir } from 'node:os';
import { parseArgs } from 'node:util';
import { createCipheriv, createDecipheriv, createHash, randomBytes, randomUUID } from 'node:crypto';

const usage = [
  'node scripts/deck-memory.mjs init --agent gpt --key-dir <private-directory>',
  'node scripts/deck-memory.mjs <add|list|recall|verify|retire> --agent <gpt|deepseek|gemini> --deck <file.ydk> --rules <version> --side <first|second>',
  'add / verify  从标准输入读取 JSON。verify / retire  另加 --ref <记录编号>。',
  'recall  可加 --query <关键词> 和 --limit <1..8>。用法见 DECK_MEMORY.md。'
].join('\n');

function check(condition, message) {
  if (!condition) throw new Error(message);
}

function options(action) {
  const names = action === 'init' ? ['agent', 'key-dir'] : ['agent', 'deck', 'rules', 'side'];
  if (action === 'verify' || action === 'retire') names.push('ref');
  if (action === 'recall') names.push('query', 'limit');
  const spec = Object.fromEntries(names.map(name => [name, { type: 'string' }]));
  const { values } = parseArgs({ args: process.argv.slice(3), options: spec });
  check(['gpt', 'deepseek', 'gemini'].includes(values.agent), '请明确指定 --agent gpt、deepseek 或 gemini');
  return values;
}

// Resolve directory junctions even if the last part of the path does not exist yet.
function physical(dir) {
  const full = path.resolve(dir);
  if (fs.existsSync(full)) return fs.realpathSync.native(full);
  const parent = path.dirname(full);
  check(parent !== full, '目录不可用');
  return path.join(physical(parent), path.basename(full));
}

function inside(dir, root) {
  const rel = path.relative(root, dir);
  return !path.isAbsolute(rel) && rel !== '..' && !rel.startsWith('..' + path.sep);
}

function text(value, max = 240) {
  return typeof value === 'string' && value.length <= max && value.trim() &&
    !/[\x00-\x1f{}]/u.test(value);
}

function input(fields) {
  check(!process.stdin.isTTY, '请通过标准输入提供 JSON');
  let data;
  try {
    data = JSON.parse(fs.readFileSync(0, 'utf8').replace(/^\uFEFF/, ''));
  } catch {
    throw new Error('标准输入应为 UTF-8 JSON');
  }
  check(data && Object.keys(data).length === fields.length && fields.every(k => text(data[k])),
    '只接受这些必填的单行文本字段，每项最多 240 字符 — ' + fields.join(', '));
  return Object.fromEntries(fields.map(k => [k, data[k].trim()]));
}

function scope({ deck, rules, side }) {
  check(deck?.toLowerCase().endsWith('.ydk') && text(rules, 80) && ['first', 'second'].includes(side),
    '请指定本席 --deck 牌表、--rules 版本和 --side first 或 second');
  const bytes = fs.readFileSync(deck);
  check(bytes.length <= 1024 * 1024, '牌表不能超过 1 MB');
  parseSections(new TextDecoder('utf-8', { fatal: true }).decode(bytes));
  return { deck_sha256: createHash('sha256').update(bytes).digest('hex'), rules: rules.trim(), side };
}

function change(action, entries, match, ref, note) {
  const now = new Date().toISOString();
  if (action === 'add') {
    check(['opening', 'recovery', 'interaction', 'mistake'].includes(note.type), '未知的经验类型');
    check(['study', 'lesson', 'duel'].includes(note.source), '来源应为 study、lesson 或 duel');
    const entry = { ...match, ...note, ref: randomUUID(), status: 'draft', updated: now };
    entries.unshift(entry);
    return entry;
  }
  const index = entries.findIndex(e => e.ref === ref && sameScope(e, match));
  check(index >= 0, '本范围内没有该记录，请核对 --ref');
  const entry = entries[index];
  if (action === 'verify') {
    check(entry.status === 'draft', '只能复验草稿');
    check(note.evidence !== entry.evidence, '请提供独立的复验记录');
    entry.verification = note.evidence;
    entry.status = 'verified';
  } else {
    check(entry.status !== 'retired', '记录已撤回');
    entry.status = 'retired';
  }
  entry.updated = now;
  entries.splice(index, 1);
  entries.unshift(entry);
  return entry;
}

function sameScope(entry, match) {
  return entry.deck_sha256 === match.deck_sha256 && entry.rules === match.rules && entry.side === match.side;
}

function readNotes(action, entries, match, { query = '', limit = '3' }) {
  const local = entries.filter(e => sameScope(e, match));
  if (action === 'list') return local;
  check(/^[1-8]$/.test(limit) && (!query || text(query, 80)), '请提供有效的查询词和 1 到 8 的条数');
  const word = query.trim().toLowerCase();
  return local.filter(e => e.status === 'verified' &&
    [e.type, e.goal, e.when, e.advice, e.stop, e.counterexample].some(s => s.toLowerCase().includes(word)))
    .slice(0, Number(limit))
    .map(({ ref, type, source, goal, when, advice, stop, counterexample }) =>
      ({ ref, type, source, goal, when, advice, stop, counterexample }));
}

// Each file holds a small authenticated snapshot. Bind both the version and the agent.
function seal(entries, key, identity) {
  const iv = randomBytes(12);
  const cipher = createCipheriv('aes-256-gcm', key, iv);
  cipher.setAAD(identity);
  const data = Buffer.concat([cipher.update(JSON.stringify(entries), 'utf8'), cipher.final()]);
  return Buffer.concat([iv, cipher.getAuthTag(), data]);
}

function open(bytes, key, identity) {
  try {
    const decipher = createDecipheriv('aes-256-gcm', key, bytes.subarray(0, 12), { authTagLength: 16 });
    decipher.setAAD(identity);
    decipher.setAuthTag(bytes.subarray(12, 28));
    const data = Buffer.concat([decipher.update(bytes.subarray(28)), decipher.final()]);
    return JSON.parse(data.toString('utf8'));
  } catch {
    throw new Error('无法验证本席记忆，请核对密钥、模型及文件完整性');
  }
}

function withWriter(file, write) {
  const lock = file + '.lock';
  fs.writeFileSync(lock, String(process.pid), { flag: 'wx', mode: 0o600 });
  try {
    return write();
  } finally {
    fs.unlinkSync(lock);
  }
}

function run(action) {
  check(['init', 'add', 'list', 'recall', 'verify', 'retire'].includes(action), usage);
  const opts = options(action);
  const { agent } = opts;
  const repo = physical(path.join(import.meta.dirname, '..'));
  const home = physical(process.env.MDPRO3_MEMORY_HOME || path.join(homedir(), '.mdpro3-agent-bridge', 'memory'));
  check(!inside(home, repo), '记忆目录必须在仓库外');
  const file = path.join(home, agent + '.mem');
  const identity = Buffer.from('mdpro3-memory-v1/' + agent);
  const result = { agent, advisory_only: true };
  const exclusive = { flag: 'wx', mode: 0o600, flush: true };
  if (action === 'init') {
    check(opts['key-dir']?.trim(), '请指定独立的 --key-dir');
    const keys = physical(opts['key-dir']);
    check(!inside(keys, repo) && !inside(keys, home) && !inside(home, keys), '密钥目录须与仓库、记忆目录分开');
    fs.mkdirSync(keys, { recursive: true, mode: 0o700 });
    fs.mkdirSync(home, { recursive: true, mode: 0o700 });
    return withWriter(file, () => {
      check(!fs.existsSync(file), '已存在记忆库，拒绝覆盖');
      const key = randomBytes(32);
      const keyFile = path.join(keys, agent + '.key');
      fs.writeFileSync(keyFile, agent + '.' + key.toString('hex'), exclusive);
      fs.writeFileSync(file, seal([], key, identity), exclusive);
      return { ...result, initialized: true };
    });
  }

  const token = process.env.MDPRO3_MEMORY_KEY || '';
  check(token.startsWith(agent + '.') && /^(gpt|deepseek|gemini)\.[a-f0-9]{64}$/.test(token),
    '缺少当前模型专用的 MDPRO3_MEMORY_KEY');
  const key = Buffer.from(token.split('.')[1], 'hex');
  const match = scope(opts);
  if (action === 'list' || action === 'recall') {
    const entries = open(fs.readFileSync(file), key, identity);
    return { ...result, ...match, entries: readNotes(action, entries, match, opts) };
  }

  // Wait for stdin before taking the lock. Only publish complete snapshots.
  let note;
  if (action === 'add') note = input(['type', 'source', 'goal', 'when', 'advice', 'stop', 'counterexample', 'evidence']);
  if (action === 'verify') note = input(['evidence']);
  return withWriter(file, () => {
    const entries = open(fs.readFileSync(file), key, identity);
    const { ref, status } = change(action, entries, match, opts.ref, note);
    const next = file + '.' + randomUUID() + '.tmp';
    fs.writeFileSync(next, seal(entries, key, identity), exclusive);
    try {
      fs.renameSync(next, file);
    } finally {
      fs.rmSync(next, { force: true });
    }
    return { ...result, ref, status };
  });
}

try {
  const action = process.argv[2];
  console.log(action === '--help' ? usage : JSON.stringify(run(action)));
} catch (error) {
  const message = error.code === 'EEXIST' ? '文件已存在或本席正在写入，未覆盖原文件' :
    error.code ? '操作失败，请核对参数、文件位置和访问权限（' + error.code + '）' : error.message;
  console.error(JSON.stringify({ error: message }));
  process.exitCode = 1;
}

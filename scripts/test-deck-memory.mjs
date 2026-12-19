import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const cli = fileURLToPath(new URL('./deck-memory.mjs', import.meta.url));
const note = { type: 'opening', source: 'lesson', goal: '马尔法单卡展开', when: '埃莉丝还在卡组',
  advice: '先用马尔法，保留通召', stop: '起动被无效时重新判断', counterexample: '埃莉丝已上手',
  evidence: '教学题第一轮成功展开' };
const proof = { evidence: '重开同一局面，第二轮再次确认' };
const ydk = '#main\n37343995\n16474916\n#extra\n42741437\n!side\n';

function fixture(t) {
  const root = mkdtempSync(path.join(tmpdir(), 'deck memory '));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const vault = path.join(root, 'vault');
  const keyDir = path.join(root, 'keys');
  const keys = new Map();
  writeFileSync(path.join(root, '本席.ydk'), ydk);

  function run(command, { agent = 'gpt', as = agent, deck = '本席.ydk', rules = 'test-v1',
    side = 'first', ref, input, args = [], fail = false } = {}) {
    const scope = command === 'init' ? ['--key-dir', keyDir] : ['--deck', deck, '--rules', rules, '--side', side];
    if (ref) scope.push('--ref', ref);
    const result = spawnSync(process.execPath, [cli, command, '--agent', agent, ...scope, ...args], {
      cwd: root, input: JSON.stringify(input), encoding: 'utf8', timeout: 10000,
      env: { MDPRO3_MEMORY_HOME: vault, MDPRO3_MEMORY_KEY: command === 'init' ? '' : keys.get(as) ?? '' }
    });
    assert.ifError(result.error);
    assert.notEqual(result.status, null);
    if (command === 'init' && result.status === 0) {
      keys.set(agent, readFileSync(path.join(keyDir, agent + '.key'), 'utf8').trim());
    }
    for (const key of keys.values()) assert.ok(key && !(result.stdout + result.stderr).includes(key));
    if (fail) return assert.notEqual(result.status, 0, command);
    assert.equal(result.status, 0, command);
    if (command === 'init') return;
    const data = JSON.parse(result.stdout);
    if (command === 'recall' || command === 'list') assert.equal(data.advisory_only, true);
    return data;
  }
  run('init');
  return { root, vault, run, keys };
}

test('each agent can read and change only its own notes for the same deck', t => {
  const { run } = fixture(t);
  const agents = ['gpt', 'deepseek', 'gemini'];
  const refs = {};
  for (const agent of agents) {
    if (agent !== 'gpt') run('init', { agent });
    const { ref } = run('add', { agent, input: { ...note, advice: agent + note.advice } });
    refs[agent] = ref;
    run('verify', { agent, ref, input: proof });
  }
  for (const agent of agents) {
    for (const as of agents.filter(other => other !== agent)) {
      run('list', { agent, as, fail: true });
      run('retire', { agent, as, ref: refs[agent], fail: true });
      run('retire', { agent, ref: refs[as], fail: true });
    }
    assert.deepEqual(run('recall', { agent }).entries.map(e => e.advice), [agent + note.advice]);
  }
  run('list', { as: 'missing', fail: true });
  run('list', { agent: '../gpt', as: 'gpt', fail: true });
});

test('only reviewed notes are recalled, scoped by deck contents, rules and side', t => {
  const { root, run } = fixture(t);
  const { ref, status } = run('add', { input: note });
  assert.equal(status, 'draft');
  assert.deepEqual(run('list').entries.map(e => e.ref), [ref]);
  run('verify', { ref, input: { evidence: note.evidence }, fail: true });
  assert.deepEqual(run('recall').entries, []);
  assert.equal(run('verify', { ref, input: proof }).status, 'verified');
  writeFileSync(path.join(root, 'copy.ydk'), ydk);
  assert.deepEqual(run('recall', { deck: 'copy.ydk', args: ['--query', '马尔法', '--limit', '1'] })
    .entries.map(e => e.ref), [ref]);
  assert.deepEqual(run('recall', { args: ['--query', '火球'] }).entries, []);
  for (const scope of [{ side: 'second' }, { rules: 'test-v2' }]) {
    assert.deepEqual(run('recall', scope).entries, []);
    run('retire', { ...scope, ref, fail: true });
  }
  writeFileSync(path.join(root, '本席.ydk'), ydk + '53129443\n');
  assert.deepEqual(run('recall').entries, []);
  assert.equal(run('retire', { deck: 'copy.ydk', ref }).status, 'retired');
  run('verify', { deck: 'copy.ydk', ref, input: { evidence: '第三轮' }, fail: true });
  assert.deepEqual(run('recall', { deck: 'copy.ydk' }).entries, []);
});

test('renaming a key or copying a vault across agents does not grant access', t => {
  const { vault, run, keys } = fixture(t);
  run('init', { agent: 'gemini' });
  run('add', { input: note });
  keys.set('forged', keys.get('gpt').replace('gpt.', 'gemini.'));
  run('list', { agent: 'gemini', as: 'forged', fail: true });
  writeFileSync(path.join(vault, 'gemini.mem'), readFileSync(path.join(vault, 'gpt.mem')));
  run('list', { agent: 'gemini', as: 'forged', fail: true });
  run('list', { agent: 'gemini', fail: true });
});

test('recall is bounded and read-only, and competing writers cannot replace a snapshot', t => {
  const { vault, run } = fixture(t);
  for (let i = 0; i < 4; i++) {
    const { ref } = run('add', { input: { ...note, goal: '目标' + i } });
    run('verify', { ref, input: proof });
  }
  const file = path.join(vault, 'gpt.mem');
  const bytes = readFileSync(file);
  writeFileSync(file + '.lock', 'busy');
  run('add', { input: note, fail: true });
  const recalled = run('recall');
  assert.deepEqual(recalled.entries.map(e => e.goal), ['目标3', '目标2', '目标1']);
  assert.ok(recalled.entries.every(e => !('evidence' in e) && !('verification' in e)));
  run('recall', { args: ['--limit', '9'], fail: true });
  assert.deepEqual(readFileSync(file), bytes);
});

test('malformed notes and action payloads cannot enter memory', t => {
  const { run } = fixture(t);
  for (const patch of [{ when: '' }, { stop: undefined }, { choice: 1 }, { plan: [{ choice: 0 }] },
    { auto_pass: true }, { reply_to: 'old-ticket' }, { advice: '{"choice":0}' }]) {
    run('add', { input: { ...note, ...patch }, fail: true });
  }
  run('add', { side: 'unknown', input: note, fail: true });
  run('add', { rules: '', input: note, fail: true });
  assert.deepEqual(run('list').entries, []);
});

test('duplicate initialization and tampering cannot overwrite an existing vault', t => {
  const { vault, run } = fixture(t);
  const file = path.join(vault, 'gpt.mem');
  run('add', { input: note });
  const bytes = readFileSync(file);
  assert.ok(!bytes.includes(note.advice));
  run('init', { fail: true });
  assert.deepEqual(readFileSync(file), bytes);
  bytes[Math.floor(bytes.length / 2)] ^= 1;
  writeFileSync(file, bytes);
  run('list', { fail: true });
  run('add', { input: note, fail: true });
  assert.deepEqual(readFileSync(file), bytes);
});

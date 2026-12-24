import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { openPlayer } from './player-client.mjs';
import { checkState, compactState, mergeDelta, planTransition } from './player-guards.mjs';

test('MDPRO3_GAME_DIR selects the client, and an explicit root takes precedence', async t => {
  const old = process.env.MDPRO3_GAME_DIR;
  t.after(() => {
    if (old === undefined) delete process.env.MDPRO3_GAME_DIR;
    else process.env.MDPRO3_GAME_DIR = old;
  });
  const root = path.join(tmpdir(), 'missing client [' + randomUUID() + ']');
  process.env.MDPRO3_GAME_DIR = root;
  for (const override of [undefined, path.join(root, 'other')]) {
    const folder = path.join(override ?? root, 'BepInEx', 'PlayerBridge', String(process.pid));
    await assert.rejects(openPlayer(process.pid, override).state(),
      error => error.code === 'ENOENT' && path.dirname(error.path) === folder);
  }
});

test('invalid and exited PIDs are rejected before writing requests', async () => {
  for (const pid of [0, -1, '012', '1/2', '2147483648']) assert.throws(() => openPlayer(pid), /PID/);
  const child = spawnSync(process.execPath, ['-e', '']);
  assert.equal(child.status, 0);
  await assert.rejects(openPlayer(child.pid, path.join(tmpdir(), randomUUID())).state(), /no longer running/);
});

const pass = { action: 'ButtonCancel 取消' };
const empty = { bridgeVersion: 3, chainKnown: true, chain: [], events: [], eventSeq: 12,
  ticket: 'a-1', message: 'SelectChain', priority: { mine: true, windowClass: 'priority', timing: 0x1000 } };
const later = { ...empty, ticket: 'a-2', priority: { ...empty.priority, timing: 0x1000000 } };
test('client protocol check rejects changed tickets, responses and unknown versions', () => {
  const valid = { ...empty, ticket: 'a'.repeat(32) + '-1', revision: 1,
    scene: 'OcgCore', playing: true, cards: [], actions: ['ButtonCancel'] };
  assert.equal(checkState(valid), valid);
  for (const bridgeVersion of [1, 2, undefined]) checkState({ ...valid, bridgeVersion });
  for (const change of [{ bridgeVersion: 4 }, { bridgeVersion: '3' }, { revision: 2 },
    { ticket: 'invalid' }, { ticket: [valid.ticket] }, { chainKnown: null }, { events: undefined },
    { actions: [42] }, { priority: {} }])
    assert.throws(() => checkState({ ...valid, ...change }), /PlayerBridge/);
  const delta = { ...valid, cards: undefined, baseRevision: 0, upserted: [], removed: [] };
  checkState(delta, true);
  assert.throws(() => checkState(delta), /state/);
  assert.deepEqual(planTransition(valid, { ...valid, bridgeVersion: 4 }, pass), ['bridgeVersion']);
});
const opponent = { link: 1, controller: 1, code: 8240199 };

test('an explicitly planned second pass can follow a routine battle window', () => {
  assert.deepEqual(planTransition(empty, later, pass), []);
  assert.ok(planTransition(empty, { ...later, priority: { ...later.priority, timing: 0x10 } }, pass).includes('timing'));
});

test('an activation stops the plan even when labels and board did not change', () => {
  const response = { ...later, chain: [opponent], eventSeq: 13, events: [{ seq: 13, type: 'activate' }],
    priority: { mine: true, windowClass: 'response', timing: 0 } };
  assert.ok(planTransition(empty, response, pass).includes('response'));
  assert.ok(planTransition(empty, { ...later, eventSeq: 13, events: [] }, pass).includes('events'));
  assert.ok(planTransition(empty, { ...later, chainKnown: false }, pass).includes('chainKnown'));
});

test('an expected resolution can proceed only with the complete event sequence and specified stack', () => {
  const previous = { ...empty, chain: [opponent], priority: { ...empty.priority, windowClass: 'response' } };
  const current = { ...later, eventSeq: 15,
    events: [{ seq: 13, type: 'solving' }, { seq: 14, type: 'solved' }, { seq: 15, type: 'chainEnd' }] };
  const step = { ...pass, expect: { chain: [], events: [{ type: 'solving' }, { type: 'solved' }, { type: 'chainEnd' }],
    priority: current.priority } };
  assert.deepEqual(planTransition(previous, current, step), []);
  assert.ok(planTransition(previous, { ...current, events: [current.events[0], current.events[2]] }, step).includes('events'));
});

test('delta preserves card identity and v2 clients retain the same action labels', () => {
  const card = { uid: 'u_1', side: 0, zone: 2, slot: 1, name: '无限泡影' };
  const moved = { ...card, zone: 16, slot: 0 };
  const old = { revision: 70, cards: [card], events: [{ seq: 3, type: 'phase' }] };
  const current = { revision: 71, baseRevision: 70, removed: [], upserted: [moved], events: [{ seq: 4, type: 'move' }] };
  assert.deepEqual(mergeDelta(old, current).cards, [moved]);
  assert.equal(mergeDelta(old, current).events.length, 2);
  assert.equal(mergeDelta({ ...old, revision: 72 }, current), null);
  assert.deepEqual(compactState({ ...old, actions: ['Ready'] }).actions, [[0, 'Ready', null]]);
});

test('legacy clients keep single actions but cannot authorize a cross-window plan', () => {
  for (const version of [undefined, 1, 2]) {
    const old = { ...empty, bridgeVersion: version };
    assert.deepEqual(planTransition(empty, old, pass), ['bridgeVersion']);
    assert.deepEqual(planTransition(old, later, pass), ['bridgeVersion']);
  }
});

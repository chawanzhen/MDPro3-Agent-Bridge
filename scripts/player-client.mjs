import { randomUUID } from 'node:crypto';
import { readFileSync, watch } from 'node:fs';
import { readFile, rename, unlink, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { checkState, compactState, mergeDelta, planTransition } from './player-guards.mjs';

function gameDir() {
  if (process.env.MDPRO3_GAME_DIR?.trim()) return process.env.MDPRO3_GAME_DIR.trim();
  try {
    return JSON.parse(readFileSync(new URL('../headless/local-settings.json', import.meta.url), 'utf8')).game;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    return fileURLToPath(new URL('../MDPro3-1.4.9.2-Test/', import.meta.url));
  }
}

// The bridge increments the revision once for accepting an action, then once
// more when its observation actually changes. An acknowledgement is not a prompt.
function revision(ticket) {
  const parts = /^([0-9a-f]{32})-(\d+)$/.exec(ticket);
  if (!parts) throw new Error('Unrecognized player ticket.');
  return { session: parts[1], number: Number(parts[2]) };
}

function sameDecisionContext(a, b) {
  const context = ({ scene, playing, message, hint, turn, myTurn, phase, lp, cards }) =>
    JSON.stringify([scene, playing, message, hint, turn, myTurn, phase, lp, cards]);
  return context(a) === context(b);
}

const planFields = ['message', 'hint', 'turn', 'myTurn', 'phase', 'lp', 'cards', 'actions'];

function comparePlanField(field, value) {
  if (field === 'cards') return JSON.stringify(value.map(card =>
    JSON.stringify([card.side, card.zone, card.slot, card.pos, card.code, card.atk, card.def])).sort());
  if (field === 'actions') return JSON.stringify([...value].sort());
  return JSON.stringify(value);
}

export function openPlayer(pid, root = gameDir()) {
  if (!/^[1-9]\d*$/.test(String(pid)) || Number(pid) > 0x7fffffff)
    throw new Error('A positive game PID is required.');
  const dir = path.resolve(root, 'BepInEx', 'PlayerBridge', String(pid));

  async function request(op, args = {}) {
    // PID directories can outlive the game. Signal 0 only checks liveness.
    try { process.kill(Number(pid), 0); }
    catch (error) {
      if (error.code !== 'ESRCH') throw error;
      throw new Error('Game PID is no longer running. Check the game path and PID.');
    }
    const id = randomUUID();
    const base = path.join(dir, id);
    const expires = Date.now() + 3500;
    await writeFile(base + '.tmp', JSON.stringify({ ...args, op, expires }), { flag: 'wx' });
    let watcher, timer, notify;
    const signal = new Promise(resolve => { notify = resolve; });
    try {
      watcher = watch(dir, { persistent: false }, (_, file) => {
        if (file === id + '.response') notify();
      });
      watcher.on('error', notify);
      await rename(base + '.tmp', base + '.request');
      timer = setTimeout(notify, 80);
      await signal;
    } finally {
      clearTimeout(timer);
      watcher?.close();
    }
    for (;;) {
      let raw;
      try { raw = await readFile(base + '.response', 'utf8'); }
      catch (e) {
        if (e.code !== 'ENOENT') throw e;
        if (Date.now() > expires + 250)
          throw new Error('Bridge did not reply. Read current state before issuing another action.');
        await sleep(12);
        continue;
      }
      await unlink(base + '.response');
      const reply = JSON.parse(raw);
      if (reply.error) throw Object.assign(new Error(reply.error), { code: reply.errorInfo?.code });
      return reply;
    }
  }

  let lastState;
  async function state() {
    lastState = undefined;
    lastState = checkState(await request('state'));
    return lastState;
  }
  async function stateDelta(since = lastState?.revision) {
    if (!Number.isSafeInteger(since) || since < 0) return state();
    const previous = lastState;
    lastState = undefined;
    const raw = checkState(await request('state', { since }), true);
    lastState = mergeDelta(previous, raw);
    return raw;
  }
  async function next(before, timeoutMs) {
    const deadline = Date.now() + timeoutMs;
    const old = before && revision(before.ticket);
    let candidate;
    for (;;) {
      const s = await state();
      const now = revision(s.ticket);
      if (old && (now.session !== old.session || before.scene !== s.scene))
        return { status: 'scene_changed', state: s };
      if (s.result || (s.bridgeVersion < 3 && s.message === 'Win')) return { status: 'finished', state: s };
      if (s.actions.length && (!old || now.number >= old.number + 2)) {
        if (!old || candidate === s.ticket) return { status: 'decision', state: s };
        candidate = s.ticket;
      } else {
        candidate = undefined;
      }
      if (Date.now() >= deadline) return { status: 'waiting', state: s };
      if (!(s.bridgeVersion >= 2)) await sleep(24);
    }
  }

  async function step(ticket, index, { confirm = false, timeoutMs = 8000, zone, position } = {}) {
    // The game revalidates the ticket on its main thread when applying the action.
    const before = lastState?.ticket === ticket ? lastState : await state();
    if (before.ticket !== ticket) throw new Error('Decision changed. Read state again.');
    if (!Number.isInteger(index) || index < 0 || index >= before.actions.length)
      throw new Error('Invalid action index.');
    if (zone !== undefined && !/^[01]\/(4|8)\/[0-7]$/.test(zone))
      throw new Error('Expected zone as side/location/slot.');
    if (position !== undefined && !['Face-up attack','Face-up defense','Face-down defense','Face-down attack'].includes(position))
      throw new Error('Unknown position.');
    const label = before.actions[index];
    if (confirm && (!/^Select .+ \[\d+\] selected=False$/.test(label) ||
        before.actions.some(x => x.endsWith(' selected=True'))))
      throw new Error('Combined confirmation needs one explicitly chosen, unselected card.');

    const nativePick = confirm && before.bridgeVersion >= 2;
    const first = await request(nativePick ? 'pick' : 'act', { ticket, index });
    const accepted = [first.accepted];
    if (first.confirmed) accepted.push('ButtonConfirm');
    let result = await next(before, timeoutMs);
    if (confirm && !nativePick && result.status === 'decision') {
      const s = result.state;
      const selected = label.replace(/False$/, 'True');
      const buttons = s.actions.filter(x => /^ButtonConfirm(?: |$)/.test(x));
      // Only confirm the immediate selection of this exact card and list index.
      // A different dialog, a partial multi-pick, or a changed board goes to the caller.
      if (sameDecisionContext(before, s) && revision(s.ticket).number === revision(ticket).number + 2 &&
          s.actions.filter(x => /^Select .+ selected=(True|False)$/.test(x)).length === 1 &&
          s.actions.includes(selected) && buttons.length === 1) {
        const reply = await request('act', { ticket: s.ticket, index: s.actions.indexOf(buttons[0]) });
        accepted.push(reply.accepted);
        result = await next(s, timeoutMs);
      }
    }
    // Placement and position can be part of the caller's original summon/set
    // decision. Stop on a chain prompt or any choice the caller didn't specify.
    const placement = [];
    if (zone !== undefined) placement.push(['SelectPlace', 'Select zone ' + zone]);
    if (position !== undefined) placement.push(['SelectPosition', position]);
    let placementBefore = before;
    for (const [message, choice] of placement) {
      const s = result.state;
      if (result.status !== 'decision' || s.message !== message ||
          s.turn !== before.turn || s.phase !== before.phase || s.myTurn !== before.myTurn) break;
      if (planTransition(placementBefore, s, { action: choice }).length) break;
      const slot = s.actions.indexOf(choice);
      if (slot < 0 || s.actions.lastIndexOf(choice) !== slot) break;
      const reply = await request('act', { ticket: s.ticket, index: slot });
      accepted.push(reply.accepted);
      result = await next(s, timeoutMs);
      placementBefore = s;
    }
    return { accepted, ...result };
  }
  async function runPlan({ ticket, steps, timeoutMs = 8000 }) {
    revision(ticket);
    if (!Array.isArray(steps) || steps.length === 0 || !Number.isInteger(timeoutMs) || timeoutMs < 1)
      throw new Error('Provide at least one planned choice and a positive integer timeout.');
    for (const [index, { action, confirm, optional, repeat, expect = {} }] of steps.entries()) {
      if (typeof action !== 'string' || !action || (confirm !== undefined && typeof confirm !== 'boolean') ||
          (optional !== undefined && typeof optional !== 'boolean') ||
          !expect || typeof expect !== 'object' || Array.isArray(expect) ||
          Object.keys(expect).some(key => ![...planFields, 'chain', 'priority', 'events'].includes(key) || expect[key] == null) ||
          ['lp', 'cards', 'actions', 'chain', 'events'].some(key => key in expect && !Array.isArray(expect[key])))
        throw new Error('Each choice needs an exact action label and valid expected state fields.');
      if (optional && (typeof expect.message !== 'string' || !expect.message ||
          !expect.actions?.includes(action) || index === steps.length - 1))
        throw new Error('An optional prompt needs an explicit message, full action list and a following choice.');
      if (repeat !== undefined) {
        const following = steps[index + 1];
        if (!Number.isSafeInteger(repeat) || repeat < 1 || confirm || !/^ButtonCancel(?: |$)/.test(action) ||
            expect.message !== 'SelectChain' || !expect.actions?.includes(action) || (following && !optional))
          throw new Error('Repeat requires a chain pass, an exact action list, and a positive limit.');
        if (following && (!following.expect?.message || following.expect.message === expect.message ||
            !Array.isArray(following.expect.actions) || !following.expect.actions.includes(following.action) ||
            following.optional || following.repeat !== undefined))
          throw new Error('The following choice needs a different prompt and an exact action list.');
      }
      if (Array.isArray(expect.phase) && (repeat === undefined || !expect.phase.length ||
          expect.phase.some(phase => typeof phase !== 'string' || !phase)))
        throw new Error('An explicit phase list is only supported for a repeated chain pass.');
      for (const key of Object.keys(expect)) comparePlanField(key, expect[key]);
    }

    let current = await state();
    const accepted = [];
    const skipped = [];
    let completed = 0;
    const stop = (status, details = {}) => ({ status, completed, accepted, skipped, state: current, ...details });
    if (!current.playing || current.ticket !== ticket)
      return stop('mismatch', { field: current.playing ? 'ticket' : 'playing' });

    let previous = current;
    for (let index = 0, repetitions = 0; index < steps.length;) {
      const { action, confirm = false, optional = false, repeat = 1, expect = {} } = steps[index];
      if (optional && current.message !== expect.message) {
        if (repetitions === 0) skipped.push(action);
        index++;
        repetitions = 0;
        continue;
      }
      const differences = planFields.filter(field => {
        const expected = expect[field] ?? previous[field];
        return field === 'phase' && Array.isArray(expected) ? !expected.includes(current.phase)
          : comparePlanField(field, current[field]) !== comparePlanField(field, expected);
      });
      differences.push(...planTransition(previous, current, { action, expect }));
      if (differences.length) return stop('mismatch', { differences });
      const actionIndex = current.actions.indexOf(action);
      if (actionIndex < 0 || current.actions.lastIndexOf(action) !== actionIndex)
        return stop('mismatch', { field: 'action', action });

      previous = current;
      let result;
      try {
        result = await step(current.ticket, actionIndex, { confirm, timeoutMs });
      } catch (error) {
        current = await state().catch(() => null);
        return stop('interrupted', { error: error.message, action });
      }
      accepted.push(...result.accepted);
      completed++;
      current = result.state;
      if (result.status !== 'decision') return stop(result.status);
      if (!current.playing) return stop('scene_changed');
      if (++repetitions === repeat) {
        index++;
        repetitions = 0;
      }
    }
    return stop('complete');
  }

  return { state, stateDelta, compact: async () => compactState(await state()),
    wait: (timeoutMs = 8000) => next(null, timeoutMs), step, runPlan,
    localRoom: async ({ role, port, deck }) => {
      if (role !== 'inspect') await state();
      return request('local-room', { role, port, deck });
    },
    speed: async value => {
      await state();
      return request('speed', { value });
    } };
}

if (typeof process !== 'undefined' && process.argv[1] &&
    pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  const [pid, op, ticket, index, option] = process.argv.slice(2);
  try {
    const player = openPlayer(pid);
    const result = op === 'plan' ? await player.runPlan(JSON.parse(await readFile(ticket, 'utf8').then(raw => raw.replace(/^\uFEFF/, ''))))
      : op === 'speed' ? await player.speed(Number(ticket))
      : op === 'step' ? await player.step(ticket, Number(index), { confirm: option === 'confirm' })
      : op === 'wait' ? await player.wait() : op === 'state' ? await player.state() : null;
    if (!result) throw new Error('Expected state, wait, step, plan or speed.');
    console.log(JSON.stringify(result));
  } catch (e) {
    console.error(e.message);
    process.exitCode = 1;
  }
}

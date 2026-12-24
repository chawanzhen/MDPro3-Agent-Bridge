export function checkState(s, delta = false) {
  const version = s?.bridgeVersion;
  if (version !== undefined && ![1, 2, 3].includes(version))
    throw new Error('Unsupported PlayerBridge bridgeVersion. Check the client and plugin before acting.');
  const ticket = typeof s?.ticket === 'string' && /^([0-9a-f]{32})-(\d+)$/.exec(s.ticket);
  if (!ticket || typeof s.playing !== 'boolean' || typeof s.scene !== 'string' ||
      !Array.isArray(s.actions) || !s.actions.every(x => typeof x === 'string') ||
      !(delta && Object.hasOwn(s, 'baseRevision')
        ? Array.isArray(s.upserted) && Array.isArray(s.removed) : Array.isArray(s.cards)))
    throw new Error('Incompatible PlayerBridge state or ticket. No action submitted.');
  if (version === 3 && (s.revision !== Number(ticket[2]) || typeof s.chainKnown !== 'boolean' ||
      !Array.isArray(s.chain) || !Array.isArray(s.events) || !Number.isSafeInteger(s.eventSeq) ||
      typeof s.priority?.mine !== 'boolean'))
    throw new Error('Incomplete PlayerBridge v3 state. Check revision, chain, events and priority.');
  return s;
}

function eventKey({ type, controller = null, code = null }) {
  return JSON.stringify([type, controller, code]);
}

function signature(value) {
  if (Array.isArray(value)) return '[' + value.map(signature).join(',') + ']';
  if (value && typeof value === 'object')
    return '{' + Object.keys(value).sort().map(key => JSON.stringify(key) + ':' + signature(value[key])).join(',') + '}';
  return JSON.stringify(value);
}

export function planTransition(previous, current, choice) {
  if (previous.bridgeVersion !== 3 || current.bridgeVersion !== 3) return ['bridgeVersion'];
  const expect = choice.expect ?? {};
  const changes = [];
  const pass = current.message === 'SelectChain' && /^ButtonCancel(?: |$)/.test(choice.action);
  if ((!current.chainKnown || !previous.chainKnown) && (pass || current.eventSeq !== previous.eventSeq))
    changes.push('chainKnown');
  if (signature(current.chain) !== signature(expect.chain ?? previous.chain)) changes.push('chain');
  if (expect.priority !== undefined && signature(current.priority) !== signature(expect.priority))
    changes.push('priority');

  const events = current.events.filter(e => e.seq > previous.eventSeq);
  const sequential = current.eventSeq >= previous.eventSeq &&
    events.length === current.eventSeq - previous.eventSeq &&
    events.every((e, i) => e.seq === previous.eventSeq + i + 1);
  if (!sequential || JSON.stringify(events.map(eventKey)) !== JSON.stringify((expect.events ?? []).map(eventKey)))
    changes.push('events');

  if (pass && (current.priority?.windowClass !== 'priority' || current.chain.length) && !expect.chain?.length)
    changes.push('response');
  if (pass && previous.ticket !== current.ticket && previous.message === 'SelectChain' && !expect.priority &&
      previous.priority?.timing !== current.priority?.timing &&
      !(previous.priority?.windowClass === 'priority' && current.priority?.windowClass === 'priority' &&
        current.priority.timing === 0x1000000 && events.length === 0))
    changes.push('timing');
  return changes;
}

export function cardKey(card) {
  return card.uid ?? `${card.side}/${card.zone}/${card.slot}`;
}

export function mergeDelta(previous, state) {
  if (!Object.hasOwn(state, 'baseRevision')) return state;
  if (previous?.revision !== state.baseRevision) return null;
  const cards = new Map(previous.cards.map(c => [cardKey(c), c]));
  for (const key of state.removed) cards.delete(key);
  for (const card of state.upserted) cards.set(cardKey(card), card);
  const events = [...(previous.events ?? []), ...(state.events ?? [])].slice(-32);
  return { ...state, events, cards: [...cards.values()] };
}

export function compactState(state) {
  const view = ({ uid, side, zone, slot, pos, code, name, atk, def, level, attribute }) =>
    [uid ?? null, side, zone, slot, pos, code, name, atk, def, level ?? null, attribute ?? null];
  return {
    ticket: state.ticket, revision: state.revision, turn: state.turn, myTurn: state.myTurn,
    phase: state.phase, message: state.message, hint: state.hint, lp: state.lp, result: state.result,
    endReason: state.endReason, clock: state.clock, priority: state.priority, chainKnown: state.chainKnown,
    chain: state.chain, eventSeq: state.eventSeq,
    events: state.events?.map(({ seq, type, controller, code }) => [seq, type, controller, code]),
    cards: state.cards.map(view), selectable: state.selectableCards?.map(view),
    actions: (state.actionDetails ?? state.actions.map((label, index) => ({ index, label })))
      .map(({ index, label, uid }) => [index, label, uid ?? null]),
  };
}

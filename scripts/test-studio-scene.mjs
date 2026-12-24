import test from 'node:test';
import assert from 'node:assert/strict';
import { normalize, put, parseYdk, zoneIssue } from '../headless/studio/scene.mjs';
import { parseSections } from '../headless/studio/ydk.mjs';

test('strict YDK sections and unsigned card codes', () => {
  for (const text of ['', '#main\nabc\n123', '4294967297', '0', '1\n!side\nbad', '1\n#extra\n#main\n2']) {
    assert.throws(() => parseSections(text));
  }
  assert.deepEqual(parseSections('\ufeff#main\n1\n#extra\n3\n!side\n2\n#pickup\n99'),
    { deck: [1], extra: [3], side: [2] });
});

const cards = new Map([
  [1, '龙', 17], [2, '龙', 17], [3, '黑洞', 2], [4, '场地', 0x80002],
  [5, '连接', 0x4000001], [6, '灵摆', 0x1000001], [7, '超量', 0x800001]
].map(([id, name, type]) => [id, { id, name, type }]));
const scene = (a, b = {}) => normalize({ a, b }, cards);

test('normalization preserves stack order, resolves unique names and sets native defaults', () => {
  const saved = scene({ hand: ['黑洞'], deck: [2, 1, 2], banished: [3], extra: [7, 6],
    monsters: [1], spells: [{ card: 4, slot: 5 }] });
  assert.deepEqual(saved.a, {
    lp: 8000, hand: [{ card: 3 }], grave: [], deck: [{ card: 2 }, { card: 1 }, { card: 2 }],
    banished: [{ card: 3, position: 'up' }], extra: [{ card: 7, position: 'down' }, { card: 6, position: 'down' }],
    monsters: [{ card: 1, slot: 0, position: 'attack' }], spells: [{ card: 4, slot: 5, position: 'down' }]
  });
  assert.deepEqual(normalize(saved, cards), saved);
  assert.equal(saved.mode, 'exam');
  assert.equal(saved.seed, 1);
});

test('invalid types, positions, IDs, collisions and file references are rejected', () => {
  for (const a of [
    { hand: ['龙'] }, { hand: [99] }, { hand: [5] }, { deck: [7] }, { extra: [1] },
    { hand: [{ card: 1, slot: 2 }] }, { grave: [{ card: 1, position: 'down' }] },
    { monsters: [3] }, { monsters: [{ card: 5, position: 'defense' }] }, { monsters: [{ card: 1, slot: 7 }] },
    { monsters: [1, { card: 2, slot: 0 }] }, { spells: [{ card: 3, slot: 5 }] },
    { deck: Array(256).fill(3) }, { hand: [{ card: 1, plan: [] }] }, { lp: 0 }, { ydk: 'deck.ydk' }
  ]) assert.throws(() => scene(a));
  assert.throws(() => normalize({ a: {}, b: {}, seed: 0 }, cards));
  assert.throws(() => normalize({ a: {}, b: {}, unknown: true }, cards));
  const slot = n => ({ monsters: [{ card: 5, slot: n }] });
  assert.throws(() => scene(slot(5), slot(6)), /额外怪兽区/);
  assert.doesNotThrow(() => scene(slot(5), slot(5)));
});

test('placing, changing and moving a card leaves the original scene intact', () => {
  const board = scene({ hand: [2], monsters: [1] });
  const dest = { side: 'a', zone: 'monsters', slot: 2 };
  const origin = { side: 'a', zone: 'monsters', index: 1 };
  const first = put(board, cards, { card: 7 }, dest, { proper: true });
  const edited = put(first, cards, origin, dest, { position: 'set' });
  assert.equal(first.a.monsters[1].position, 'attack');
  assert.equal(edited.a.monsters[1].position, 'set');
  assert.throws(() => put(edited, cards, { side: 'a', zone: 'hand', index: 0 }, dest), /已有/);
  assert.deepEqual(edited.a.hand, [{ card: 2 }]);
  const moved = put(edited, cards, origin, { side: 'b', zone: 'grave' });
  assert.deepEqual(moved.b.grave, [{ card: 7, proper: true }]);
  assert.deepEqual(moved.a.monsters, board.a.monsters);
  const top = put(board, cards, { card: 3 }, { side: 'a', zone: 'hand' });
  assert.deepEqual(top.a.hand, [{ card: 2 }, { card: 3 }]);
});

test('drop hints and placement agree for all card types in a vacant zone', () => {
  for (const zone of ['hand','deck','extra','monsters','spells','grave','banished']) {
    for (const slot of zone==='monsters'?[0,5,6]:zone==='spells'?[0,5]:[undefined]) {
      const dest = {side:'b',zone,slot};
      for (const card of cards.values()) {
        const place = () => put(scene({}),cards,{card:card.id},dest);
        if (zoneIssue(card,zone,slot)) assert.throws(place);
        else assert.doesNotThrow(place);
      }
    }
  }
});

test('taking a specific copy from a deck and moving another to the top preserve the other cards', () => {
  const board = scene({}, {deck:[1,2,3,1,2]});
  const take = put(board, cards, {side:'b',zone:'deck',index:3}, {side:'b',zone:'hand'});
  const top = put(take, cards, {side:'b',zone:'deck',index:0}, {side:'b',zone:'deck'});
  assert.deepEqual(top.b.hand, [{card:1}]);
  assert.deepEqual(top.b.deck.map(c=>c.card), [2,3,2,1]);
  assert.deepEqual(top.a, board.a);
  assert.deepEqual(board.b.deck.map(c=>c.card), [1,2,3,1,2]);
});

test('YDK import preserves copies and order, ignores side and pickup, validates both piles', () => {
  assert.deepEqual(parseYdk('\ufeff#main\r\n3\r\n1\r\n3\r\n#extra\r\n7\r\n!side\r\n99', cards),
    { deck: [{ card: 3 }, { card: 1 }, { card: 3 }], extra: [{ card: 7 }] });
  assert.deepEqual(parseYdk('#extra\n5\n#pickup\n99', cards), { deck: [], extra: [{ card: 5 }] });
  for (const text of ['', '#main\n#extra\n!side\n1', '3.0', '99', '5', '#extra\n1']) {
    assert.throws(() => parseYdk(text, cards));
  }
});

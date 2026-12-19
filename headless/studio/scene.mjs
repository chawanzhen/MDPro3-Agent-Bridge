// Match lesson_core.prepare. Script availability and final validation stay with the native host.
const LINK = 0x4000000;
const EXTRA = 0x40 | 0x2000 | 0x800000 | LINK;
const zones = {
  hand: ['手牌', 255, 'down'], deck: ['主卡组', 255, 'down'], grave: ['墓地', 255, 'up'],
  banished: ['除外区', 255, 'up', 'down'], extra: ['额外卡组', 255, 'down', 'up'],
  monsters: ['怪兽区', 7, 'attack', 'defense', 'set'], spells: ['魔陷区', 6, 'down', 'up']
};
const field = zone => zone === 'monsters' || zone === 'spells';

function fields(obj, allowed) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) throw Error('请检查场景对象格式');
  if (Object.keys(obj).some(k => !allowed.includes(k))) throw Error('存在不支持的字段，请检查格式');
}

function integer(n, min, max, label) {
  if (!Number.isInteger(n) || n < min || n > max) throw Error(`${label}须为 ${min} 至 ${max} 的整数`);
  return n;
}

function cardInfo(id, cards) {
  if (typeof id === 'string') {
    const matches = [...cards.values()].filter(c => c.name === id);
    if (matches.length !== 1) throw Error('卡名不存在或有重名，请使用数字卡号');
    return matches[0];
  }
  if (!Number.isInteger(id) || !cards.has(id)) throw Error('卡库中找不到该卡号' + (Number.isInteger(id) ? ' ' + id : ''));
  return cards.get(id);
}

// Shared by the editor's drop hints and final scene validation.
export function zoneIssue({name,type}, zone, slot) {
  if (zone === 'monsters' && !(type & 1)) return '怪兽区只能放怪兽';
  if (zone === 'spells' && slot === 5 && !(type & 0x80000)) return '场地区只能放场地魔法';
  if (zone === 'extra' && !(type & (EXTRA | 0x1000000))) return `${name}不能放入额外卡组`;
  if ((zone === 'hand' || zone === 'deck') && type & EXTRA) return `${name}不能放入${zones[zone][0]}`;
}

export function normalize(scene, cards) {
  fields(scene, ['mode', 'seed', 'a', 'b']);
  const { mode = 'exam', seed = 1 } = scene;
  if (!['exam', 'demo'].includes(mode)) throw Error('请选择分席练习或教师演示');
  const result = { mode, seed: integer(seed, 1, 0xffffffff, '种子') };
  const shared = new Set();
  for (const side of ['a', 'b']) {
    const player = scene[side];
    if (player && Object.hasOwn(player, 'ydk')) throw Error('请单独导入 YDK 文件，场景不支持牌表路径');
    fields(player, ['lp', ...Object.keys(zones)]);
    const { lp = 8000 } = player;
    const seat = result[side] = { lp: integer(lp, 1, 0x7fffffff, 'LP') };
    for (const [zone, [title, max, ...positions]] of Object.entries(zones)) {
      const items = player[zone] === undefined ? [] : player[zone];
      if (!Array.isArray(items) || items.length > max) throw Error(`${title}须为列表，最多 ${max} 张`);
      const occupied = new Set();
      seat[zone] = items.map((row, i) => {
        const item = typeof row === 'object' ? row : { card: row };
        fields(item, field(zone) ? ['card', 'position', 'proper', 'slot'] : ['card', 'position', 'proper']);
        const info = cardInfo(item.card, cards);
        const { id, type } = info;
        const { position = positions[0], proper = false, slot = i } = item;
        if (!positions.includes(position)) throw Error(`${title}不支持该表示形式`);
        if (typeof proper !== 'boolean') throw Error('正规出场标记须为布尔值');
        const issue = zoneIssue(info, zone, slot);
        if (issue) throw Error(issue);
        if (zone === 'monsters' && type & LINK && position !== 'attack') throw Error('连接怪兽只能攻击表示');
        const out = { card: id };
        if (positions.length > 1) out.position = position;
        if (proper) out.proper = true;
        if (field(zone)) {
          out.slot = integer(slot, 0, max - 1, title + '位置');
          if (occupied.has(slot)) throw Error('该位置已有卡片');
          occupied.add(slot);
          if (zone === 'monsters' && slot >= 5) {
            const key = side === 'a' ? slot : 11 - slot;
            if (shared.has(key)) throw Error('对方已占用这个额外怪兽区');
            shared.add(key);
          }
        }
        return out;
      });
    }
  }
  return result;
}

function zoneAt(scene, { side, zone }) {
  if (!['a', 'b'].includes(side) || !Object.hasOwn(zones, zone)) throw Error('请选择有效的席位和卡区');
  return scene[side][zone];
}

export function put(scene, cards, source, dest, patch = {}) {
  const next = normalize(scene, cards);
  fields(dest, ['side', 'zone', 'slot']);
  fields(patch, ['position', 'proper']);
  const target = zoneAt(next, dest);
  let item;
  if (source && Object.hasOwn(source, 'card')) {
    fields(source, ['card']);
    item = { ...source };
  } else {
    fields(source, ['side', 'zone', 'index']);
    const from = zoneAt(next, source);
    const { index } = source;
    if (!Number.isInteger(index) || !from[index]) throw Error('原位置没有卡片，请重新选择');
    if (from === target && field(dest.zone) && from[index].slot === dest.slot) {
      Object.assign(from[index], patch);
      return normalize(next, cards);
    }
    [item] = from.splice(index, 1);
    delete item.slot;
    if (source.zone !== dest.zone) delete item.position;
  }
  if (field(dest.zone) && !Number.isInteger(dest.slot)) throw Error('请选定场上位置');
  if (dest.slot !== undefined) item.slot = dest.slot;
  target.push({ ...item, ...patch });
  return normalize(next, cards);
}

export function parseYdk(text, cards) {
  const piles = { deck: [], extra: [] };
  let pile = piles.deck;
  for (const raw of text.split(/\r\n?|\n/)) {
    const line = raw.trim();
    if (line === '!side' || line === '#pickup') break;
    if (line === '#extra') pile = piles.extra;
    if (!line || line.startsWith('#')) continue;
    if (!/^\d+$/.test(line)) throw Error('牌表含有无效卡号');
    pile.push({ card: Number(line) });
  }
  if (!piles.deck.length && !piles.extra.length) throw Error('牌表中没有可导入的卡片');
  normalize({ a: piles, b: {} }, cards);
  return piles;
}

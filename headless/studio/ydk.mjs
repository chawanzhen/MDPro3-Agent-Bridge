// Match headless/ydk.py for the browser editor and offline memory tool.
export function parseSections(text, { teaching = false } = {}) {
  const piles = { deck: [], extra: [], side: [] };
  let zone = 'deck', main = false;
  for (const [i, raw] of text.split(/\r\n?|\n/).entries()) {
    const line = raw.trim();
    if (line === '#pickup') break;
    if (line === '#main' && !main && zone === 'deck' && !piles.deck.length) main = true;
    else if (line === '#extra' && zone === 'deck') zone = 'extra';
    else if (line === '!side' && zone !== 'side') zone = 'side';
    else if (['#main', '#extra', '!side'].includes(line)) throw Error('第 ' + (i + 1) + ' 行牌组分区重复或顺序错误');
    else if (!line || line.startsWith('#')) continue;
    else if (/^\d{1,10}$/.test(line) && +line > 0 && +line <= 0xffffffff) piles[zone].push(+line);
    else throw Error('第 ' + (i + 1) + ' 行卡号无效，请使用正整数卡号');
  }
  if (!piles.deck.length && !(teaching && piles.extra.length)) throw Error('主卡组为空');
  return piles;
}

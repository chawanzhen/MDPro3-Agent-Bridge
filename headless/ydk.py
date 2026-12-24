"""Parse a YDK once and validate the exact ordered piles sent to the server."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import struct

EXTRA = 0x40 | 0x2000 | 0x800000 | 0x4000000
ZONES = {'deck':'主卡组','extra':'额外卡组','side':'副卡组'}


def parse(text, teaching=False):
    piles = {k:[] for k in ZONES}
    zone = 'deck'
    main = False
    for n,raw in enumerate(text.removeprefix('\ufeff').splitlines(),1):
        line = raw.strip()
        if line=='#pickup':
            break
        if line=='#main' and not main and zone=='deck' and not piles['deck']:
            main = True
        elif line=='#extra' and zone=='deck':
            zone = 'extra'
        elif line=='!side' and zone!='side':
            zone = 'side'
        elif line in ('#main','#extra','!side'):
            raise ValueError(f'第 {n} 行牌组分区重复或顺序错误')
        elif not line or line.startswith('#'):
            continue
        elif line.isascii() and line.isdecimal() and len(line)<=10 and 0<int(line)<=0xffffffff:
            piles[zone].append(int(line))
        else:
            raise ValueError(f'第 {n} 行卡号无效，请使用正整数卡号')
    if not piles['deck'] and not (teaching and piles['extra']):
        raise ValueError('主卡组为空')
    return piles


def read(path, teaching=False):
    if path.suffix.lower()!='.ydk' or path.stat().st_size>1024*1024:
        raise ValueError('请选择不超过 1 MB 的 .ydk 文件')
    try:
        return parse(path.read_text(encoding='utf-8-sig'),teaching)
    except UnicodeError as exc:
        raise ValueError('请将牌表另存为 UTF-8') from exc


def duel_cards(game, root):
    from compatibility import require_current
    from setup_runtime import check_runtime
    require_current(game,root,full=False)
    check_runtime(root)
    return card_index(root)


def card_index(root):
    cards = {}
    for file in [root/'Data/locales/zh-CN/cards.cdb',*sorted((root/'Expansions').glob('*.cdb'))]:
        with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True)) as db:
            for code,name,alias,typ in db.execute('SELECT d.id,t.name,d.alias,d.type FROM datas d JOIN texts t ON d.id=t.id'):
                cards[code] = dict(name=name,alias=alias,type=typ)
    return cards


def lists(path):
    result = {}
    try:
        lines = path.read_text(encoding='utf-8-sig').splitlines()
    except (OSError,UnicodeError):
        return {}
    current = None
    for raw in lines:
        line = raw.strip()
        if line.startswith('!'):
            current = line[1:].strip()
            result[current] = {}
        elif current and line and not line.startswith('#'):
            fields = line.split()
            if len(fields)<2 or len(fields[0])>10 or not fields[0].isdecimal() or fields[1] not in ('0','1','2','3'):
                result.pop(current,None)
                current = None
            else:
                result[current][int(fields[0])] = int(fields[1])
    return result


def encode(piles):
    main = piles['deck']+piles['extra']
    side = piles['side']
    return struct.pack('<II',len(main),len(side))+b''.join(struct.pack('<I',c) for c in main+side)


def review(piles, cards, limits=None):
    counts = {z:len(ids) for z,ids in piles.items()}
    issues = []
    names, copies = {}, Counter()
    if not 40<=counts['deck']<=60:
        issues.append('标准对战主卡组须为 40 至 60 张')
    for zone,ids in piles.items():
        if zone!='deck' and len(ids)>15:
            issues.append(ZONES[zone]+'最多 15 张')
        if len(ids)>255:
            raise ValueError(ZONES[zone]+'数量异常，请检查牌表分区')
        for code in ids:
            card = cards.get(code)
            if not card:
                issues.append(f'{ZONES[zone]}未知卡号 {code}')
                continue
            typ = card['type']
            if typ & 0x4000 or (zone!='side' and bool(typ & EXTRA)!=(zone=='extra')):
                issues.append(f'{card["name"]}（{code}）不能放入{ZONES[zone]}')
            base = card['alias'] or code
            names[base] = cards.get(base,card)['name']
            copies[base] += 1
    if limits is not None:
        for code,n in copies.items():
            cap = limits.get(code,3)
            if n>cap:
                issues.append(f'{names[code]} 共 {n} 张，参考表上限 {cap} 张')
    return dict(counts=counts,issues=list(dict.fromkeys(issues)),
                duplicates=[dict(name=names[c],count=n) for c,n in copies.items() if n>1],
                sha256=hashlib.sha256(encode(piles)).hexdigest())


def deck_packet(path, cards=None, *, inline=False):
    piles = parse(path) if inline else read(path)
    if cards is None:
        from session import RUNTIME
        cards = card_index(RUNTIME)
    result = review(piles,cards)
    if result['issues']:
        raise ValueError('；'.join(result['issues'][:8]))
    return encode(piles)


if __name__=='__main__':
    from session import RUNTIME, GAME
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('deck',type=Path)
    parser.add_argument('--list',dest='rule',help='可选的本机禁限表名，仅供预检')
    args = parser.parse_args()
    try:
        tables = lists(GAME/'Data/lflist_merged.conf')
        if args.rule and args.rule not in tables:
            parser.error('未找到参考表，可用表名：'+'、'.join(tables))
        report = review(read(args.deck),duel_cards(GAME,RUNTIME),tables.get(args.rule))
        print(json.dumps(dict(rule=args.rule or '无禁限',**report),ensure_ascii=False,indent=2))
        raise SystemExit(int(bool(report['issues'])))
    except (ValueError,OSError,sqlite3.Error) as exc:
        parser.error(str(exc))

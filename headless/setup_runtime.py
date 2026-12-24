"""Prepare local MDPro3 data for the bridge. No downloads or client writes."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from session import GAME, RUNTIME
from compatibility import sources, require_current, check_inventory
from local_paths import reserved_name

CARDS = 'Data/locales/zh-CN/cards.cdb'
PLUGINS = 'MDPro3_Data/Plugins/x86_64'
SCRIPTS = re.compile(r'script/(?:c[0-9]+\.lua|constant\.lua|procedure\.lua|utility\.lua|LICENSE)')


def required(root, names):
    missing = [str(root/name) for name in names if not (root/name).is_file()]
    if missing:
        raise ValueError('缺少以下文件\n' + '\n'.join(missing))


def check_client(game):
    required(game, ['Data/locales/zh-CN/strings.conf',f'{PLUGINS}/ocgcore.dll'])


def check_runtime(root):
    check_inventory(root)
    required(root, [CARDS,'cards.cdb','lflist.conf','Data/lflist_merged.conf',
                    'script/constant.lua','script/utility.lua','script/procedure.lua'])
    for name in ('Expansions','specials','replay'):
        if not (root/name).is_dir():
            raise ValueError(f'缺少目录 {root/name}')
    with closing(sqlite3.connect((root/CARDS).as_uri()+'?mode=ro',uri=True)) as db:
        count = db.execute('SELECT count(*) FROM datas JOIN texts USING(id)').fetchone()[0]
    scripts = sum(1 for _ in (root/'script').glob('c[0-9]*.lua'))
    if not count or not scripts:
        raise ValueError('主卡库或效果脚本为空')
    return f'主卡库 {count} 张，卡片脚本 {scripts} 份'


def unpack(archive, root, expansion=False, manifest=None):
    # Extract only the flat files read by the engine, never arbitrary archive paths.
    with zipfile.ZipFile(archive) as bundle:
        for entry in bundle.infolist():
            name = entry.filename
            if SCRIPTS.fullmatch(name):
                target = root/name
            elif expansion and re.fullmatch(r'[\w.-]+\.cdb',name) and not reserved_name(name):
                target = root/'Expansions'/name
            else:
                continue
            with bundle.open(entry) as src, target.open('wb') as dst:
                checksum = hashlib.sha256()
                while chunk := src.read(1024*1024):
                    checksum.update(chunk)
                    dst.write(chunk)
                if manifest is not None:
                    manifest[target.relative_to(root).as_posix()] = [entry.file_size,checksum.hexdigest()]


def prepare(game, root):
    if root.exists() or root.is_symlink():
        raise ValueError(f'保留已有目录 {root}。请使用 --check 或设置新的 MDPRO3_RUNTIME_DIR')
    if game == root or game in root.parents:
        raise ValueError('请选择客户端以外的运行目录')
    required(game,[CARDS,'Data/lflist_merged.conf','Data/script.zip'])
    root.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent,prefix='mdpro3-stage-') as temp:
        stage = Path(temp)/'runtime'
        for name in ('script','specials','replay','Expansions','Data/locales/zh-CN'):
            (stage/name).mkdir(parents=True)
        for name, alias in [(CARDS,'cards.cdb'),('Data/lflist_merged.conf','lflist.conf')]:
            shutil.copyfile(game/name,stage/name)
            shutil.copyfile(stage/name,stage/alias)
        original = sources(game)
        manifest = {}
        unpack(game/'Data/script.zip',stage,manifest=manifest)
        for pack in sorted((game/'Expansions').glob('*.ypk')):
            unpack(pack,stage,expansion=True,manifest=manifest)
        for db in sorted((game/'Expansions').glob('*.cdb')):
            shutil.copyfile(db,stage/'Expansions'/db.name)
            name = 'Expansions/'+db.name
            manifest[name] = [db.stat().st_size,original[name]]
        for name in ('Decks/AI_Albaz.ydk','Decks/AI_Exosister.ydk',
                     'Dialogs/MadameVerre.zh-CN.json','Dialogs/Universal.zh-CN.json'):
            source = game/'Data/Windbot'/name
            if source.is_file():
                dest = stage/'Data/Windbot'/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(source,dest)
        (stage/'inventory.json').write_text(json.dumps(manifest),encoding='utf8')
        summary = check_runtime(stage)
        (stage/'sources.json').write_text(json.dumps(original,indent=2),encoding='utf8')
        require_current(game,stage,full=False)
        stage.rename(root)
        return summary


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true',help='仅检查客户端和已生成的运行目录')
    args = parser.parse_args()
    if os.name!='nt' or struct.calcsize('P')!=8 or sys.version_info<(3,12):
        parser.error('请使用 Windows x64 和 64 位 Python 3.12+')
    print(f'客户端 {GAME}\n运行目录 {RUNTIME}',flush=True)
    try:
        check_client(GAME)
        if args.check:
            require_current(GAME,RUNTIME)
        print(check_runtime(RUNTIME) if args.check else prepare(GAME,RUNTIME))
    except (OSError,ValueError,sqlite3.Error,zipfile.BadZipFile) as exc:
        parser.error(str(exc))

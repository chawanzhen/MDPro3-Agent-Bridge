"""Offline transfer of studio snapshots and finished teaching replays only."""
import argparse
import hashlib
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

from lesson import scene_id

DATA = Path(__file__).resolve().parent/'studio-data'
SCENE = re.compile(r'scenes/[0-9]{8}-[0-9]{6}-[a-f0-9]{8}\.json')
RUN = re.compile(r'runs/studio-[0-9]{8}-[0-9]{6}-[a-f0-9]{10}')
PARTS = ('result.json','teacher/scenario.json','teacher/scenario.sha256',
         'teacher/lesson.yrp3d','teacher/replay.json')
LIMIT = 128*1024*1024


def safe(root, name):
    path = root
    for part in ('',*name.split('/')):
        path = path/part
        if path.is_symlink() or path.is_junction():
            raise ValueError('存档路径不能是链接或联接。')
    return path


def local_groups(root):
    for path in safe(root,'scenes').glob('*.json'):
        name = 'scenes/'+path.name
        if SCENE.fullmatch(name):
            yield name,[name]
    for path in safe(root,'runs').glob('studio-*'):
        name = 'runs/'+path.name
        if RUN.fullmatch(name) and not path.is_junction() and not path.is_symlink() and (path/'result.json').is_file():
            yield name,[name+'/'+part for part in PARTS]


def collect(entries, read, report=True):
    files = {}
    total = 0
    runs = set()
    for name,size in entries:
        if not SCENE.fullmatch(name):
            prefix = '/'.join(name.split('/')[:2])
            if not RUN.fullmatch(prefix) or name[len(prefix)+1:] not in PARTS:
                raise ValueError('备份含非工坊文件。')
            runs.add(prefix)
        total += size
        if name in files or total>LIMIT or len(files)>=10000:
            raise ValueError('备份包含重复文件或超过 128 MB / 10000 文件限制。')
        files[name] = read(name)
        if SCENE.fullmatch(name):
            doc = json.loads(files[name])
            if not isinstance(doc['name'],str) or not isinstance(doc['saved'],str):
                raise ValueError('存档信息不完整。')
            validate_scene(doc['scene'])
    if not files:
        raise ValueError('未找到已保存的场景或已结束的工坊回放。请确认旧版目录。')
    for run in runs:
        if any(run+'/'+part not in files for part in PARTS):
            raise ValueError('回放文件不完整，请保留原目录。')
        teacher = run+'/teacher/'
        scene = json.loads(files[teacher+'scenario.json'])
        validate_scene(scene)
        info = json.loads(files[teacher+'replay.json'])
        if (scene['mode'] not in ('demo','exam') or
                scene_id(scene)!=files[teacher+'scenario.sha256'].decode('ascii') or
                hashlib.sha256(files[teacher+'lesson.yrp3d']).hexdigest()!=info['sha256'] or
                info['reason']!=json.loads(files[run+'/result.json'])['reason']):
            raise ValueError('题面或回放校验失败。')
    if report:
        print(f'已核对 {len(files)-len(runs)*len(PARTS)} 个场景，{len(runs)} 份教学回放。')
    return files


def validate_scene(scene):
    if not isinstance(scene,dict) or any(not isinstance(scene.get(s),dict) or 'ydk' in scene[s] for s in 'ab'):
        raise ValueError('场景缺少双方数据或引用了外部牌表。')


def local(root, skipped=None):
    files = {}
    scenes = runs = size = 0
    for group,names in local_groups(root):
        try:
            entries = [(name,safe(root,name).stat().st_size) for name in names]
            if size+sum(n for _,n in entries)>LIMIT or len(files)+len(entries)>10000:
                raise ValueError('超过备份容量限制')
            valid = collect(entries,lambda n:(root/n).read_bytes(),report=False)
        except (OSError,ValueError,KeyError,TypeError,RecursionError) as exc:
            if skipped is None:
                raise
            skipped.append(group)
            print(f'跳过 {group}（{exc}）')
            continue
        files.update(valid)
        size += sum(map(len,valid.values()))
        if group.startswith('runs/'):
            runs += 1
        else:
            scenes += 1
    if not files:
        raise ValueError('没有可用的工坊场景或已完成回放，未写入文件。')
    print(f'已核对 {scenes} 个场景，{runs} 份教学回放。')
    return files


def backup(path, data=DATA):
    skipped = []
    files = local(data,skipped)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp)/'backup.zip'
        with zipfile.ZipFile(stage,'x',zipfile.ZIP_DEFLATED) as archive:
            for name,content in files.items():
                archive.writestr(name,content)
        if os.name=='nt':
            stage.rename(path)
        else:
            os.link(stage,path)
    if skipped:
        print(f'部分完成，已保存可用数据，跳过 {len(skipped)} 项。请保留旧目录并查看上方清单。')
    print('备份已保存。包含双方隐藏信息，请勿公开。')
    return len(skipped)


def restore(path, data=DATA, skipped=None):
    if path.name=='开始使用.exe' and path.is_file():
        files = local(safe(path.parent,'app/headless/studio-data'),skipped)
    else:
        with zipfile.ZipFile(path) as archive:
            files = collect(((e.filename,e.file_size) for e in archive.infolist()),archive.read)
    pending = set()
    for name,content in files.items():
        target = safe(data,name)
        group = '/'.join(name.split('/')[:2])
        if (data/group).exists():
            if not target.is_file() or target.read_bytes()!=content:
                raise ValueError('存在同名但内容不同的存档，已停止，未覆盖现有数据。')
        else:
            pending.add(group)
    with tempfile.TemporaryDirectory(dir=data.parent) as tmp:
        stage = Path(tmp)
        for name,content in files.items():
            target = stage/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(content)
        for group in sorted(pending):
            target = safe(data,group)
            target.parent.mkdir(parents=True,exist_ok=True)
            if group.startswith('runs/'):
                scene = json.loads(files[group+'/teacher/scenario.json'])
                (stage/group/'room.json').write_text(json.dumps(dict(lesson=scene['mode'],phase='finished')),encoding='utf8')
                (stage/group).rename(target)  # Windows refuses to replace an existing directory.
            else:
                os.link(stage/group,target)
    print(f'新增 {len(pending)} 项，相同存档已跳过。请重新打开工坊查看场景。')
    if skipped:
        print(f'部分完成，跳过 {len(skipped)} 项。请保留旧目录并查看上方清单。')
    return len(pending)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--backup',type=Path)
    action.add_argument('--restore',type=Path)
    args = parser.parse_args()
    try:
        if args.backup:
            if backup(args.backup):
                parser.exit(3)
        else:
            skipped = []
            restore(args.restore,skipped=skipped)
            if skipped:
                parser.exit(3)
    except FileExistsError:
        parser.exit(1,'目标已存在，请换一个文件名。不会覆盖旧文件。\n')
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,zipfile.BadZipFile) as exc:
        parser.exit(1,f'操作未完成，请保留原件。{exc}\n')

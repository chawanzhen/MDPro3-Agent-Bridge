"""Check a trusted local MDPro3 installation without opening a room or writing client data."""
import argparse
import ctypes
import hashlib
import json
import os
import re
import sqlite3
import struct
import subprocess
import sys
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


EXPORTS = {
    'server': ('start_server','stop_server'),
    'lesson': ('set_script_reader','set_card_reader','set_message_handler','get_log_message',
               'create_duel','set_player_info','preload_script','start_duel','process','get_message',
               'set_responseb','query_field_card','end_duel'),
}
# SHA-256 identifies tested builds, not the publisher or the ABI of other builds.
BUILDS = {
    'server': {
        '7b55b8933d8127c86432671d0d730d0865115c6cc6949824e01350f6da00b540': '1.4.9.2-Test',
        '5c542ca6af37662aa4356bb0e0e86233d8a419eb385c18b92a66e462e43596f9': 'loopback-local',
    },
    'lesson': {'7de2850d97e52f28998358c16a9eeaa1deb5eb2669b58455f12aa6d1b7441cd0': '1.4.9.2-Test'},
}
WINDOW = {
    'GameAssembly.dll': 'ff49c3b70de3e17513b769853fd16f6afaf36061a1e1d0002be6b7dd7c173eff',
    'MDPro3_Data/il2cpp_data/Metadata/global-metadata.dat':
        '9c8f9c6388ae9acb919dcac6ca4b6e5a385a7ebdb3b168354be36c421152d45c',
    'BepInEx/interop/Assembly-CSharp.dll': '29d3cd6f563ad1698c314054540312827c0518077ce4e0243b1708eeaa3bbfb2',
    'BepInEx/core/BepInEx.Core.dll': 'a81868a4adb94db733a1eb08faaef1c6e0e209495ba85239354e88b5a4794323',
}


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file,'sha256').hexdigest()


def version_hint(game):
    # Do not include any other settings (credentials, player names) in diagnostics.
    try:
        with (game/'Data/config.conf').open(encoding='utf-8-sig',errors='replace') as config:
            for line in config:
                if match := re.fullmatch(r'Version->([0-9]+(?:\.[0-9]+){1,4})',line.strip()):
                    return match[1]
    except OSError:
        pass
    return None


def load_native(path, mode):
    try:
        dll = ctypes.CDLL(str(path))
    except OSError as error:
        raise ValueError(f'无法加载 {path}，请检查 x64 架构、文件和依赖。{error}') from error
    missing = [name for name in EXPORTS[mode] if not hasattr(dll,name)]
    if missing:
        raise ValueError(f'{path.name} 缺少必需接口 {", ".join(missing)}，请恢复匹配的客户端版本')
    if digest(path) not in BUILDS[mode]:
        print(f'WARNING: {path.name} 与已测构建不同，请先用测试局复验协议和回放。',file=sys.stderr)
    return dll


def check_binary(path, *, x64=False):
    with path.open('rb') as f:
        if f.read(2)!=b'MZ':
            raise ValueError(f'{path.name} 文件损坏或格式错误')
        f.seek(60)
        f.seek(int.from_bytes(f.read(4),'little'))
        if f.read(4)!=b'PE\0\0':
            raise ValueError(f'{path.name} 缺少 PE 文件头')
        if x64 and f.read(2)!=b'\x64\x86':
            raise ValueError(f'{path.name} 需要 Windows x64 版本')


def ntfs_stamp(folder):
    """Read FILE_FULL_DIR_INFO in batches. ChangeTime survives restoring LastWriteTime."""
    if os.name!='nt':
        return None
    kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.CreateFileW(str(folder),1,7,None,3,0x02000000,None))
    if handle.value==ctypes.c_void_p(-1).value:
        return None
    try:
        fs = ctypes.create_unicode_buffer(32)
        if not kernel.GetVolumeInformationByHandleW(handle,None,0,None,None,None,fs,len(fs)) or fs.value!='NTFS':
            return None
        buffer = ctypes.create_string_buffer(65536)
        file_full_directory_info = 14
        header = struct.Struct('<I4xq8xqqq8xII4x')
        records = {}
        while kernel.GetFileInformationByHandleEx(handle,file_full_directory_info,buffer,len(buffer)):
            offset = 0
            while True:
                step,created,written,changed,size,attrs,length = header.unpack_from(buffer,offset)
                start = offset+header.size
                name = buffer[start:start+length].decode('utf-16le')
                if name not in ('.','..'):
                    if not changed or attrs & 0x400:
                        return None
                    records[name] = (created,written,changed,size,attrs)
                if not step:
                    break
                offset += step
        if ctypes.get_last_error()!=18 or not records:
            return None
        return hashlib.sha256(json.dumps(records,sort_keys=True).encode()).hexdigest()
    except (OSError,UnicodeError,struct.error):
        return None
    finally:
        kernel.CloseHandle(handle)


def directory_digest(script, files, legacy):
    names = sorted(files)
    def batch(group):
        return [digest(script/name) for name in group]
    step = max(1,(len(names)+3)//4)
    with ThreadPoolExecutor(max_workers=4) as pool:
        groups = pool.map(batch,(names[i:i+step] for i in range(0,len(names),step)))
        hashes = [value for group in groups for value in group]
    if legacy:
        metadata = json.dumps(files,sort_keys=True).encode()
        return {'metadata':hashlib.sha256(metadata).hexdigest(),
                'sha256':hashlib.sha256(''.join(hashes).encode()).hexdigest()}
    return {'sha256':hashlib.sha256(json.dumps(dict(zip(names,hashes))).encode()).hexdigest()}


def sources(game, *, script=None, previous=None, full=True):
    from setup_runtime import script_source, script_files
    script = script or script_source(game)
    key = script.relative_to(game).as_posix()
    if script.is_dir():
        old = (previous or {}).get(key)
        if not isinstance(old,dict):
            old = {}
        stamp = ntfs_stamp(script) if not full or not old else None
        files = script_files(script)
        if stamp and stamp==old.get('change') and re.fullmatch('[0-9a-f]{64}',str(old.get('sha256'))):
            value = old
        else:
            value = directory_digest(script,files,'metadata' in old)
            if 'metadata' not in old:
                value['change'] = old.get('change',stamp)
    else:
        value = digest(script)
    result = {key:value}
    for pattern in ('*.ypk','*.cdb'):
        for path in sorted((game/'Expansions').glob(pattern)):
            result[path.relative_to(game).as_posix()] = digest(path)
    return result


def inventory(root, full):
    files = {}
    for folder in ('script','Expansions'):
        base = root/folder
        if base.is_symlink() or base.is_junction():
            raise ValueError('运行资源目录不能是链接，请重新安装。')
        with os.scandir(base) as entries:
            for file in entries:
                if not file.is_file(follow_symlinks=False):
                    raise ValueError(f'运行目录存在异常文件 {file.name}，请重新安装。')
                files[folder+'/'+file.name] = file.stat().st_size
    if full:
        with ThreadPoolExecutor(max_workers=8) as pool:
            hashes = pool.map(digest,(root/name for name in files))
            return {name:[size,value] for (name,size),value in zip(files.items(),hashes)}
    return files


def check_inventory(root, full=False):
    try:
        expected = json.loads((root/'inventory.json').read_text(encoding='utf8'))
        if not isinstance(expected,dict) or not expected:
            raise ValueError()
        if not full:
            expected = {k:v[0] for k,v in expected.items()}
        actual = inventory(root,full)
    except (OSError,ValueError,TypeError,IndexError,KeyError) as exc:
        raise ValueError('无法核对逐文件清单，请点「安装 / 更新」生成新环境。') from exc
    if expected!=actual:
        bad = sorted(k for k in expected.keys() | actual.keys() if expected.get(k)!=actual.get(k))
        raise ValueError(f'运行资源损坏或缺失，共 {len(bad)} 项（{"、".join(bad[:3])}）。请点「安装 / 更新」修复。')


def runtime_changes(game, root, *, full=True):
    from setup_runtime import CARDS
    changed = []
    for name, alias in [(CARDS,'cards.cdb'),('Data/lflist_merged.conf','lflist.conf')]:
        expected = digest(game/name)
        if any(digest(root/p)!=expected for p in (name,alias)):
            changed.append(name)
    manifest = root/'sources.json'
    if manifest.exists():
        expected = json.loads(manifest.read_text(encoding='utf8'))
        if not isinstance(expected,dict):
            raise ValueError('脚本清单格式无效')
        actual = sources(game,previous=expected,full=full)
        changed.extend(sorted(k for k in actual.keys() | expected.keys()
                              if k not in actual or k not in expected or actual[k]!=expected[k]))
    else:
        changed.append('旧运行目录缺少 sources.json，无法核对脚本和扩展包版本')
    return changed


class ResourceMismatch(ValueError):
    def __init__(self, changes):
        self.changes = changes
        super().__init__('游戏资源与运行目录不一致，请点「安装 / 更新」重建环境。旧目录会保留。'
                         +'、'.join(changes[:8]))


def require_current(game, runtime, *, full=True):
    try:
        changed = runtime_changes(game,runtime,full=full)
    except (OSError,ValueError) as exc:
        raise ValueError('无法核对资源清单，请点「安装 / 更新」重建环境。') from exc
    if changed:
        raise ResourceMismatch(changed)
    if full:
        check_inventory(runtime,full=True)


def inspect_mode(game, runtime, mode, *, full=True):
    from session import server_library
    from setup_runtime import CARDS, PLUGINS, check_runtime, required, script_source
    result = {'mode':mode, 'warnings':[], 'errors':[]}
    try:
        if os.name!='nt' or sys.maxsize<=2**32 or sys.version_info<(3,12):
            raise ValueError('请使用 Windows x64 和 64 位 Python 3.12+')
        if mode=='window':
            required(game, ['MDPro3.exe','BepInEx/plugins/PlayerBridge.dll', *WINDOW,
                            'BepInEx/core/BepInEx.Unity.IL2CPP.dll','BepInEx/core/Il2CppInterop.Runtime.dll',
                            'BepInEx/interop/Il2Cppmscorlib.dll','BepInEx/interop/UnityEngine.CoreModule.dll',
                            'BepInEx/interop/UnityEngine.UI.dll','BepInEx/interop/Unity.TextMeshPro.dll'])
            for name in ('MDPro3.exe','GameAssembly.dll','BepInEx/plugins/PlayerBridge.dll',
                         'BepInEx/interop/Assembly-CSharp.dll'):
                check_binary(game/name,x64=name in ('MDPro3.exe','GameAssembly.dll'))
            result['sha256'] = {name:digest(game/name) for name in WINDOW}
            for name, value in result['sha256'].items():
                if value!=WINDOW[name]:
                    result['warnings'].append(f'{name} 已变化，重新生成 interop 并编译插件后实测')
            result['check'] = '窗口文件检查。启动后仍需 player.ps1 probe 核验运行协议'
        else:
            plugins = game/PLUGINS
            path = server_library(plugins, False)[0] if mode=='server' else plugins/'ocgcore.dll'
            result['library'] = str(path)
            check_binary(path,x64=True)
            result['sha256'] = digest(path)
            result['build'] = BUILDS[mode].get(result['sha256'])
            # Keep DLL initialization and crashes out of the report process.
            probe = subprocess.run([sys.executable,'-X','utf8','-c',
                'from pathlib import Path; from compatibility import load_native; import sys; load_native(Path(sys.argv[1]),sys.argv[2])',
                str(path),mode],cwd=Path(__file__).parent,capture_output=True,encoding='utf8',errors='replace',timeout=10)
            if probe.returncode:
                raise ValueError(probe.stderr.strip().splitlines()[-1] if probe.stderr.strip()
                                 else f'DLL 检查进程异常退出 {probe.returncode}')
            if not result['build']:
                result['warnings'].append('未验证的 DLL，导出名称匹配仍需实测协议、规则和回放')
            required(game,[CARDS,'Data/locales/zh-CN/strings.conf','Data/lflist_merged.conf'])
            result['scripts'] = script_source(game).relative_to(game).as_posix()
            if not runtime.is_dir():
                raise ValueError(f'找不到运行目录 {runtime}，请先点「安装 / 更新」。')
            result['check'] = check_runtime(runtime)
            columns = 'd.alias,d.setcode,d.type,d.atk,d.def,d.level,d.race,d.attribute' if mode=='lesson' else 't.str1,t.str16'
            with closing(sqlite3.connect((runtime/CARDS).as_uri()+'?mode=ro',uri=True)) as db:
                db.execute(f'SELECT d.id,t.name,{columns} FROM datas d JOIN texts t USING(id) LIMIT 1')
            require_current(game,runtime,full=full)
    except (OSError,ValueError,sqlite3.Error,subprocess.TimeoutExpired) as error:
        if isinstance(error,ResourceMismatch):
            result['changes'] = error.changes
        result['errors'].append(str(error))
    result['status'] = 'blocked' if result['errors'] else 'review' if result['warnings'] else 'matched'
    return result


def main():
    from session import GAME, RUNTIME
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode',choices=['server','lesson','window','all'],default='all')
    parser.add_argument('--json',action='store_true')
    parser.add_argument('--strict',action='store_true',help='非匹配版本也返回非零退出码')
    args = parser.parse_args()
    modes = ('server','lesson','window') if args.mode=='all' else [args.mode]
    version = version_hint(GAME)
    results = [inspect_mode(GAME,RUNTIME,mode) for mode in modes]
    if args.json:
        print(json.dumps(dict(game=str(GAME),runtime=str(RUNTIME),version_hint=version,results=results),ensure_ascii=False,indent=2))
    else:
        print(f'客户端 {GAME}\n配置版本 {version or "未知"}（仅供参考）\n运行目录 {RUNTIME}')
        for row in results:
            print(f"[{row['status']}] {row['mode']} {row.get('build') or ''} {row.get('library','')}")
            for text in [row.get('check'),*row['warnings'],*row['errors']]:
                if text:
                    print('  '+text)
    if any(row['errors'] for row in results):
        return 1
    return 2 if args.strict and any(row['warnings'] for row in results) else 0


if __name__=='__main__':
    sys.exit(main())

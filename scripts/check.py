"""Windows checks shared by contributors and CI. No game required by default."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OFFLINE = ['test_authorization','test_compatibility','test_install','test_lobby','test_place','test_preflight','test_portable.OfflineTest',
           'test_public_room','test_pvp_room.ListenerTest','test_studio','test_studio_backup','test_studio_center']


def check(root, native=False, python=sys.executable):
    def run(*args, cwd=root):
        print('>', *args, flush=True)
        subprocess.run(args, cwd=cwd, check=True)

    py = [python,'-X','utf8','-m']
    run(*py,'compileall','-q','-l','headless','scripts')
    suite = ['discover','-v'] if native else ['-v',*OFFLINE]
    run(*py,'unittest',*suite,cwd=root/'headless')
    for folder in ('scripts','headless/studio'):
        for source in sorted((root/folder).glob('*.mjs')):
            run('node','--check',source)
    run('node','--test',*sorted((root/'scripts').glob('test-*.mjs')))
    run('dotnet','run','--project','scripts/duel-view-tests','-c','Release')


def portable(root, archive, runtime):
    # Only embed the exact upstream Windows distribution reviewed for this release.
    expected = '9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38'
    with runtime.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=expected:
            raise SystemExit('Python 嵌入包 SHA256 不匹配，已停止。请参阅 RELEASING.md。')
        app = root/'app'
        py = app/'python'
        with zipfile.ZipFile(stream) as source:
            source.extractall(py)
    with (py/'python313._pth').open('a',encoding='ascii') as paths:
        paths.write('../headless\n')
    (app/'QUICKSTART.txt').rename(root/'QUICKSTART.txt')
    compiler = Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    subprocess.run([compiler,'/nologo','/target:winexe','/platform:x64','/codepage:65001',
                    '/reference:System.Web.Extensions.dll','/out:开始使用.exe',app/'scripts/Portable.cs'],
                   cwd=root,check=True)
    # Freeze the distribution before any tests can generate caches or build outputs.
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as output:
        for path in sorted(root.rglob('*')):
            if path.is_file():
                output.write(path,path.relative_to(root.parent))
    check(app,python=py/'python.exe')


def package(runtime=None):
    def git(*args):
        return subprocess.check_output(['git',*args],cwd=ROOT).decode('utf8').strip()

    if git('status','--porcelain','--untracked-files=all'):
        raise SystemExit('请先检查未提交的更改。仅打包干净的 HEAD。')
    commit = git('rev-parse','HEAD')
    name = 'MDPro3-Agent-Bridge-' + ('1.0.0-rc.11-win-x64-' if runtime else '') + commit[:12]
    dest = ROOT/'dist'/(name+'.zip')
    if dest.exists():
        raise SystemExit(f'已有同名包，请先核对并移走 {dest}')
    allowed = {line[2:] for line in (ROOT/'.gitignore').read_text(encoding='utf8').splitlines()
               if line.startswith('!/') and not line.endswith('/')}
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder)/dest.name
        prefix = name + ('/app/' if runtime else '/')
        git('archive','--format=zip','--prefix='+prefix,'-o',str(archive),commit)
        with zipfile.ZipFile(archive) as source:
            files = {entry.filename.removeprefix(prefix) for entry in source.infolist() if not entry.is_dir()}
            if files != allowed:
                raise SystemExit(f'源码包与 .gitignore 发布清单不符。多余 {sorted(files-allowed)}，缺少 {sorted(allowed-files)}')
            root = Path(folder)/name
            source.extractall(folder)
        if runtime:
            portable(root,archive,runtime)
        else:
            check(root)
        data = archive.read_bytes()
        dest.parent.mkdir(exist_ok=True)
        with dest.open('xb') as output:
            output.write(data)
        print('Commit',commit)
        print('SHA256',hashlib.sha256(data).hexdigest(),dest)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--native',action='store_true',help='运行本机完整集成测试，需准备原生环境')
    modes.add_argument('--package',action='store_true',help='从干净提交生成源码包，解压后离线复测')
    modes.add_argument('--portable',type=Path,metavar='PYTHON_ZIP',help='生成 Windows x64 便携包')
    args = parser.parse_args()
    os.environ.pop('MDPRO3_MEMORY_KEY',None)
    if not args.native:
        for key in list(os.environ):
            if key.startswith('MDPRO3_'):
                del os.environ[key]
    try:
        if args.package or args.portable:
            package(args.portable)
        else:
            check(ROOT,args.native)
    except (OSError,subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))

import hashlib
import json
import os
from unittest.mock import patch
from pathlib import Path
import sqlite3
import struct
import tempfile
import unittest
import zipfile

from compatibility import require_current
from setup_runtime import prepare, check_runtime, unpack, CARDS
from pvp_room import deck_packet, run_room
from ydk import parse, review
from lesson_core import piles


class Preflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def client(self):
        game, runtime = self.root/'game',self.root/'runtime'
        (game/CARDS).parent.mkdir(parents=True)
        db = sqlite3.connect(game/CARDS)
        db.executescript('CREATE TABLE datas(id);CREATE TABLE texts(id);INSERT INTO datas VALUES(1);INSERT INTO texts VALUES(1);')
        db.close()
        (game/'Data/lflist_merged.conf').write_bytes(b'')
        with zipfile.ZipFile(game/'Data/script.zip','w') as z:
            for name in ('utility','procedure','constant','c1','c2'):
                z.writestr('script/'+name+'.lua',b'return')
            z.writestr('script/LICENSE',b'license')
        return game, runtime

    def test_deleted_and_same_size_script_corruption(self):
        game, runtime = self.client()
        prepare(game,runtime)
        script = runtime/'script/c1.lua'
        script.unlink()
        with self.assertRaisesRegex(ValueError,'c1.lua'):
            check_runtime(runtime)
        script.write_bytes(b'broken')
        with self.assertRaisesRegex(ValueError,'c1.lua'):
            require_current(game,runtime)
        script.write_bytes(b'return')
        require_current(game,runtime)

    def test_canonical_package_wins_and_keeps_old_manifest(self):
        game,runtime = self.client()
        package = game/'Data/script.zip'
        with zipfile.ZipFile(package) as z:
            z.extractall(game)
        (game/'script/c1.lua').write_bytes(b'other')
        prepare(game,runtime)
        self.assertEqual((runtime/'script/c1.lua').read_bytes(),b'return')
        self.assertEqual(json.loads((runtime/'sources.json').read_text()),
                         {'Data/script.zip':hashlib.sha256(package.read_bytes()).hexdigest()})

    def test_corrupt_standard_zip_stops_instead_of_using_other_scripts(self):
        game,runtime = self.client()
        archive = game/'Data/script.zip'
        with zipfile.ZipFile(archive) as z:
            z.extractall(game)
        archive.write_bytes(b'incomplete download')
        with self.assertRaisesRegex(ValueError,'Data/script.zip'):
            prepare(game,runtime)
        self.assertFalse(runtime.exists())

    def test_duplicate_script_in_one_package_blocks_install(self):
        game,runtime = self.client()
        for archive in [game/'Expansions/extra.ypk',game/'Data/script.zip']:
            with self.subTest(archive=archive):
                target = runtime/archive.stem
                archive.parent.mkdir(exist_ok=True)
                with zipfile.ZipFile(archive,'a') as z:
                    if archive.suffix=='.ypk':
                        z.writestr('script/c1.lua',b'extension')
                    with self.assertWarns(UserWarning):
                        z.writestr('script/c1.lua',b'conflict')
                with self.assertRaisesRegex(ValueError,'重复.*c1.lua'):
                    prepare(game,target)
                self.assertFalse(target.exists())
                archive.unlink()

    def test_directory_touch_is_harmless_but_rename_requires_update(self):
        game,runtime = self.client()
        package = game/'Data/script.zip'
        with zipfile.ZipFile(package) as z:
            z.extractall(game/'Data')
        package.unlink()
        prepare(game,runtime)
        script = game/'Data/script/c2.lua'
        info = script.stat()
        os.utime(script,ns=(info.st_atime_ns,info.st_mtime_ns+10**10))
        for full in (False,True):
            with self.subTest(full=full):
                require_current(game,runtime,full=full)
        script.rename(script.with_name('c3.lua'))
        for full in (False,True):
            with self.subTest(full=full), self.assertRaises(ValueError):
                require_current(game,runtime,full=full)

    def test_rc8_directory_still_checks_content_in_quick_mode(self):
        game,runtime = self.client()
        package = game/'Data/script.zip'
        with zipfile.ZipFile(package) as z:
            z.extractall(game/'Data')
        package.unlink()
        prepare(game,runtime)
        files = sorted((game/'Data/script').iterdir(),key=lambda path:path.name)
        metadata = {p.name:[p.stat().st_size,p.stat().st_mtime_ns] for p in files}
        hashes = ''.join(hashlib.sha256(p.read_bytes()).hexdigest() for p in files)
        legacy = {'metadata':hashlib.sha256(json.dumps(metadata,sort_keys=True).encode()).hexdigest(),
                  'sha256':hashlib.sha256(hashes.encode()).hexdigest()}
        (runtime/'sources.json').write_text(json.dumps({'Data/script':legacy}),encoding='utf8')
        require_current(game,runtime,full=False)
        script = game/'Data/script/c1.lua'
        script.write_bytes(b'edited')
        os.utime(script,ns=(script.stat().st_atime_ns,metadata[script.name][1]))
        with self.assertRaises(ValueError):
            require_current(game,runtime,full=False)

    def test_ntfs_quick_check_falls_back_when_stamp_unavailable(self):
        game,runtime = self.client()
        package = game/'Data/script.zip'
        with zipfile.ZipFile(package) as z:
            z.extractall(game/'Data')
        package.unlink()
        prepare(game,runtime)
        source = json.loads((runtime/'sources.json').read_text())['Data/script']
        if source.get('change'):
            with patch('compatibility.directory_digest',side_effect=AssertionError):
                require_current(game,runtime,full=False)
        script = game/'Data/script/c2.lua'
        with patch('compatibility.ntfs_stamp',return_value=None):
            require_current(game,runtime,full=False)
            script.write_bytes(b'edited')
            with self.assertRaises(ValueError):
                require_current(game,runtime,full=False)

    def test_root_archive_and_streaming_assets_flat_zip(self):
        game,runtime = self.client()
        archive = game/'script.zip'
        (game/'Data/script.zip').rename(archive)
        prepare(game,runtime)
        require_current(game,runtime)
        flat = game/'MDPro3_Data/StreamingAssets/script.zip'
        flat.parent.mkdir(parents=True)
        with zipfile.ZipFile(archive) as source, zipfile.ZipFile(flat,'w') as dest:
            for name in source.namelist():
                dest.writestr(Path(name).name,source.read(name))
            dest.writestr('../c3.lua',b'outside')
        with self.assertRaises(ValueError):
            prepare(game,self.root/'ambiguous')
        self.assertFalse((self.root/'ambiguous').exists())
        archive.unlink()
        with self.assertRaises(ValueError):
            require_current(game,runtime,full=False)
        second = self.root/'flat'
        prepare(game,second)
        require_current(game,second)
        self.assertEqual((second/'script/c1.lua').read_bytes(),b'return')
        self.assertFalse((second/'c3.lua').exists())

    def test_resource_scripts_zip_and_loose_directory(self):
        game,runtime = self.client()
        original = game/'Data/script.zip'
        folder = game/'MDPro3_Data/StreamingAssets/Resources/Data'
        folder.mkdir(parents=True)
        archive = folder/'scripts.zip'
        with zipfile.ZipFile(original) as src,zipfile.ZipFile(archive,'w') as dst:
            for name in src.namelist():
                dst.writestr('./Data/Scripts/'+Path(name).name,src.read(name))
            dst.writestr('./Data/Scripts/../c3.lua',b'outside')
            dst.writestr('script/c4.lua',b'other')
        original.unlink()
        unpack(archive)
        prepare(game,runtime)
        require_current(game,runtime)
        self.assertEqual({p.name for p in (runtime/'script').iterdir()},
                         {'constant.lua','utility.lua','procedure.lua','c1.lua','c2.lua','LICENSE'})
        loose = game/'Data/Resources/scripts'
        loose.mkdir(parents=True)
        for item in (runtime/'script').iterdir():
            (loose/item.name).write_bytes(item.read_bytes())
        with self.assertRaisesRegex(ValueError,'多套脚本'):
            prepare(game,self.root/'ambiguous')
        archive.unlink()
        with self.assertRaises(ValueError):
            require_current(game,runtime,full=False)
        other = self.root/'other'
        prepare(game,other)
        require_current(game,other,full=False)
        self.assertEqual((other/'script/c1.lua').read_bytes(),b'return')

    def test_wrapped_zip_rejects_duplicates_and_multiple_roots(self):
        game,runtime = self.client()
        package = game/'Data/script.zip'
        with zipfile.ZipFile(package) as src:
            rows = [(name,src.read(name)) for name in src.namelist()]
        for base in ('MDPro3/Data/','script/'):
            with self.subTest(base=base):
                with zipfile.ZipFile(package,'w') as z:
                    for name,data in rows:
                        z.writestr(base+name,data)
                    with self.assertWarns(UserWarning):
                        z.writestr(base+'script/c1.lua',b'another')
                with self.assertRaisesRegex(ValueError,'重复.*c1.lua'):
                    unpack(package)
        with zipfile.ZipFile(package,'w') as z:
            for name,data in rows:
                z.writestr(name,data)
                z.writestr('Data/'+name,data)
        with self.assertRaisesRegex(ValueError,'多套脚本'):
            prepare(game,runtime)
        self.assertFalse(runtime.exists())

    def test_discovery_never_combines_partial_roots_or_scans_unlisted_folders(self):
        game,runtime = self.client()
        package = game/'Data/script.zip'
        with zipfile.ZipFile(package) as src:
            src.extractall(game/'Backup')
            rows = [(name,src.read(name)) for name in src.namelist()]
        with zipfile.ZipFile(game/'Resources.zip','w') as z:
            for name,data in rows:
                z.writestr(name,data)
        with zipfile.ZipFile(package,'w') as z:
            for i,(name,data) in enumerate(rows):
                z.writestr(('' if i<2 else 'Data/')+name,data)
                z.writestr('../'+name,data)
        with self.assertRaises(ValueError):
            prepare(game,runtime)
        package.unlink()
        with self.assertRaises(ValueError):
            prepare(game,runtime)
        self.assertFalse(runtime.exists())

    def test_oversized_base_scripts_stop_before_extraction(self):
        game,runtime = self.client()
        package = game/'Data/script.zip'
        with self.assertRaisesRegex(ValueError,'过大'),patch('setup_runtime.MAX_SCRIPT_BYTES',5):
            unpack(package)
        with zipfile.ZipFile(package) as z:
            z.extractall(game/'Resources')
        package.unlink()
        with self.assertRaisesRegex(ValueError,'过大'),patch('setup_runtime.MAX_SCRIPT_BYTES',5):
            prepare(game,runtime)
        self.assertFalse(runtime.exists())

    def test_directory_preserves_extensions_and_detects_same_size_changes(self):
        game,runtime = self.client()
        package = game/'Data/script.zip'
        with zipfile.ZipFile(package) as z:
            z.extractall(game/'Data')
        package.unlink()
        folder = game/'Data/script'
        (folder/'extra.lua').write_bytes(b'ignore')
        (game/'Expansions').mkdir()
        with zipfile.ZipFile(game/'Expansions/extra.ypk','w') as z:
            z.writestr('script/c1.lua',b'extension')
        prepare(game,runtime)
        require_current(game,runtime,full=False)
        require_current(game,runtime)
        self.assertEqual((runtime/'script/c1.lua').read_bytes(),b'extension')
        self.assertEqual((runtime/'script/LICENSE').read_bytes(),b'license')
        self.assertFalse((runtime/'script/extra.lua').exists())
        script = folder/'c2.lua'
        stat = script.stat()
        script.write_bytes(b'edited')
        os.utime(script,ns=(stat.st_atime_ns,stat.st_mtime_ns))
        for full in (False,True):
            with self.subTest(full=full), self.assertRaises(ValueError):
                require_current(game,runtime,full=full)
        self.assertEqual((runtime/'script/c2.lua').read_bytes(),b'return')
        script.unlink()
        with self.assertRaises(ValueError):
            require_current(game,runtime,full=False)

    def test_incomplete_scripts_cannot_be_filled_from_expansions(self):
        game,runtime = self.client()
        (game/'Data/script.zip').unlink()
        (game/'script').mkdir()
        (game/'script/c1.lua').write_bytes(b'card')
        (game/'Expansions').mkdir()
        with zipfile.ZipFile(game/'Expansions/extra.ypk','w') as z:
            for name in ('utility','procedure','constant'):
                z.writestr('script/'+name+'.lua',b'return')
        with self.assertRaises(ValueError):
            prepare(game,runtime)
        self.assertFalse(runtime.exists())

    def test_bad_ydk_is_rejected_before_encoding(self):
        path = self.root/'bad.ydk'
        for text in ('','#main\nabc\n123','4294967297','0','1\n!side\nbad','1\n#extra\n#main\n2'):
            path.write_text(text,encoding='utf8')
            with self.subTest(text=text), self.assertRaises(ValueError):
                deck_packet(path)

    def test_packet_order_limits_alias_and_unknown(self):
        path = self.root/'deck.ydk'
        path.write_text('\ufeff#created\n#main\n'+'1\n2\n'*20+'#extra\n3\n!side\n2\n#pickup\n999\n',encoding='utf8')
        cards = {1:dict(name='A',type=1,alias=0),2:dict(name='B',type=1,alias=1),3:dict(name='C',type=65,alias=0)}
        packet = struct.pack('<44I',41,1,*([1,2]*20),3,2)
        self.assertEqual(deck_packet(path,cards),packet)
        parsed = parse(path.read_text(encoding='utf8'))
        report = review(parsed,cards,{1:2,3:0})
        self.assertEqual(report['sha256'],hashlib.sha256(packet).hexdigest())
        self.assertEqual(report['duplicates'],[dict(name='A',count=41)])
        self.assertEqual(len(report['issues']),2)
        path.write_text('#extra\n3\n',encoding='utf8')
        self.assertEqual(piles(dict(ydk=str(path))),dict(deck=[],extra=[3]))
        path.write_text('1\n'*39+'3\n!side\n99',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'不能放入主卡组.*未知卡号 99'),patch('pvp_room.duel_cards',return_value=cards):
            run_room(self.root/'room',path,path)
        self.assertFalse((self.root/'room').exists())

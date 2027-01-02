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
from setup_runtime import prepare, check_runtime, CARDS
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
        with self.assertRaises(ValueError):
            require_current(game,runtime)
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

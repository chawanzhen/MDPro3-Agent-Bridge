import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from compatibility import check_binary, load_native, runtime_changes, sources, version_hint, require_current
from setup_runtime import CARDS


class CompatibilityTest(unittest.TestCase):
    def test_version_hint_never_returns_other_config_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            game = Path(folder)
            (game/'Data').mkdir()
            config = game/'Data/config.conf'
            config.write_text('Version->1.4.9\nMyCardToken->private',encoding='utf8')
            self.assertEqual(version_hint(game),'1.4.9')
            config.write_text('Version->1.4.9 private',encoding='utf8')
            self.assertIsNone(version_hint(game))

    def test_corrupt_and_wrong_architecture(self):
        with tempfile.TemporaryDirectory() as folder:
            dll = Path(folder)/'test.dll'
            dll.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'损坏'):
                check_binary(dll,x64=True)
            dll.write_bytes(b'MZ'.ljust(60,b'\0') + (64).to_bytes(4,'little') + b'PE\0\0\x4c\x01')
            with self.assertRaisesRegex(ValueError,'x64'):
                check_binary(dll,x64=True)

    def test_export_check_precedes_native_calls(self):
        class Partial:
            def start_server(self):
                raise AssertionError('must not start')

        with patch('compatibility.ctypes.CDLL',return_value=Partial()):
            for mode, symbol in [('server','stop_server'),('lesson','query_field_card')]:
                with self.assertRaisesRegex(ValueError,symbol):
                    load_native(Path('partial.dll'),mode)

    def test_runtime_detects_client_update_without_touching_old_data(self):
        with tempfile.TemporaryDirectory() as folder:
            game, root = Path(folder)/'client', Path(folder)/'runtime'
            (root/'script').mkdir(parents=True)
            (root/'Expansions').mkdir()
            (root/'script/c1.lua').write_bytes(b'')
            from compatibility import inventory
            (root/'inventory.json').write_text(json.dumps(inventory(root,True)),encoding='utf8')
            for base in (game,root):
                (base/CARDS).parent.mkdir(parents=True)
                (base/CARDS).write_bytes(b'cards')
                (base/'Data/lflist_merged.conf').write_bytes(b'list')
            (root/'cards.cdb').write_bytes(b'cards')
            (root/'lflist.conf').write_bytes(b'list')
            (game/'Data/script.zip').write_bytes(b'v1')
            self.assertTrue(runtime_changes(game,root))
            with self.assertRaisesRegex(ValueError,'安装 / 更新'):
                require_current(game,root)
            manifest = json.dumps(sources(game))
            (root/'sources.json').write_text(manifest,encoding='utf8')
            self.assertEqual(runtime_changes(game,root),[])
            require_current(game,root)
            (game/'Expansions').mkdir()
            addon = game/'Expansions/new.ypk'
            addon.write_bytes(b'new')
            with self.assertRaisesRegex(ValueError,'Expansions/new.ypk'):
                require_current(game,root,full=False)
            addon.unlink()
            (game/'Data/script.zip').write_bytes(b'v2')
            (game/CARDS).write_bytes(b'updated')
            self.assertEqual(runtime_changes(game,root),[CARDS,'Data/script.zip'])
            with self.assertRaisesRegex(ValueError,'不一致'):
                require_current(game,root)
            self.assertEqual((root/'sources.json').read_text(encoding='utf8'),manifest)
            self.assertEqual((root/CARDS).read_bytes(),b'cards')

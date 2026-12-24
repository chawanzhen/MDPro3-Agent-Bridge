"""Offline tests for the loopback-only teacher UI and its local snapshots."""
import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock

from studio import Handler, Studio


class StudioTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.app = Studio(None, root/'scenes', root, {})
        self.scene = {'mode':'demo','a':{'hand':[53129443]},'b':{}}

    def test_named_snapshots_are_not_filenames_and_never_overwrite(self):
        doc = {'name':'../试题', 'scene':self.scene}
        self.app.call('save',doc)
        self.app.call('save',doc)
        items = self.app.call('saved',{})['items']
        self.assertEqual(len(items),2)
        self.assertEqual(items[0]['scene'],self.scene)
        self.assertFalse((self.app.data.parent/'试题').exists())
        with self.assertRaises(ValueError):
            self.app.call('save',{'name':'bad','scene':{'a':{'ydk':'private.ydk'},'b':{}}})

    def test_only_local_authenticated_api_and_allowed_files(self):
        server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
        server.app, server.key = self.app, 'test-only'
        server.host = '127.0.0.1:'+str(server.server_port)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        def request(path, headers=None, body=None):
            client = http.client.HTTPConnection(server.host,timeout=4)
            try:
                client.request('GET' if headers is None else 'POST',path,body,headers or {})
                reply = client.getresponse()
                return reply.status,reply.read()
            finally:
                client.close()
        key = {'X-Studio-Key':server.key}
        self.assertEqual(request('/')[0],200)
        self.assertEqual(request('/center')[0],200)
        for action in ('center','rooms','load-scene','import-replay','lobby','create-room','cancel-room','invite','room-replays'):
            self.assertEqual(request('/api/'+action,{})[0],403)
        for path in ('/../session.py','/art/../session.py','/studio-data/teacher/scenario.json'):
            self.assertEqual(request(path)[0],404)
        # Rejected requests close before reading a body. Avoid a second TCP write racing that close.
        for headers in ({},dict(key,Origin='https://example.org'),dict(key,Host='example.org')):
            self.assertEqual(request('/api/saved',headers)[0],403)
        self.assertEqual(request('/api/saved',key)[0],400)
        status,data = request('/api/saved',key,b'{}')
        self.assertEqual((status,json.loads(data)),(200,{'items':[]}))
        engine = self.app.engine = Mock(lock=threading.Lock())
        engine.status.return_value = {'phase':'playing'}
        self.assertEqual(request('/api/exit',key,b'{}')[0],400)
        self.assertEqual(request('/api/saved',key,b'{}')[0],200)
        engine.answer.assert_not_called()
        engine.finish.assert_not_called()

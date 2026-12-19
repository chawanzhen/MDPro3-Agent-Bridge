"""Offline tests for the loopback-only teacher UI and its local snapshots."""
import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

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
        def request(path, headers=None):
            client = http.client.HTTPConnection(server.host,timeout=4)
            try:
                client.request('GET' if headers is None else 'POST',path,b'{}',headers or {})
                reply = client.getresponse()
                return reply.status,reply.read()
            finally:
                client.close()
        key = {'X-Studio-Key':server.key}
        self.assertEqual(request('/')[0],200)
        for path in ('/../session.py','/art/../session.py','/studio-data/teacher/scenario.json'):
            self.assertEqual(request(path)[0],404)
        for headers in ({},dict(key,Origin='https://example.org'),dict(key,Host='example.org')):
            self.assertEqual(request('/api/saved',headers)[0],403)
        status,data = request('/api/saved',key)
        self.assertEqual((status,json.loads(data)),(200,{'items':[]}))

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
from reader_edit import apply_mix
from test_offline import load_server
from test_portable import fake_reader,edit


class Pressure(unittest.TestCase):
    def test_busy(self):
        s=load_server()
        s.ACCESS='assist'
        def send(i):
            if i%2:
                return json.loads(s.reader_mix_batch('demo',[edit]))
            return json.loads(s.mcp._tool_manager._tools['set_track_pan'].fn(track='demo',pan=0))
        with s._WRITE_LOCK, ThreadPoolExecutor(max_workers=8) as pool:
            for r in pool.map(send,range(100)):
                self.assertFalse(r['submitted'])
        s._dispatch.assert_not_called()
        self.assertFalse(s._WRITE_LOCK.locked())

    def test_unresponsive(self):
        call=Mock(return_value={'main_thread':{'responding':False}})
        with self.assertRaises(RuntimeError):
            apply_mix(call,'demo',[edit])
        call.assert_called_once_with('cubase_status',{})

    def test_disconnect(self):
        call=fake_reader()
        attempted=[]
        def lost(method,args):
            if method=='set_mixer':
                attempted.append(args)
                raise TimeoutError('timeout')
            return call(method,args)
        reply=apply_mix(lost,'demo',[edit])
        self.assertFalse(reply['verified'])
        self.assertEqual(len(attempted),1)
        self.assertTrue(reply['results'][0]['submitted'])

    def test_session_reset(self):
        s=load_server(False)
        s.READER.sid='expired'
        s.READER._post=Mock(side_effect=ConnectionRefusedError())
        with self.assertRaises(ConnectionRefusedError):
            s.READER.call('set_mixer',{})
        self.assertIsNone(s.READER.sid)
        s.READER._post.assert_called_once()

import io
import json
import wave
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
import numpy as np
from test_offline import load_server
from reader_client import ReaderClient
import session_audio as sa


class Session(unittest.TestCase):
    def setUp(self):
        self.project = dict(connected=True, project=dict(id='p', name='Song', open=True),
                            main_thread=dict(responding=True), access=dict(mode='assist'))
        self.state = dict(playing=False, recording=False, cycle=False, cursor='0:00:00.000')
        self.moves = []
        self.capture = Mock()
        self.capture.return_value = self.capture
        self.capture.__enter__ = Mock(return_value=self.capture)
        self.capture.__exit__ = Mock(return_value=False)
        self.capture.result.return_value = (np.full((48000, 2), .01), 48000)
        self.write = False

    def call(self, name, args):
        if name == 'get_mixer':
            return dict(channels=[dict(automation_write=self.write)])
        if name == 'set_position':
            self.moves.append(args['position'])
            self.state['cursor'] = args['position']
        if name == 'transport':
            self.moves.append(args['action'])
            self.state['playing'] = args['action'] == 'play'
            if self.state['playing']:
                self.state['cursor'] = '0:00:28.010'
        return self.state.copy()

    def play(self):
        return sa.audition('p','0:00:28.000',1,lambda:self.project,self.call,
                           self.capture,lambda _:None)

    def test_success(self):
        result, data = self.play()
        self.assertTrue(result['audio_verified'])
        self.assertEqual(self.moves,['0:00:28.000','play','stop','0:00:00.000'])
        with wave.open(io.BytesIO(sa.wav_bytes(data,48000))) as f:
            self.assertEqual((f.getnchannels(),f.getframerate(),f.getnframes()), (2,48000,48000))

    def test_busy_and_wrong_project(self):
        for key in ['playing','recording','cycle']:
            self.state[key]=True
            with self.assertRaises(RuntimeError):
                self.play()
            self.state[key]=False
        self.write=True
        with self.assertRaises(RuntimeError):
            self.play()
        self.write=False
        self.project['project']['id']='other'
        with self.assertRaises(RuntimeError):
            self.play()
        self.assertFalse(self.moves)

    def test_interrupted_start(self):
        self.capture.__enter__.side_effect = OSError('device unavailable')
        with self.assertRaises(OSError):
            self.play()
        self.assertEqual(self.moves,['0:00:28.000','0:00:00.000'])

    def test_no_play_echo(self):
        old = self.call
        def fail(name, args):
            r=old(name,args)
            if name=='transport' and args['action']=='play':
                raise RuntimeError('lost acknowledgement')
            return r
        self.call=fail
        with self.assertRaises(RuntimeError):
            self.play()
        self.assertEqual(self.moves,['0:00:28.000','play','stop','0:00:00.000'])

    def test_project_changed_during_playback(self):
        old = self.call
        def switch(name, args):
            result = old(name, args)
            if name == 'transport' and args['action'] == 'play':
                self.project['project']['id'] = 'another'
            return result
        self.call = switch
        with self.assertRaisesRegex(RuntimeError, 'Check playback manually'):
            self.play()
        self.assertEqual(self.moves, ['0:00:28.000', 'play'])

    def test_signal(self):
        for sr in (44100,48000,96000):
            x=np.zeros((sr,2))
            self.assertEqual(sa.summarize(x,sr,1)['signal_issue'],'SILENCE')
            x[:,0]=.05
            self.assertEqual(sa.summarize(x,sr,1)['signal_issue'],'ONE_CHANNEL_SILENT')
            x[:,1]=1
            self.assertEqual(sa.summarize(x,sr,1)['signal_issue'],'FULL_SCALE')
            x[:,1]=.1
            self.assertTrue(sa.summarize(x,sr,1)['audio_verified'])
            x[5,0]=np.nan
            with self.assertRaises(ValueError):
                sa.summarize(x,sr,1)
            with self.assertRaises(ValueError):
                sa.summarize(x[:100],sr,1)

    def test_mic_only(self):
        with patch('sounddevice.query_devices',return_value=[dict(name='mic',max_input_channels=2)]):
            with self.assertRaises(RuntimeError):
                sa.loopback()

    def test_preflight(self):
        for name, ready in [('Song',True), ('Song copy',False)]:
            result=sa.inspect_session(dict(connected=True,controls=2),self.project,self.state,
                                      dict(device=sa.DEVICE),'assist',name)
            self.assertEqual(result['ready_to_audition'],ready)
            self.assertFalse(result['audio_verified'])

    def test_missing_echo(self):
        r=sa.transport_echo('transport',dict(action='play'),{},lambda:self.state,lambda _:None)
        self.assertFalse(r['verified'])
        r=sa.transport_echo('set_position',{},dict(set=self.state['cursor']),lambda:self.state,lambda _:None)
        self.assertTrue(r['verified'])

    def test_session_refresh(self):
        for name in ['cubase_status','set_mixer']:
            client=ReaderClient('http://localhost')
            client.sid='expired'
            client._post=Mock(side_effect=[HTTPError('',404,'gone',{},None),{},None,
                                           {'result':{'content':[{'text':'ok'}]}}])
            if name=='set_mixer':
                with self.assertRaises(HTTPError):
                    client.call(name,{})
                self.assertEqual(client._post.call_count,1)
            else:
                self.assertEqual(client.call(name,{}),'ok')
                self.assertEqual(client._post.call_count,4)

    def test_observe(self):
        s=load_server()
        s.ACCESS='observe'
        self.assertIn('error',json.loads(s.audition_section('p','0:00:28.000')))
        s._dispatch.assert_not_called()

    def test_stale_bridge(self):
        s=load_server()
        bridge=Mock()
        from threading import RLock
        bridge.op_lock=RLock()
        s.NEOCP._bridge=bridge
        s.NEOCP.bridge=lambda:bridge
        s.NEOCP.mcp._tool_manager._tools["connection_status"].fn=lambda:dict(connected=True,controls=2)
        bridge.request.side_effect=[TimeoutError(), {"pong":True}]
        with patch('time.sleep'):
            self.assertTrue(s._neocp_status_with_warmup()['connected'])
        self.assertEqual(bridge.request.call_count,2)

    def test_health_api(self):
        s=load_server()
        s.ACCESS='assist'
        s._neocp_status_with_warmup=lambda:dict(connected=True,controls=5)
        s.READER.call=Mock(return_value=json.dumps(self.project))
        s._dispatch.return_value=json.dumps(self.state)
        with patch('session_audio.loopback',return_value=dict(device=sa.DEVICE)):
            self.assertTrue(json.loads(s.unified_status('Song'))['session']['ready_to_audition'])
            self.assertFalse(json.loads(s.unified_status('Other'))['session']['ready_to_audition'])
            s.READER.call.side_effect=TimeoutError()
            self.assertIn('READER_OFFLINE',json.loads(s.unified_status())['session']['issues'])

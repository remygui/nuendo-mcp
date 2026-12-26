import json
import unittest
from unittest.mock import Mock
from test_offline import load_server
from mixer_guard import exact_track, verify_volume

cases = {
    'channels': [{'track':'MMM','id':'trk_demo','volume_db':'-inf'}],
    'bank': [{'name':'MMM'}],
    'vols': [(.25, {'value':.25,'display':'-20.3'}, -20.3, {'value':.25,'display':'-20.3'})]
}


class Mixer(unittest.TestCase):
    def test_target(self):
        channels,bank = cases['channels'],cases['bank']
        for r in bank:
            exact_track(r['name'],channels,bank)
        for bad in ('MM','mmm',0,'0','',None):
            with self.assertRaises(ValueError):
                exact_track(bad,channels,bank)
        with self.assertRaises(ValueError):
            exact_track('MMM',channels*2,bank)

    def test_replay(self):
        s = load_server(False)
        tools = s.NEOCP.mcp._tool_manager._tools
        tools['mixer_overview'].fn = Mock(return_value={'tracks':cases['bank']})
        for n,reply,level,info in cases['vols']:
            s.READER.call = Mock(side_effect=lambda k,a:json.dumps({'channels':
                [{'track':'MMM','volume_db':level}] if a else cases['channels']}))
            tools['set_track_volume'].fn = Mock(return_value=reply)
            tools['get_track_info'].fn = Mock(return_value=dict(name='MMM',volume=info))
            d = json.loads(s._dispatch('neocp','set_track_volume',dict(track='MMM',normalized=n)))
            self.assertTrue(d['volume_readback']['verified'])
            for args in [dict(track='MM',normalized=n),dict(track='MMM',normalized=2)]:
                self.assertIn('error',json.loads(s._dispatch('neocp','set_track_volume',args)))
            tools['set_track_volume'].fn.assert_called_once()

    def test_mismatch(self):
        rd = lambda t:dict(channels=[dict(track=t,volume_db=-20.3)])
        nc = lambda t:dict(name=t,volume=dict(display='-15',value=.25))
        self.assertFalse(verify_volume('MMM',dict(normalized=.25),rd,nc,(0,0))['verified'])

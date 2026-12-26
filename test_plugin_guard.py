import unittest,json
from unittest.mock import Mock
from test_offline import load_server


class PluginTest(unittest.TestCase):
    def test_dispatch(self):
        s=load_server(False)
        groups=[dict(slot=1,plugin='RX Test',params=[dict(name='Sensitivity',normalized=.54,param_id=0)]),
                dict(slot=2,plugin='F6 Test',params=[dict(name=f'Band {i} Threshold',normalized=.5,param_id=i) for i in range(6)])]
        track='EDIT_01'
        tools=s.NEOCP.mcp._tool_manager._tools
        tools['mixer_overview'].fn=Mock(return_value=dict(tracks=[dict(name=track)]))
        def read(method,a):
            return json.dumps(dict(get_mixer=dict(channels=[dict(track=track)]),
                get_inserts=dict(track=track,track_id='id',inserts=groups),
                get_plugin_params=groups[a.get('slot',1)-1])[method])
        s.READER.call=read
        for g in groups:
            param=g['params'][0]
            name='Threshold' if g['slot']==3 else param['name']
            reply=dict(plugin=g['plugin'],parameter=name)
            fn=Mock(return_value=json.dumps(reply))
            tools['set_plugin_parameter'].fn=fn
            d=json.loads(s._dispatch('neocp','set_plugin_parameter',
                dict(track=track,value=param['normalized'],**reply)))
            if g['plugin']=='F6 Test':
                fn.assert_not_called()
                self.assertIn('ambiguous',d['error'])
            else:
                fn.assert_called_once()
                self.assertTrue(d['plugin_readback']['verified'])

    def test_serialized_send(self):
        s=load_server(False)
        track='EDIT_01'
        tools=s.NEOCP.mcp._tool_manager._tools
        tools['mixer_overview'].fn=Mock(return_value=json.dumps(dict(tracks=[dict(name=track)])))
        for reply,reader,neo in [(dict(destination='1- Plate',on=True,level={'value':.2,'display':'-20.0'},pre_fader=False), dict(sends=[dict(destination='Plate',on=True,pre_fader=False,slot=1,volume_db=-20.0)],track=track), dict(slot=0,destination='1- Plate',on=True,level={'value':.2,'display':'-20.0'},pre_fader=False))]:
            tools['get_track_info'].fn=Mock(return_value=json.dumps(dict(name=track,sends=[neo])))
            s.READER.call=Mock(side_effect=[json.dumps(dict(channels=[dict(track=track)])),
                                          json.dumps(reader),json.dumps(reader)])
            fn=Mock(return_value=json.dumps(reply))
            tools['set_send'].fn=fn
            d=json.loads(s._dispatch('neocp','set_send',dict(track=track,send_slot=0,
                         normalized=neo['level']['value'])))
            fn.assert_called_once()
            self.assertTrue(d['send_readback']['verified'])

    def test_live_plugin_round_trip(self):
        s=load_server(False)
        track='EDIT_01'
        tools=s.NEOCP.mcp._tool_manager._tools
        tools['mixer_overview'].fn=Mock(return_value=json.dumps(dict(tracks=[dict(name=track)])))
        cases=[(dict(plugin='RX Test',parameter='Sensitivity',result={'value':.55}),dict(plugin='RX Test',slot=1,params=[dict(name='Sensitivity',normalized=.55,param_id=0)])),(dict(plugin='RX Test',parameter='Sensitivity',result={'value':.54}),dict(plugin='RX Test',slot=1,params=[dict(name='Sensitivity',normalized=.54,param_id=0)]))]
        for i,(reply,after) in enumerate(cases):
            before=cases[1-i][1]
            inserts=dict(track=track,track_id='id',inserts=[dict(slot=1,plugin=reply['plugin'])])
            s.READER.call=Mock(side_effect=list(map(json.dumps,[
                dict(channels=[dict(track=track)]),inserts,before,inserts,after])))
            fn=Mock(return_value=json.dumps(reply))
            tools['set_plugin_parameter'].fn=fn
            d=json.loads(s._dispatch('neocp','set_plugin_parameter',
                dict(track=track,plugin=reply['plugin'],parameter=reply['parameter'],
                     value=reply['result']['value'])))
            fn.assert_called_once()
            self.assertTrue(d['plugin_readback']['verified'])
            self.assertEqual(d['plugin_readback']['previous_normalized'],before['params'][0]['normalized'])

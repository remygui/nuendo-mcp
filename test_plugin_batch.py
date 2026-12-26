import json
import unittest
from threading import RLock
from unittest.mock import Mock, patch
from test_offline import load_server


class PluginBatch(unittest.TestCase):
    def setUp(self):
        self.s=load_server(False)
        self.s.ACCESS='assist'
        self.state={'RX':.54,'Sib':.576}
        self.tools=self.s.NEOCP.mcp._tool_manager._tools
        self.s.READER.call=self.read
        self.bridge=Mock()
        self.bridge.op_lock=RLock()
        self.bridge.bank_channels.return_value=[dict(index=1,name='EDIT_01')]
        self.s.NEOCP.bridge=Mock(return_value=self.bridge)
        self.tools['get_track_info'].fn=Mock(return_value={'name':'EDIT_01','automation_write':False})
        self.writer=Mock(side_effect=self.write)
        self.tools['set_plugin_parameter'].fn=self.writer
        self.changes=[dict(plugin=p,parameter='Test',expected=v,value=v+.01) for p,v in self.state.items()]

    def read(self,name,args):
        plugs=list(self.state)
        p=plugs[args.get('slot',1)-1]
        result=dict(cubase_status=dict(project=dict(id='id'),main_thread=dict(responding=True)),
          get_mixer=dict(channels=[dict(track='EDIT_01',id='t',automation_write=False)]),
          get_inserts=dict(track='EDIT_01',track_id='t',inserts=[dict(slot=i+1,plugin=k) for i,k in enumerate(plugs)]),
          get_plugin_params=dict(slot=args.get('slot'),plugin=p,params=[dict(name='Test',param_id=1,normalized=self.state[p])]))
        return json.dumps(result[name])

    def write(self,plugin,parameter,value,track=None):
        self.state[plugin]=value
        return json.dumps(dict(plugin=plugin,parameter=parameter))

    def invoke(self):
        return json.loads(self.s.plugin_parameter_batch('id','EDIT_01',self.changes))

    def test_batch(self):
        self.assertTrue(self.invoke()['verified'])
        self.assertEqual(self.writer.call_count,2)

    def test_no_write(self):
        self.s.ACCESS='observe'
        self.assertFalse(self.invoke()['verified'])
        self.s.ACCESS='assist'
        self.changes[0]['expected']=0
        self.assertEqual(self.invoke()['skipped'],1)
        self.writer.assert_not_called()

    def test_partial(self):
        self.changes[1]['expected']=0
        r=self.invoke()
        self.assertFalse(r['verified'])
        self.assertTrue(r['results'][0]['verified'])
        self.assertFalse(r['results'][1]['submitted'])
        self.writer.assert_called_once()

    def selected(self):
        self.bridge.bank_channels.return_value=[dict(index=1,name='EDIT_01',bank_slot=1)]
        self.tools['get_track_info'].fn.return_value['selected']=True
        self.bridge.channel_title.return_value='EDIT_01'
        self.bridge.value.side_effect=lambda key: float(key.endswith('.selected'))
        self.bridge.request.return_value=dict(selected_uid='abc',channels=[{},dict(uid='abc')])

    def test_checked_reuse(self):
        self.selected()
        r=self.invoke()
        self.assertTrue(r['verified'],r)
        self.assertEqual(self.writer.call_args_list[0].kwargs['track'],'EDIT_01')
        self.assertNotIn('track',self.writer.call_args_list[1].kwargs)
        self.assertEqual(r['timing']['reader.cubase_status']['count'],2)
        self.assertEqual(r['timing']['reader.get_plugin_params']['count'],4)

    def test_unknown_uid_keeps_original_path(self):
        self.selected()
        self.bridge.request.return_value=dict(channels=[{},{}])
        self.assertTrue(self.invoke()['verified'])
        self.assertEqual(self.writer.call_args_list[1].kwargs['track'],'EDIT_01')

    def test_mismatched_uid_stops(self):
        self.selected()
        self.bridge.request.return_value['selected_uid']='other'
        r=self.invoke()
        self.assertFalse(r['verified'])
        self.assertFalse(r['results'][1]['submitted'])
        self.writer.assert_called_once()

    def test_automation_changed(self):
        self.selected()
        self.bridge.value.side_effect=lambda key: 1
        self.assertFalse(self.invoke()['verified'])
        self.writer.assert_called_once()

    def test_health_refresh_on_slow_preflight(self):
        self.changes=self.changes[:1]
        with patch('plugin_batch.time') as t:
            t.monotonic.side_effect=[0,1]
            r=self.invoke()
        self.assertTrue(r['verified'])
        self.assertEqual(r['timing']['reader.cubase_status']['count'],2)

    def test_lost_host_before_second_write(self):
        def read(name,args):
            if name=='cubase_status' and self.writer.called:
                return json.dumps(dict(project=dict(id='id'),main_thread=dict(responding=False)))
            return self.read(name,args)
        self.s.READER.call=read
        self.assertFalse(self.invoke()['verified'])
        self.writer.assert_called_once()

    def test_slow_id_check_falls_back_once(self):
        self.selected()
        self.changes.append(dict(plugin='RX',parameter='Test',expected=.55,value=.54))
        with patch.object(self.s,'time') as timer:
            timer.monotonic.side_effect=[0,.12]
            r=self.invoke()
        self.assertTrue(r['verified'],r)
        self.bridge.request.assert_called_once()
        self.assertTrue(all('track' in call.kwargs for call in self.writer.call_args_list))

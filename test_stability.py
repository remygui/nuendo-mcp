import unittest,json
from unittest.mock import Mock
from test_offline import load_server
from mixer_guard import stable_bank,verify_send


class Stability(unittest.TestCase):
    def test_quarantine(self):
        s=load_server()
        s.ACCESS='full'
        for name,args in [('bank',{}),('list_tracks',{'page':1})]:
            self.assertIn('error',json.loads(s.mcp._tool_manager._tools[name].fn(**args)))
        s._dispatch.assert_not_called()
        with self.assertRaises(PermissionError):
            s.NEOCP.CubaseBridge().move_bank(1)

    def test_page_drift(self):
        with self.assertRaises(ValueError):
            stable_bank(Mock(side_effect=[[dict(name='MMM')],[dict(name='[SP] Wood')]]),0)

    def test_send(self):
        base = dict(destination='VOX HALL',on=True,pre_fader=False)
        a = dict(base,slot=2,volume_db=-21)
        b = dict(base,slot=1,destination='2- VOX HALL',level=dict(value=.2408,display='-21.0'))
        def check():
            return verify_send(dict(track='EDIT_01',send_slot=1,normalized=.2408),'VOX HALL',
                lambda t:dict(track=t,sends=[a]),lambda t:dict(name=t,sends=[b]),(0,))['verified']
        self.assertTrue(check())
        a['slot']=1
        self.assertFalse(check())

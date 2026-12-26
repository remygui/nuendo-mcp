import unittest
from unittest.mock import Mock
from test_offline import load_server
from pan_check import verify_pan
import json


class PanTest(unittest.TestCase):
    def test_delay(self):
        r = lambda t: dict(channels=[dict(track=t, pan=-10)])
        n = Mock(side_effect=[dict(name="MMM", pan=dict(value=v)) for v in (.5,.45)])
        self.assertTrue(verify_pan("MMM",-10,r,n,(0,0))["verified"])
        for name in ("MMM","other"):
            self.assertFalse(verify_pan("MMM",-10,r,lambda t: dict(name=name,pan=dict(value=.5)),(0,))["verified"])

    def test_dispatch(self):
        for backend, name, value in (("neocp","set_track_pan",.1),("reader","set_mixer",10)):
            s = load_server(False)
            tools = s.NEOCP.mcp._tool_manager._tools
            tools["mixer_overview"].fn = Mock(return_value={"tracks":[{"name":"MMM"}]})
            tools["get_track_info"].fn = Mock(return_value=dict(name="MMM",pan=dict(value=.55)))
            tools["set_track_pan"].fn = Mock(return_value={"pan":.1})
            s.READER.call = Mock(side_effect=lambda k,a: json.dumps(
                {"channels":[{"track":"MMM","pan":10}]} if k=="get_mixer" else {"ok":True}))
            data = json.loads(s._dispatch(backend,name,dict(track="MMM",pan=value)))
            self.assertTrue(data["pan_readback"]["verified"])
            self.assertEqual(tools["set_track_pan"].fn.call_count, int(backend=="neocp"))
            self.assertEqual(s.READER.call.call_count,2)

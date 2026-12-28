"""Use an SDK stdio client with a fake DAW. No MIDI, HTTP or Nuendo connection."""
import asyncio
import json
from pathlib import Path
import sys
import unittest
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from reader_edit import apply_mix


def fake_reader():
    row=dict(id='trk_demo',track='demo',pan=0,automation_read=False,automation_write=False)
    def call(name,args):
        if name=='cubase_status':
            return dict(main_thread=dict(responding=True),project=dict(id='demo'),access=dict(mode='assist'))
        if name=='get_mixer':
            return dict(channels=[row.copy()])
        if name=='set_mixer':
            row['pan']=args['pan']
            return dict(ok=True)
        raise AssertionError(name)
    return call


edit=dict(id='trk_demo',track='demo',field='pan',expected=0,value=10)


class Portable(unittest.TestCase):
    def test_preflight(self):
        call=fake_reader()
        for arg in [dict(edit,expected=3),dict(edit,value=120),dict(edit,track='bad')]:
            with self.assertRaises(ValueError):
                apply_mix(call,'demo',[arg])
        with self.assertRaises(ValueError):
            apply_mix(call,'different',[edit])
        self.assertEqual(call('get_mixer',{})['channels'][0]['pan'],0)

    def test_stdio(self):
        asyncio.run(self.client())

    async def client(self):
        config=StdioServerParameters(command=sys.executable,args=['-B',str(Path(__file__).resolve()),'--stub'])
        async with stdio_client(config) as (read,write):
            async with ClientSession(read,write) as client:
                await client.initialize()
                names={t.name for t in (await client.list_tools()).tools}
                self.assertIn('reader_mix_batch',names)
                self.assertEqual(len(names),201)
                from test_matrix import matrix
                for key, (backend, kind) in matrix().items():
                    args = {"copy": True} if key == "save_project" else (
                        {"value": .5} if key == "set_plugin_parameter" else {})
                    response = await client.call_tool(key, args)
                    self.assertFalse(response.is_error, key)
                    value = json.loads(response.content[0].text)
                    if kind == "blocked":
                        self.assertIn("error", value, key)
                    else:
                        self.assertEqual(value["backend"], backend, key)
                for key, args, field in [
                    ("reader_mixer_page", {}, "channels"),
                    ("unified_status", {}, "session"),
                    ("plugin_parameter_batch", dict(project_id="demo", track="demo",changes=[]), "error")
                ]:
                    response = await client.call_tool(key, args)
                    self.assertFalse(response.is_error, key)
                    self.assertIn(field, json.loads(response.content[0].text))
                health = await client.call_tool("monitor_status", {})
                self.assertIn("state", json.loads(health.content[0].text))
                audio=await client.call_tool("audition_section",dict(project_id="demo",position="0:00:01.000",include_audio=True))
                self.assertEqual([i.type for i in audio.content],["text","audio"])
                self.assertEqual(audio.content[1].mime_type,"audio/wav")
                result=await client.call_tool('reader_mix_batch',dict(project_id='demo',changes=[edit]))
                self.assertTrue(json.loads(result.content[0].text)['verified'])


if __name__=='__main__' and '--stub' in sys.argv:
    from test_offline import load_server
    s=load_server()
    s.ACCESS='assist'
    s._dispatch.side_effect=lambda backend,name,args:json.dumps(dict(backend=backend, name=name))
    s.session_audio.loopback=lambda:dict(device="BlackHole 2ch",rate=48000)
    call=fake_reader()
    s.READER.call=lambda name,args:json.dumps(call(name,args))
    s._neocp_status_with_warmup=lambda:dict(connected=True,controls=1)
    import numpy as np
    s.session_audio.audition=lambda *a: (dict(audio_verified=True,sample_rate=48000),np.zeros((10,2)))
    s.mcp.run()

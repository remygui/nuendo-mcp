"""Check every registration and route with fake backends. Never contact the DAW."""
import json
import unittest
from test_offline import load_server


def matrix():
    s = load_server()
    tools = s.mcp._tool_manager._tools
    rows = {}
    for name, route in s.ROUTES['routes'].items():
        for key, backend in {name:route['backend'], **route['aliases']}.items():
            blocked = (key in (route.get('unavailable_aliases') or {}) or
                       (backend=='reader' and route.get('reader_available') is False)
                       or key in ('create_track','bank'))
            for mode in ('observe','assist','full'):
                s.ACCESS = mode
                s._dispatch.reset_mock()
                args = {'copy':True} if name=='save_project' else {'value':0.5} if name=='set_plugin_parameter' else {}
                result = tools[key].fn(**args)
                if blocked or (mode=='observe' and not route['read_only']):
                    s._dispatch.assert_not_called()
                    if 'error' not in json.loads(result):
                        raise AssertionError(key)
                else:
                    s._dispatch.assert_called_once_with(backend,name,args)
            rows[key] = (backend,'blocked' if blocked else 'read' if route['read_only'] else 'control')
    if set(tools) != set(rows)|{'monitor_status','audition_section','unified_status','reader_mixer_page','reader_mix_batch','plugin_parameter_batch'}:
        raise AssertionError('registry drift')
    return rows


class Matrix(unittest.TestCase):
    def test_matrix(self):
        self.assertEqual(len(matrix()),195)

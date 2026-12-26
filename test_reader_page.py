import json
import unittest
from unittest.mock import Mock
from test_offline import load_server
from reader_page import mixer_page


class ReaderPage(unittest.TestCase):
    def test_pages(self):
        s=load_server()
        rows=[dict(track='same',id=str(i)) for i in range(94)]
        s.READER.call=Mock(return_value=json.dumps(dict(channels=rows)))
        result=[]
        layout=None
        for i in range(3):
            p=json.loads(s.reader_mixer_page(i,32,layout))
            layout=p['layout']
            result.extend(p['channels'])
            self.assertEqual(p['more'],i<2)
        self.assertEqual(result,rows)
        s._dispatch.assert_not_called()
        self.assertEqual(s.READER.call.call_count,3)
        for call in s.READER.call.call_args_list:
            self.assertEqual(call.args,('get_mixer',{}))

    def test_layout(self):
        a=dict(id='a',track='A')
        b=dict(id='b',track='B')
        layout=mixer_page(dict(channels=[a,b]))['layout']
        for rows in ([b,a],[a,a],[b]):
            with self.assertRaises(ValueError):
                mixer_page(dict(channels=rows),0,1,layout)
        for i in (-1,1,True):
            with self.assertRaises(ValueError):
                mixer_page(dict(channels=[a]),i)

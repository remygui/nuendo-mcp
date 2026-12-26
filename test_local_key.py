import tempfile, unittest, json
from pathlib import Path
from test_offline import load_server


class LocalKey(unittest.TestCase):
    def test_scoping(self):
        s=load_server(False)
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'policy'
            p.write_text(json.dumps({'clients':{'nuendo-unified':'assist'},'keys':{'nuendo-unified':'x'*32}}))
            p.chmod(0o600)
            self.assertEqual(s.local_key(p,'assist',s.READER_URL),'x'*32)
            self.assertIsNone(s.local_key(p,'observe',s.READER_URL))
            self.assertIsNone(s.local_key(p,'assist','http://example.invalid'))
            p.chmod(0o644)
            self.assertIsNone(s.local_key(p,'assist',s.READER_URL))

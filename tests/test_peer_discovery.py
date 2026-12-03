import sys,tempfile,unittest,json
from concurrent.futures import Future
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_discovery import configured_peers,refresh_peers

class SeedDiscoveryTest(unittest.TestCase):
    def test_seed_reload_and_cursor_preservation(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"seeds.json"
            first="https://peer.example/api/v2/"
            second="https://other.example/api/v2/"
            f.write_text(json.dumps([first,first,"http://127.0.0.1:18444/api/v2/"]))
            urls=configured_peers([],f,exclude_port=18444)
            self.assertEqual(urls,[first])
            p=refresh_peers(None,urls,bytes(32));p.cursors[first]=9
            outstanding = Future()
            p.requests[first] = outstanding
            p.retry_after[first] = (2, 42)
            p.resumed.add(first)
            f.write_text(json.dumps([first,second]))
            p=refresh_peers(p,configured_peers([],f),bytes(32))
            self.assertEqual(p.cursors,{first:9,second:0})
            self.assertIs(p.requests[first], outstanding)
            self.assertEqual(p.retry_after[first], (2, 42))
            self.assertIn(first, p.resumed)
            f.write_text(json.dumps([second]))
            p=refresh_peers(p,configured_peers([],f),bytes(32))
            p=refresh_peers(p,[first,second],bytes(32))
            self.assertEqual(p.cursors[first],0)
            self.assertNotIn(first, p.requests)
            self.assertNotIn(first, p.retry_after)
            self.assertNotIn(first, p.resumed)
    def test_invalid_seeds(self):
        for value in ["http://remote.example/api/v2/","https://user@remote.example/api/v2/","https://remote.example:99999/api/v2/","https://remote.example/api/v2/?x=1"]:
            with self.assertRaises(ValueError):configured_peers([value])
        with self.assertRaises(ValueError):configured_peers(["https://p%d.example/api/v2/"%i for i in range(9)])

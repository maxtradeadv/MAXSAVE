"""Local operator bootstrap regression, no network or mining."""
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_discovery import bootstrap_peers

class BootstrapTests(unittest.TestCase):
    def test_default_and_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"peer-seeds-v2.json"
            a="https://peer.example/api/v2/"
            b="https://other.example/api/v2/"
            self.assertEqual(bootstrap_peers([],data_dir=tmp),[])
            path.write_text('["'+a+'"]',encoding="utf8")
            self.assertEqual(bootstrap_peers([],data_dir=tmp),[a])
            self.assertEqual(bootstrap_peers([b],data_dir=tmp),[b])
            self.assertEqual(bootstrap_peers([],data_dir=tmp,cloud_gateway=b,include_gateway=True),[a,b])
            for bad in ("[]","not json",'["http://8.8.8.8/api/v2/"]'):
                path.write_text(bad,encoding="utf8")
                with self.assertRaises(ValueError):bootstrap_peers([],data_dir=tmp)

    def test_default_seed_file_excludes_own_listener(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "peer-seeds-v2.json"
            own = "http://127.0.0.1:18444/api/v2/"
            upstream = "https://peer.example/api/v2/"
            path.write_text('["' + own + '","' + upstream + '"]', encoding="utf8")
            self.assertEqual(
                bootstrap_peers([], data_dir=tmp, exclude_port=18444), [upstream],
            )
            path.write_text('["' + own + '"]', encoding="utf8")
            with self.assertRaises(ValueError):
                bootstrap_peers([], data_dir=tmp, exclude_port=18444)

if __name__=="__main__":unittest.main()

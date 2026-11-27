import sys,unittest,base64
from pathlib import Path
from hashlib import sha256
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_v2 import PeerClient,peer_url
from pow_header_candidate import ResearchHeader

class PeerTests(unittest.TestCase):
    def test_failover_independent_validation(self):
        g=sha256(b"peer-test").digest()
        p=PeerClient(["https://one.example/api/v2/","https://two.example/api/v2/"],g)
        payload=b"test"
        h=ResearchHeader(g,sha256(payload).digest(),1,1,0)
        row={"seq":1,"id":h.block_id.hex(),"parent":g.hex(),"data":base64.b64encode(h.encode()+payload).decode()}
        def request(url,path,body=None):
            if "one.example" in url: raise OSError("offline")
            if path=="status": return {"genesis":g.hex(),"emission_version":4,"database_ok":True}
            return {"blocks":[row] if path.endswith("=0") else []}
        p.request=request
        journal=Mock()
        self.assertEqual(p.sync(journal,100),1)
        journal.accept.assert_called_once_with(h.encode(),payload,local_time=100)
        self.assertEqual(list(p.cursors.values()),[0,1])
        p.cursors[p.urls[1]]=0
        journal.accept.side_effect=ValueError("invalid proof")
        self.assertEqual(p.sync(journal,100),0)
        self.assertEqual(list(p.cursors.values()),[0,0])

    def test_network_boundary(self):
        for url in ["http://example.org/api/v2/","https://user@example.org/api/v2/","https://example.org/api/v2/?x=1"]:
            with self.assertRaises(ValueError):peer_url(url)

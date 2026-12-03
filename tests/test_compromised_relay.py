import sys,tempfile,unittest,base64
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_v2 import PeerClient
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class CompromisedRelayTest(unittest.TestCase):
    def test_tampered_payload_and_cursor_do_not_advance(self):
        g=sha256(b"compromised-relay-lab").digest()
        target=(1<<255)-1
        payload=encode_payload("a"*64,0,[])
        h=ResearchHeader(g,sha256(payload).digest(),target,1060,1)
        p=PeerClient(["http://127.0.0.1:18444/api/v2/"],g)
        row={"seq":1,"id":h.block_id.hex(),"parent":g.hex(),"data":base64.b64encode(h.encode()+encode_payload("b"*64,0,[])).decode()}
        def request(url,path,body=None):
            if path=="status":return {"genesis":g.hex(),"emission_version":4,"database_ok":True}
            return {"blocks":[row]}
        p.request=request
        with tempfile.TemporaryDirectory() as d:
            with ResearchJournal(Path(d)/"lab.sqlite",g,1000,target,lambda k,r:bytes(32),pow_limit=target) as db:
                self.assertEqual(p.sync(db,1060),0)
                self.assertEqual(db.chain.tip,g)
                self.assertEqual(p.cursors[p.urls[0]],0)
                row["data"]=base64.b64encode(h.encode()+payload).decode()
                row["seq"]=2
                self.assertEqual(p.sync(db,1060),0)
                self.assertEqual(db.chain.tip,g)
                self.assertEqual(p.cursors[p.urls[0]],0)

import sys,tempfile,unittest,base64
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_v2 import PeerClient
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class PersistentPeerProgressTest(unittest.TestCase):
    def test_resume_and_replaced_boundary(self):
        g=sha256(b"peer-resume").digest()
        target=(1<<255)-1
        payload=encode_payload("a"*64,0,[])
        h=ResearchHeader(g,sha256(payload).digest(),target,1060,1)
        raw=h.encode()+payload
        row={"seq":1,"id":h.block_id.hex(),"parent":g.hex(),"data":base64.b64encode(raw).decode()}
        url="http://127.0.0.1:18444/api/v2/"
        with tempfile.TemporaryDirectory() as d:
            def journal():return ResearchJournal(Path(d)/"lab.sqlite",g,1000,target,lambda k,r:bytes(32),pow_limit=target)
            def client(rows):
                p=PeerClient([url],g)
                def request(u,path,body=None):
                    if path=="status":return {"genesis":g.hex(),"emission_version":4,"database_ok":True}
                    return {"blocks":rows if path.endswith("=0") else []}
                p.request=request
                return p
            with journal() as j:
                p=client([row]);self.assertEqual(p.sync(j,1060),1)
                self.assertEqual(j.load_peer_progress(url),(1,h.block_id,raw))
            with journal() as j:
                p=client([row]);p._resume(j,url)
                self.assertEqual(p.cursors[url],1)
                self.assertEqual(p.sync(j,1060),1)
                p=client([]);p._resume(j,url)
                self.assertEqual(p.cursors[url],0)
                self.assertEqual(j.chain.tip,h.block_id)

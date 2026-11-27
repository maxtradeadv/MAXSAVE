import sys,unittest,tempfile,time,base64
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_v2 import PeerClient
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class AncestorTest(unittest.TestCase):
    def test_cross_source_parent_and_rejection(self):
        now=int(time.time())
        genesis=sha256(b"ancestor-lab").digest()
        target=(1<<255)-1
        payload=encode_payload("a"*64,0,[])
        parent=ResearchHeader(genesis,sha256(payload).digest(),target,now-2,1)
        child=ResearchHeader(parent.block_id,sha256(payload).digest(),target,now-1,2)
        a="https://a.example/api/v2/"
        b="https://b.example/api/v2/"
        def row(h):
            return {"genesis":genesis.hex(),"id":h.block_id.hex(),"parent":h.parent.hex(),"data":base64.b64encode(h.encode()+payload).decode("ascii")}
        peer=PeerClient([a,b],genesis)
        def request(url,path,body=None):
            if path=="status":return {"genesis":genesis.hex(),"emission_version":4,"database_ok":True}
            if path.startswith("block?id="):
                if url==a:raise OSError("not found")
                return row(parent)
            if url==a and path=="blocks?after=0":return {"blocks":[dict(row(child),seq=1)]}
            return {"blocks":[]}
        peer.request=request
        with tempfile.TemporaryDirectory() as tmp:
            with ResearchJournal(Path(tmp)/"j.sqlite",genesis,now-10,target,lambda k,r:bytes(32),pow_limit=target) as journal:
                with self.assertRaises(ValueError):peer.recover_ancestors(journal,parent.block_id,now,[0])
                self.assertEqual(journal.chain.tip,genesis)
                self.assertEqual(peer.sync(journal,now),2)
                self.assertEqual(journal.chain.tip,child.block_id)
                self.assertEqual(peer.cursors[a],1)

if __name__=="__main__":unittest.main()

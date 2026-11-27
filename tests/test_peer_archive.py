import sys,tempfile,unittest,threading,time,base64
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_service import PeerService
from peer_v2 import PeerClient
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class ArchiveLookupTest(unittest.TestCase):
    def test_validated_raw_lookup(self):
        g=sha256(b"archive-peer-lab").digest()
        target=(1<<255)-1
        now=int(time.time())
        with tempfile.TemporaryDirectory() as d:
            with ResearchJournal(Path(d)/"a.sqlite",g,now-120,target,lambda k,r:bytes(32),pow_limit=target,check_same_thread=False) as j:
                payload=encode_payload("a"*64,0,[])
                raw=ResearchHeader(g,sha256(payload).digest(),target,now-60,1).encode()
                e=j.accept(raw,payload,local_time=now)
                with PeerService(("127.0.0.1",0),j,g) as srv:
                    t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
                    try:
                        url="http://127.0.0.1:%d/api/v2/"%srv.server_port
                        p=PeerClient([url],g)
                        result=p.request(url,"block?id="+e.block_id.hex())
                        self.assertEqual(base64.b64decode(result["data"]),raw+payload)
                        self.assertEqual(result["genesis"],g.hex())
                        self.assertFalse(result["validated_ledger"])
                    finally:srv.shutdown();t.join()

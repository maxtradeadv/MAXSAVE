import sys,unittest,tempfile,threading,time
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_service import PeerService
from peer_v2 import PeerClient
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class RelayShutdownTest(unittest.TestCase):
    def test_independent_http_block_exchange_without_cloudflare(self):
        # Isolated storage/network fixture; synthetic proof backend is NOT RandomX.
        genesis=sha256(b"shutdown-lab").digest()
        target=(1<<255)-1
        now=int(time.time())
        with tempfile.TemporaryDirectory() as d:
            def journal(name):
                return ResearchJournal(Path(d)/name,genesis,now-120,target,lambda k,r:bytes(32),pow_limit=target,check_same_thread=False)
            with journal("a.sqlite") as a,journal("b.sqlite") as b:
                payload=encode_payload("a"*64,0,[])
                raw=ResearchHeader(genesis,sha256(payload).digest(),target,now-60,1).encode()
                entry=a.accept(raw,payload,local_time=now)
                service=PeerService(("127.0.0.1",0),a,genesis)
                thread=threading.Thread(target=service.serve_forever,daemon=True);thread.start()
                try:
                    url="http://127.0.0.1:%d/api/v2/"%service.server_port
                    peer=PeerClient([url],genesis)
                    self.assertEqual(peer.sync(b,now),1)
                    self.assertEqual(a.chain.tip,b.chain.tip)
                    self.assertEqual(b.chain.entries[entry.block_id],entry)
                    payload2=encode_payload("b"*64,0,[])
                    raw2=ResearchHeader(entry.block_id,sha256(payload2).digest(),target,now,2).encode()
                    second=b.accept(raw2,payload2,local_time=now)
                    self.assertEqual(peer.publish(raw2,payload2),1)
                    self.assertEqual(a.chain.tip,second.block_id)
                    self.assertEqual(peer.publish(raw2,b"invalid payload"),0)
                finally:
                    service.shutdown();thread.join();service.server_close()

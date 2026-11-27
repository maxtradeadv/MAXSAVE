import sys,unittest,tempfile,time,threading
from pathlib import Path
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_v2 import PeerClient
from peer_service import PeerService
from pow_journal import ResearchJournal
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload

class LocatorTest(unittest.TestCase):
    def test_common_ancestor_suffix_without_cursor_jump(self):
        genesis=sha256(b"locator-lab").digest()
        target=(1<<255)-1
        now=int(time.time())
        payload=encode_payload("a"*64,0,[])
        with tempfile.TemporaryDirectory() as tmp:
            def journal(name):
                return ResearchJournal(Path(tmp)/name,genesis,now-100,target,lambda k,r:bytes(32),pow_limit=target,check_same_thread=False)
            with journal("a") as a,journal("b") as b:
                parent=genesis
                for i in range(1,7):
                    raw=ResearchHeader(parent,sha256(payload).digest(),target,now-100+i,i).encode()
                    entry=a.accept(raw,payload,local_time=now)
                    if i<=3:b.accept(raw,payload,local_time=now)
                    parent=entry.block_id
                with PeerService(("127.0.0.1",0),a,genesis) as service:
                    thread=threading.Thread(target=service.serve_forever,daemon=True)
                    thread.start()
                    try:
                        url="http://127.0.0.1:%d/api/v2/"%service.server_port
                        peer=PeerClient([url],genesis)
                        peer.sync_branch(b,url,now)
                        self.assertEqual(b.chain.tip,a.chain.tip)
                        self.assertEqual(peer.cursors[url],0)
                        self.assertEqual(peer.sync(b,now),1)
                    finally:service.shutdown();thread.join()

if __name__=="__main__":unittest.main()

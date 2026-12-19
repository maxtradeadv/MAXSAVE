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
    def test_long_chain_locator_samples_old_history_within_wire_limit(self):
        from unittest.mock import Mock
        from types import SimpleNamespace

        genesis = bytes(32)
        chain = Mock()
        chain._header_entry.return_value = SimpleNamespace(
            height=100_000, block_id=(100_000).to_bytes(32, "big"),
        )
        chain.ancestor.side_effect = AssertionError("locator should not reconstruct historical balances")
        chain.ancestor_header.side_effect = lambda tip, height: SimpleNamespace(
            block_id=height.to_bytes(32, "big"),
        )

        peer = PeerClient(["https://peer.example/api/v2/"], genesis)
        locator = peer.branch_locator(SimpleNamespace(chain=chain))
        heights = [int(value, 16) for value in locator]
        self.assertLessEqual(len(heights), 12)
        self.assertEqual(heights[:3], [100_000, 99_999, 99_998])
        self.assertEqual(heights[-1], 0)
        self.assertIn(99960,heights)
        self.assertTrue(all(a > b for a, b in zip(heights, heights[1:])))
        self.assertTrue(any(0 < height < 10_000 for height in heights))

    def test_checkpoint_at_60_uses_local_ancestry_and_ignores_relay_sequence(self):
        from test_rolling_audit import frames, oracle, node
        with tempfile.TemporaryDirectory() as tmp, ResearchJournal(
                Path(tmp)/"peer.db",node.GENESIS,node.GENESIS_TIME,node.INITIAL_TARGET,
                oracle,pow_limit=node.POW_LIMIT,check_same_thread=False,disk_index=True) as journal:
            with PeerService(("127.0.0.1",0),journal,node.GENESIS) as service:
                thread=threading.Thread(target=service.serve_forever,daemon=True)
                thread.start()
                try:
                    url="http://127.0.0.1:%d/api/v2/"%service.server_port
                    client=PeerClient([url],node.GENESIS)
                    ids=[node.GENESIS.hex()]
                    for height,frame in enumerate(frames()[:121],1):
                        block=journal.accept(frame[:120],frame[120:],local_time=2**32)
                        ids.append(block.block_id.hex())
                        if height==59:
                            self.assertNotIn("checkpoint",client.request(url,"status"))
                        if height in (60,119,120,121):
                            boundary=height-height%60
                            expected={"height":boundary,"id":ids[boundary]}
                            status=client.request(url,"status")
                            self.assertEqual(status["checkpoint"],expected)
                            page=client.request(url,"branch?id="+ids[-1])
                            self.assertEqual(page["checkpoint"],expected)
                            self.assertTrue(client._verified_peer_tip(journal,status))
                            self.assertIn(ids[boundary],client.branch_locator(journal))
                    self.assertEqual(status["block_page_limit"],60)
                    self.assertEqual(len(client.request(url,"blocks?after=0")["blocks"]),8)
                    with ResearchJournal(Path(tmp)/"catchup.db",node.GENESIS,node.GENESIS_TIME,
                            node.INITIAL_TARGET,oracle,pow_limit=node.POW_LIMIT,disk_index=True) as dst:
                        # Two large pages, one last block and one end-of-journal read.
                        self.assertEqual(client.sync(dst,2**32,max_pages=4),1)
                        self.assertEqual(dst.chain.tip,journal.chain.tip)
                        self.assertEqual(client.cursors[url],121)
                    for bad in (None,dict(expected,id=ids[119]),dict(expected,height=60),
                                dict(expected,height=120.0)):
                        with self.assertRaises(ValueError):
                            client._verified_peer_tip(journal,dict(status,checkpoint=bad))
                    self.assertEqual(client.cursors[url],121)
                finally:
                    service.shutdown()
                    thread.join()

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

    def test_empty_native_page_requires_a_locally_verified_tip(self):
        from unittest.mock import Mock

        genesis = sha256(b"verified-peer-tip").digest()
        target = (1 << 255) - 1
        now = 123456
        payload = encode_payload("a" * 64, 0, [])
        client = PeerClient(["https://peer.example/api/v2/"], genesis)

        with tempfile.TemporaryDirectory() as tmp:
            with ResearchJournal(Path(tmp) / "receiver.db", genesis, now - 100,
                                 target, lambda key, raw: bytes(32), pow_limit=target,
                                 disk_index=True) as journal:
                raw = ResearchHeader(genesis, sha256(payload).digest(), target, now - 99, 1).encode()
                entry = journal.accept(raw, payload, local_time=now)
                status = {
                    "genesis": genesis.hex(), "emission_version": 4, "database_ok": True,
                    "branch_locator": True, "journal_sequence": 0,
                }

                def request(url, route, body=None):
                    if route == "status":
                        return status
                    if route.startswith("branch?"):
                        return {"genesis": genesis.hex(), "common": genesis.hex(), "blocks": []}
                    self.assertEqual(route, "blocks?after=0")
                    return {"blocks": []}

                client.request = Mock(side_effect=request)
                self.assertEqual(client.sync(journal, now), 0)
                for tip, height, expected in (
                    ("ff" * 32, 1, 0),
                    ("zz" * 32, 1, 0),
                    (entry.block_id.hex(), 2, 0),
                    (entry.block_id.hex(), True, 0),
                    (entry.block_id.hex(), 1, 1),
                    (genesis.hex(), 0, 1),
                ):
                    with self.subTest(tip=tip, height=height):
                        status.update(local_tip=tip, local_height=height)
                        self.assertEqual(client.sync(journal, now), expected)
                        self.assertEqual(journal.chain.tip, entry.block_id)
                        self.assertEqual(client.cursors[client.urls[0]], 0)

if __name__=="__main__":unittest.main()

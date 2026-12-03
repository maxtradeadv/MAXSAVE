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

    def test_fresh_node_syncs_multi_hop_and_verifies_signed_payment(self):
        from contextlib import ExitStack
        from maxsave.wallet import Wallet

        genesis = sha256(b"independent-bootstrap").digest()
        target = (1 << 255) - 1
        now = int(time.time())
        sender = Wallet.generate()
        recipient = Wallet.generate()
        proof_calls = []

        def verify_receiver(key, header):
            proof_calls.append(header)
            return bytes(32)

        def start_peer(stack, journal):
            server = stack.enter_context(PeerService(("127.0.0.1", 0), journal, genesis))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            stack.callback(thread.join)
            stack.callback(server.shutdown)
            return "http://127.0.0.1:{}/api/v2/".format(server.server_port)

        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            def open_journal(name, verify):
                return stack.enter_context(ResearchJournal(
                    Path(directory) / name, genesis, now - 120, target, verify,
                    pow_limit=target, check_same_thread=False,
                ))

            source = open_journal("source.sqlite", lambda key, header: bytes(32))
            bridge = open_journal("bridge.sqlite", lambda key, header: bytes(32))
            receiver = open_journal("receiver.sqlite", verify_receiver)

            def append(transactions=()):
                parent = source.chain.entries[source.chain.tip]
                payload = encode_payload(sender.address, 0, list(transactions))
                work_target, _ = source.chain.context(parent.block_id)
                header = ResearchHeader(
                    parent.block_id, sha256(payload).digest(),
                    work_target, parent.timestamp + 1, 1,
                )
                return source.accept(header.encode(), payload, local_time=now)

            for _ in range(17):
                tip = append()
            payment = sender.transfer(tip, recipient.address, 1, genesis_id=genesis)
            tip = append([payment])

            source_url = start_peer(stack, source)
            self.assertEqual(PeerClient([source_url], genesis).sync(bridge, now), 1)
            self.assertEqual(bridge.chain.tip, tip.block_id)
            bridge_url = start_peer(stack, bridge)
            self.assertEqual(receiver.chain.tip, genesis)
            client = PeerClient([bridge_url], genesis)
            self.assertEqual(client.sync(receiver, now, max_pages=1), 0)
            self.assertEqual(client.cursors[bridge_url], 8)
            self.assertEqual(client.sync(receiver, now, max_pages=1), 0)
            self.assertEqual(client.cursors[bridge_url], 16)
            self.assertEqual(client.sync(receiver, now, max_pages=2), 1)
            self.assertEqual(client.cursors[bridge_url], 18)

            received = receiver.chain.entries[receiver.chain.tip]
            self.assertEqual(received.block_id, tip.block_id)
            self.assertEqual(received.cumulative_work, tip.cumulative_work)
            self.assertEqual(received.state.issued, tip.state.issued)
            self.assertEqual(recipient.balance(received).spendable_next_block, 1)
            self.assertEqual(len(proof_calls), 18)

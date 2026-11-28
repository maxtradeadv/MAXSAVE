import sys,unittest,tempfile,threading,socket,time
from pathlib import Path
from unittest.mock import Mock,patch
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"engine-v2"))
from peer_service import DeadlineReader,PeerService
from peer_v2 import PeerClient
from pow_journal import ResearchJournal

class DeadlineTest(unittest.TestCase):
    def test_partial_reads_share_absolute_deadline(self):
        sock=Mock(spec=socket.socket)
        sock.recv_into.return_value=1
        reader=DeadlineReader(sock,5.0)
        with patch("peer_service.time.monotonic",side_effect=[4.0,4.75,5.0]):
            self.assertEqual(reader.readinto(bytearray(4)),1)
            self.assertEqual(reader.readinto(bytearray(4)),1)
            with self.assertRaises(TimeoutError):reader.readinto(bytearray(4))
        self.assertEqual([c.args[0] for c in sock.settimeout.call_args_list],[1.0,0.25])

    def test_source_budgets_leave_room_for_other_peers_and_reset(self):
        with PeerService(("127.0.0.1", 0), Mock(), bytes(32)) as server:
            with patch("peer_service.time.monotonic", return_value=60):
                for _ in range(24):
                    self.assertTrue(server.admit("source-a", write=True))
                self.assertFalse(server.admit("source-a", write=True))
                self.assertTrue(server.admit("source-a", write=False))
                for _ in range(8):
                    self.assertTrue(server.admit("source-b", write=True))
                self.assertFalse(server.admit("source-c", write=True))
            with patch("peer_service.time.monotonic", return_value=120):
                self.assertTrue(server.admit("source-a", write=True))

    def test_incomplete_request_does_not_poison_listener(self):
        genesis=sha256(b"deadline-lab").digest()
        now=int(time.time())
        target=(1<<255)-1
        with tempfile.TemporaryDirectory() as tmp:
            with ResearchJournal(Path(tmp)/"journal",genesis,now-10,target,lambda k,r:bytes(32),pow_limit=target,check_same_thread=False) as journal:
                with PeerService(("127.0.0.1",0),journal,genesis) as server:
                    thread=threading.Thread(target=server.serve_forever,daemon=True)
                    thread.start()
                    try:
                        with patch("peer_service.FRAME_TIMEOUT",0.2):
                            with socket.create_connection(server.server_address,timeout=3) as conn:
                                conn.sendall(b"POST /api/v2/blocks HTTP/1.0\r\nContent-Length: 120\r\n\r\n")
                                self.assertEqual(conn.recv(1),b"")
                        url="http://127.0.0.1:%d/api/v2/"%server.server_port
                        self.assertTrue(PeerClient([url],genesis).request(url,"status")["database_ok"])
                        self.assertEqual(journal.chain.tip,genesis)
                    finally:server.shutdown();thread.join()

if __name__=="__main__":unittest.main()
